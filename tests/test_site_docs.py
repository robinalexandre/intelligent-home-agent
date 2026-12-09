"""lineup-agent.tech's docs and features pages (site/docsite.py): every doc rendered, links
between docs rewritten to the site, raw HTML neutralised, the search index built, and
docs/features.md covering every feature the code registers."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PACKAGE = next(p for p in (ROOT / "src").iterdir() if (p / "hub_features.py").is_file())
# Modules of tools/ that are internal only, each with why. Every other module, helpers
# included, has a line of docs/features.md naming it.
NOT_FEATURES = {
    "__init__": "the package: it only exports the factories",
    "base": "Tool, ToolContext and ToolRegistry: the rules every tool runs under",
    "long_results": "read_result_part, how the model reads a result too long for one read",
}
# The services docs/connectors.md documents: its table's first column.
CONNECTOR_ROW = re.compile(r"^\| `([a-z0-9_]+)` \|", re.MULTILINE)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = _load("site_build", SITE / "build.py")
docsite = sys.modules["docsite"]


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    public = tmp_path_factory.mktemp("site") / "public"
    build.build(public, {})
    return public


def ids(page: Path) -> set[str]:
    return set(re.findall(r'\sid="([^"]+)"', page.read_text()))


def hrefs(page: Path) -> list[str]:
    return re.findall(r'<a\b[^>]*\shref="([^"]*)"', page.read_text())


# --- Docs ---------------------------------------------------------------------------------


def test_every_doc_and_the_readme_are_rendered(out):
    placeholders = set(
        re.findall(r"\{\{\w+\}\}|\[\[\w+\]\]", (SITE / "src" / "doc.html").read_text())
    )
    pages = {path.stem: f"docs/{path.name}" for path in (ROOT / "docs").glob("*.md")}
    pages |= {
        f"design-{path.stem}": f"docs/design/{path.name}"
        for path in (ROOT / "docs" / "design").glob("*.md")
    }
    pages |= {"contributing": "CONTRIBUTING.md", "security": "SECURITY.md"}
    for name, source in pages.items():
        if name.startswith("features"):
            continue
        page = out / "docs" / name / "index.html"
        assert page.is_file(), source
        text = page.read_text()
        assert not any(p in text for p in placeholders), source
        assert f"/edit/main/{source}" in text
    readme = (out / "docs" / "index.html").read_text()
    assert "/edit/main/README.md" in readme
    assert '<img src="/docs/images/lineup-demo.gif"' in readme


def test_every_doc_has_its_place_in_the_sidebar():
    placed = [name for topic in docsite.nav_topics() for name, *_ in topic["pages"]]
    assert len(placed) == len(set(placed))
    assert set(placed) == set(docsite.doc_sources()), "add the page to site/src/docs-nav.json"
    for topic in docsite.nav_topics():
        assert topic["title_fr"], topic["title"]
        for page in topic["pages"]:
            assert len(page) == 3 and all(page), f"{page}: [name, English label, French label]"
    assert set(docsite.doc_words("en")) == set(docsite.doc_words("fr"))


def test_a_page_name_that_is_not_words_and_dashes_stops_the_build(tmp_path, monkeypatch):
    (tmp_path / "setup.md").write_text("# Setup\n")
    (tmp_path / 'x" onmouseover="alert(1).md').write_text("# X\n")
    monkeypatch.setattr(docsite, "DOCS", tmp_path)
    with pytest.raises(docsite.DocsError, match="lowercase words and dashes"):
        docsite.doc_sources()


def test_a_design_note_is_a_page_of_its_own_and_never_hides_another(tmp_path, monkeypatch):
    (tmp_path / "design").mkdir()
    (tmp_path / "setup.md").write_text("# Setup\n")
    (tmp_path / "design" / "deploy.md").write_text("# Deploy\n")
    monkeypatch.setattr(docsite, "DOCS", tmp_path)
    sources = docsite.doc_sources()
    assert sources["design-deploy"] == "docs/design/deploy.md"
    assert docsite.doc_url("design-deploy") == "/docs/design-deploy/"
    (tmp_path / "design-deploy.md").write_text("# Clash\n")
    with pytest.raises(docsite.DocsError, match="already"):
        docsite.doc_sources()


def test_sidebar_and_pager_links_are_escaped():
    doc = docsite.Doc("x", "docs/x.md", '/docs/x"><b>/', "X", "Topic", None)  # type: ignore[arg-type]
    other = docsite.Doc("y", "docs/y.md", "/docs/y/", "Y", "Topic", None)  # type: ignore[arg-type]
    for page in (docsite.nav_html([doc, other], other), docsite.pager_html([doc, other], 1)):
        assert 'href="/docs/x&quot;&gt;&lt;b&gt;/"' in page and "<b>" not in page


def test_links_lead_to_the_site_or_out_and_land_on_a_heading(out):
    pages = [*(out / "docs").rglob("index.html"), *(out / "fr" / "docs").rglob("index.html")]
    pages += [out / lang / "features" / "index.html" for lang in ("en", "fr")]
    broken = []
    for page in pages:
        for href in hrefs(page):
            assert re.match(r"^(/|#|https://|http://|mailto:)", href), f"{page}: {href}"
            assert not re.match(r"^[^:#]+\.md(#|$)", href), f"{page}: {href}"
            if href.startswith("#"):
                target, fragment = page, href[1:]
            elif href.startswith(("/docs/", "/en/", "/fr/")):
                path, _, fragment = href.partition("#")
                target = out / path.lstrip("/")
                target = target / "index.html" if target.is_dir() else target
                if not target.is_file():
                    broken.append(f"{page.relative_to(out)}: {href}")
                    continue
            else:
                continue
            # Markdown percent-encodes a link's accents; the browser decodes them to find the id.
            fragment = unquote(fragment)
            if fragment and target.suffix == ".html" and fragment not in ids(target):
                broken.append(f"{page.relative_to(out)}: {href}")
    assert not broken, "\n".join(sorted(set(broken)))


def test_relative_links_are_rewritten():
    routes = {"README.md": "/docs/", "docs/setup.md": "/docs/setup/", "docs/hub.md": "/docs/hub/"}
    resolve = docsite.Links("https://github.com/example/lineup", routes).resolve
    assert resolve("setup.md#2-the-model", "docs/hub.md") == "/docs/setup/#2-the-model"
    assert resolve("../README.md#security-model", "docs/hub.md") == "/docs/#security-model"
    assert resolve("docs/hub.md", "README.md") == "/docs/hub/"
    assert resolve("docs/features.md", "README.md") == "/en/features/"
    assert resolve("images/a.webp", "docs/hub.md") == "/docs/images/a.webp"
    assert (
        resolve("../.env.example", "docs/hub.md")
        == "https://github.com/example/lineup/blob/main/.env.example"
    )
    assert resolve("#later", "docs/hub.md") == "#later"
    assert resolve("https://example.com/x", "docs/hub.md") == "https://example.com/x"
    assert resolve("javascript:alert(1)", "docs/hub.md") is None
    assert resolve("data:text/html,x", "docs/hub.md") is None
    assert resolve("../../etc/passwd", "docs/hub.md") is None


def render(source: str) -> str:
    links = docsite.Links("https://github.com/example/lineup", {"docs/x.md": "/docs/x/"})
    return docsite.render_markdown(docsite.markdown(), source, "docs/x.md", links).html


def test_raw_html_keeps_only_an_allow_list_and_never_runs():
    rendered = render(
        "\n".join(
            [
                "# Title <b onclick='x()'>bold</b>",
                "",
                "<script>alert(1)</script>",
                "",
                '<div style="position:fixed"><img src="images/a.webp" onerror="alert(1)"'
                ' width="120" style="x" alt="A &quot;shot&quot;"></div>',
                "",
                '<img src="https://tracker.example/pixel.png" alt="pixel">',
                "",
                "[click](javascript:alert(1)) and <a href='javascript:alert(2)'>a</a>",
                "",
                "<a href='JaVaScRiPt:alert(3)' title=x>b</a> <a href=' data:text/html,x'>c</a>",
                "",
                "![a tracker](https://tracker.example/pixel.png) <!-- a hidden note -->",
                "",
                '<iframe src="https://example.com"></iframe><form action="/x"><input></form>',
                "",
                '<p align="center"><sub>centred</sub></p>',
                "",
                "```html",
                "<!-- kept in code -->",
                "<script>shown()</script>",
                "```",
            ]
        )
    )
    assert "<script" not in rendered and "<iframe" not in rendered
    assert "<div" not in rendered and "<form" not in rendered and "<input" not in rendered
    assert not re.search(r"<[a-z][^>]*\s(on[a-z]+|style|title)=", rendered)
    assert not re.search(r"<a\b[^>]*href=\"(?!https://|/|#)", rendered)
    assert re.findall(r"<img\b[^>]*>", rendered) == [
        '<img src="/docs/images/a.webp" alt="A &quot;shot&quot;" width="120" loading="lazy">'
    ]
    assert '<a href="https://tracker.example/pixel.png">pixel</a>' in rendered
    assert '<a href="https://tracker.example/pixel.png">a tracker</a>' in rendered
    assert "<b>bold</b>" in rendered and '<p class="center"><sub>centred</sub></p>' in rendered
    assert "a hidden note" not in rendered and "<p>alert(1)" not in rendered
    assert "&lt;!-- kept in code --&gt;" in rendered
    assert '<span class="hl-nt">script</span>' in rendered


def test_an_unclosed_tag_of_a_block_is_closed_with_it():
    rendered = render('<p><a href="https://example.com">open\n\nAfter.')
    assert rendered.index("</a></p>") < rendered.index("After.")


def test_headings_get_github_anchors_and_code_is_coloured(out):
    page = (out / "docs" / "home-devices" / "index.html").read_text()
    assert 'id="google-tv--android-tv"' in page
    setup = (out / "docs" / "setup" / "index.html").read_text()
    assert 'class="hl-' in setup
    assert 'id="2-the-model"' in setup and 'href="#2-the-model"' in setup


def test_images_of_the_docs_are_copied(out):
    for page in (out / "docs").rglob("index.html"):
        for src in re.findall(r'<img\b[^>]*\ssrc="([^"]+)"', page.read_text()):
            assert src.startswith("/docs/"), src
            assert (out / src.lstrip("/")).is_file(), src


def search_entries(out: Path, lang: str) -> list[dict[str, str]]:
    (index,) = (out / "assets").glob(f"docs-index.{lang}.*.js")
    page = (out / docsite.doc_url("setup", lang).strip("/") / "index.html").read_text()
    assert f'data-index="/assets/{index.name}"' in page
    body = index.read_text()
    assert body.startswith("export default ") and body.endswith(";\n")
    return json.loads(body.removeprefix("export default ").removesuffix(";\n"))


def rendered_urls(folder: Path, out: Path) -> set[str]:
    return {"/" + str(p.parent.relative_to(out)) + "/" for p in folder.rglob("index.html")}


def test_the_search_index_covers_every_page(out):
    entries = search_entries(out, "en")
    urls = {entry["u"].partition("#")[0] for entry in entries}
    assert urls == rendered_urls(out / "docs", out)
    assert any(e["h"] == "2. The model" and "Ollama" in e["t"] for e in entries)
    assert all(set(e) == {"p", "h", "u", "t"} for e in entries)


def test_the_french_search_finds_the_french_pages_and_the_english_only_ones(out):
    entries = search_entries(out, "fr")
    urls = {entry["u"].partition("#")[0] for entry in entries}
    english_only = {
        docsite.doc_url(name)
        for name in docsite.doc_sources()
        if name not in docsite.translation_sources()
    }
    assert urls == rendered_urls(out / "fr" / "docs", out) | english_only
    assert any(e["u"] == "/fr/docs/setup/#2-le-modèle" and "Ollama" in e["t"] for e in entries)
    assert any(e["u"].startswith("/docs/hub-api/") for e in entries)


NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="needs Node.js")
def test_the_search_finds_and_ranks_as_expected():
    result = subprocess.run(
        [NODE, "--test", "tests/docs.test.js"], cwd=SITE, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]


# --- Features -----------------------------------------------------------------------------


def features(lang: str):
    return docsite.load_features(lang)


def test_the_features_pages_follow_their_structure():
    for lang in ("en", "fr"):
        page = features(lang)
        assert len(page.categories) >= 10
        assert len(page.features) >= 100
        for category in page.categories:
            names = [f.name for f in category.features]
            assert len(names) == len(set(names)), category.title


def test_categories_have_stable_slugs_and_an_optional_picture_or_clip(tmp_path):
    en, fr = features("en"), features("fr")
    assert [c.anchor for c in en.categories] == [c.anchor for c in fr.categories]
    category = docsite.Category("Files & drives", "files", "Drives.", [], alt="A drive searched")
    assert docsite.media_html(category, tmp_path) == ""
    assert "<br><img" not in docsite.readme_overview(
        docsite.FeaturePage("en", "T", "", [category]), "https://lineup-agent.tech", tmp_path
    )
    (tmp_path / "files.webp").write_bytes(b"x")
    assert docsite.media_html(category, tmp_path) == (
        '<img class="media" src="/docs/images/features/files.webp" alt="A drive searched"'
        ' loading="lazy">'
    )
    overview = docsite.readme_overview(
        docsite.FeaturePage("en", "T", "", [category]), "https://lineup-agent.tech", tmp_path
    )
    assert '<br><img src="docs/images/features/files.webp" width="420"' in overview
    (tmp_path / "files.mp4").write_bytes(b"x")
    clip = docsite.media_html(category, tmp_path)
    assert clip.startswith('<video class="media" src="/docs/images/features/files.mp4"')
    assert 'poster="/docs/images/features/files.webp"' in clip
    assert "muted loop playsinline" in clip and 'preload="none"' in clip
    assert "autoplay" not in clip and "data-play-when-seen" in clip
    bad = "# T\n\nIntro.\n\n## Cat\n\nSummary.\n\n- **A**: does a. _Built in._\n"
    with pytest.raises(docsite.DocsError):
        docsite.parse_features(bad, "en")
    with pytest.raises(docsite.DocsError):
        docsite.parse_features(
            bad.replace("## Cat\n", "## Cat\n\n<!-- category: Bad Slug -->\n"), "en"
        )


def test_clips_may_play_and_nothing_else_is_allowed():
    headers = (SITE / "site-headers.conf").read_text()
    csp = re.search(r'Content-Security-Policy "([^"]+)"', headers).group(1)
    assert "media-src 'self'" in csp and "script-src 'self'" in csp and "unsafe" not in csp
    script = (SITE / "src" / "assets" / "features.js").read_text()
    assert "prefers-reduced-motion" in script and "innerHTML" not in script


def test_the_french_page_has_the_same_lines_as_the_english_one():
    en, fr = features("en"), features("fr")
    assert [len(c.features) for c in en.categories] == [len(c.features) for c in fr.categories]
    for a, b in zip(en.features, fr.features, strict=True):
        assert (a.tools, a.hub, a.connectors, a.href, a.kind) == (
            b.tools,
            b.hub,
            b.connectors,
            b.href,
            b.kind,
        ), (
            a.name,
            b.name,
        )


def test_every_registered_feature_and_tool_module_has_a_line():
    hub_features = _load("hub_features_for_docs", PACKAGE / "hub_features.py")
    page = features("en")
    lined_hub = {name for f in page.features for name in f.hub}
    lined_tools = {name for f in page.features for name in f.tools}
    registered = {feature.name for feature in hub_features.FEATURES}
    assert registered - lined_hub == set(), "add a line with <!-- hub: … --> to docs/features.md"
    assert lined_hub - registered == set()
    existing = {path.stem for path in (PACKAGE / "tools").glob("*.py")}
    modules = existing - set(NOT_FEATURES)
    assert modules - lined_tools == set(), "add a line with <!-- tools: … --> to docs/features.md"
    assert lined_tools - existing == set()
    assert set(NOT_FEATURES) <= existing and not set(NOT_FEATURES) & lined_tools
    assert all(reason.strip() for reason in NOT_FEATURES.values())


def test_every_documented_connector_has_a_line():
    text = (ROOT / "docs" / "connectors.md").read_text()
    table = text.split("## Services documented here", 1)[1].split("\n## ", 1)[0]
    documented = set(CONNECTOR_ROW.findall(table))
    assert {"qonto", "private_bridge", "data_gouv"} <= documented
    lined = {name for f in features("en").features for name in f.connectors}
    assert documented - lined == set(), "add a line with <!-- connectors: … --> to docs/features.md"
    assert lined - documented == set(), "a line names a connector docs/connectors.md lacks"


def test_a_line_that_breaks_the_structure_is_refused():
    good = (
        "# T\n\nIntro.\n\n## Cat\n\n<!-- category: cat -->\n\nSummary.\n\n"
        "- **A**: does a. _Built in._ [More](x.md)\n"
    )
    assert docsite.parse_features(good, "en").features[0].built_in
    named = docsite.parse_features(
        good.replace("(x.md)", "(x.md) <!-- tools: a; hub: b; connectors: c, d -->"), "en"
    ).features[0]
    assert (named.tools, named.hub, named.connectors) == (("a",), ("b",), ("c", "d"))
    for bad in (
        good.replace("_Built in._", "_Built-in._"),
        good.replace("_Built in._", "_Optional._"),
        good.replace("- **A**:", "- A:"),
        good.replace("_Built in._", "_Built in: a key._"),
        good + "Some words after the features.\n",
        good.replace("[More](x.md)", "[More](x.md) <!-- tool: a -->"),
    ):
        with pytest.raises(docsite.DocsError):
            docsite.parse_features(bad, "en")


def test_the_readme_overview_is_written_from_the_features_page():
    readme = (ROOT / "README.md").read_text()
    overview = docsite.readme_overview(features("en"), "https://lineup-agent.tech")
    assert docsite.readme_with_overview(readme, overview) == readme, (
        "run python3 site/docsite.py readme"
    )
    for category in features("en").categories:
        assert f"**{category.title}**" in readme
    french = (ROOT / "docs" / "fr" / "README.md").read_text()
    overview = docsite.readme_overview(features("fr"), "https://lineup-agent.tech")
    assert docsite.readme_with_overview(french, overview) == french, (
        "run python3 site/docsite.py readme"
    )
    assert "(../features.fr.md)" in overview and "/fr/features/" in overview


def test_the_features_pages_are_built_in_both_languages(out):
    for lang in ("en", "fr"):
        page = (out / lang / "features" / "index.html").read_text()
        assert f'<html lang="{lang}">' in page and "{{" not in page and "[[" not in page
        for category in features(lang).categories:
            assert f'id="{category.anchor}"' in page
        home = (out / lang / "index.html").read_text()
        assert f'href="/{lang}/features/"' in home
        docs = docsite.doc_url("README", lang)
        assert f'href="{docs}"' in home and f'href="{docs}setup/"' in home
        assert f'href="{docs}"' in page
        assert "/blob/main/docs" not in home
    assert 'href="/docs/#security-model"' in (out / "en" / "index.html").read_text()
    french = (out / "fr" / "index.html").read_text()
    assert re.search(r'href="/fr/docs/#[^"]+"', french) and 'href="/docs/' not in french
    assert 'href="/fr/docs/faq/#quest-ce-qui-sort-de-mon-serveur-"' in french
    assert 'href="/docs/faq/#what-leaves-my-server"' in (out / "en" / "index.html").read_text()


# --- The French docs ----------------------------------------------------------------------

TRANSLATED = docsite.translation_sources()


def test_the_french_docs_are_built_with_french_words_around_them(out):
    assert TRANSLATED, "docs/fr/ holds the French pages"
    placeholders = set(
        re.findall(r"\{\{\w+\}\}|\[\[\w+\]\]", (SITE / "src" / "doc.html").read_text())
    )
    for name in TRANSLATED:
        page = (out / docsite.doc_url(name, "fr").strip("/") / "index.html").read_text()
        assert '<html lang="fr">' in page and not any(p in page for p in placeholders), name
        assert f"/edit/main/docs/fr/{name}.md" in page
        for words in ("Chercher dans la documentation", "Toutes les pages", "Aller au contenu"):
            assert words in page, (name, words)
        assert 'data-results="{n} résultats" data-none="Aucun résultat"' in page
        assert 'href="/fr/features/"' in page and "Modifier sur GitHub" in page
    setup = (out / "fr" / "docs" / "setup" / "index.html").read_text()
    assert '<h2 id="toc-title">Sur cette page</h2>' in setup
    assert "<span>Précédent</span>" in setup and "<span>Suivant</span>" in setup
    english = (out / "docs" / "setup" / "index.html").read_text()
    assert '<html lang="en">' in english and "On this page" in english


def test_pages_with_no_twin_are_english_only_and_listed_apart_in_french(out):
    english_only = [name for name in docsite.doc_sources() if name not in TRANSLATED]
    assert english_only
    setup = (out / "fr" / "docs" / "setup" / "index.html").read_text()
    sidebar = setup[
        setup.index('id="docs-nav"') : setup.index("</nav>", setup.index('id="docs-nav"'))
    ]
    group = sidebar.index("<h2>Pour les techniciens (en anglais)</h2>")
    for name in english_only:
        assert not (out / "fr" / "docs" / name).exists(), name
        link = f'<a href="{docsite.doc_url(name)}" hreflang="en" lang="en">'
        assert sidebar.index(link) > group, name
    for name in TRANSLATED:
        assert sidebar.index(f'href="{docsite.doc_url(name, "fr")}"') < group, name
    pager = setup[setup.index('class="pager"') :]
    assert "/docs/hub-api/" not in pager


def test_every_page_switches_to_its_twin(out):
    for name in docsite.doc_sources():
        en_url, fr_url = docsite.doc_url(name), docsite.doc_url(name, "fr")
        english = (out / en_url.strip("/") / "index.html").read_text()
        switch = english[english.index('<span class="langs">') :]
        assert f'<a href="{en_url}" hreflang="en" lang="en" aria-current="page">English' in switch
        if name in TRANSLATED:
            assert f'<a href="{fr_url}" hreflang="fr" lang="fr">Français</a>' in switch
            assert (
                f'<link rel="alternate" hreflang="fr" href="https://lineup-agent.tech{fr_url}">'
                in english
            )
            french = (out / fr_url.strip("/") / "index.html").read_text()
            assert f'<a href="{en_url}" hreflang="en" lang="en">English</a>' in french
            assert 'hreflang="x-default" href="https://lineup-agent.tech' + en_url in french
        else:
            assert '<a href="/fr/docs/" hreflang="fr" lang="fr">Français</a>' in switch
            assert 'rel="alternate"' not in english


def test_links_to_a_page_with_a_twin_land_on_the_twin_at_the_same_heading():
    links = docsite.site_links("https://github.com/example/lineup", "fr")
    assert links.resolve("setup.md#2-the-model", "docs/features.fr.md") == (
        "/fr/docs/setup/#2-le-modèle"
    )
    assert links.resolve("../setup.md#2-the-model", "docs/fr/faq.md") == (
        "/fr/docs/setup/#2-le-modèle"
    )
    assert links.resolve("../hub-api.md", "docs/fr/hub.md") == "/docs/hub-api/"
    assert links.resolve("../features.fr.md#learns", "docs/fr/README.md") == "/fr/features/#learns"
    assert links.resolve("#2-the-model", "docs/fr/setup.md") == "#2-le-modèle"
    assert links.resolve("javascript:alert(1)", "docs/fr/setup.md") is None
    assert links.resolve("../../../etc/passwd", "docs/fr/setup.md") is None
    english = docsite.site_links("https://github.com/example/lineup")
    assert english.resolve("setup.md#2-the-model", "docs/features.md") == "/docs/setup/#2-the-model"


def test_french_pages_keep_one_heading_for_each_english_one():
    assert docsite.heading_mismatches() == []


def test_every_french_page_follows_the_current_english_page():
    behind = [t.advice for t in docsite.translations() if t.behind]
    assert not behind, "\n".join(behind)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repository of two pages, one translated."""
    (tmp_path / "docs" / "fr").mkdir(parents=True)
    (tmp_path / "README.md").write_text(
        f"# Lineup\n\n## Start\n\n{docsite.README_START}\nold\n{docsite.README_END}\n"
    )
    (tmp_path / "docs" / "hub.md").write_text(
        "# The hub\n\n## Pairing\n\nSee [the API](hub-api.md#routes) and [start](#pairing).\n"
    )
    (tmp_path / "docs" / "hub-api.md").write_text("# Hub API\n\n## Routes\n")
    (tmp_path / "docs" / "fr" / "hub.md").write_text(
        "# Le hub\n\n## Appairage\n\nVoir [l'API](hub-api.md#routes) et [début](#pairing).\n"
    )
    for name, value in (("ROOT", tmp_path), ("DOCS", tmp_path / "docs")):
        monkeypatch.setattr(docsite, name, value)
    monkeypatch.setattr(docsite, "TRANSLATIONS", tmp_path / "docs" / "fr")
    monkeypatch.setattr(docsite, "COMMUNITY", ())
    return tmp_path


def test_stamping_records_the_english_text_and_rewrites_the_links(repo):
    with pytest.raises(docsite.DocsError, match="front matter"):
        docsite.translations()
    docsite.stamp("hub")
    text = (repo / "docs" / "fr" / "hub.md").read_text()
    english = (repo / "docs" / "hub.md").read_text()
    digest = docsite.hashlib.sha256(english.encode()).hexdigest()
    assert text.startswith(f"---\nsource: docs/hub.md\nsource-sha256: {digest}\n---\n\n# Le hub")
    assert "[l'API](../hub-api.md#routes)" in text and "[début](#appairage)" in text
    docsite.stamp("hub")
    assert (repo / "docs" / "fr" / "hub.md").read_text() == text
    assert [t.behind for t in docsite.translations()] == [False]


def test_a_changed_english_page_names_the_french_page_to_translate_again(repo, capsys):
    docsite.stamp("hub")
    (repo / "docs" / "hub.md").write_text((repo / "docs" / "hub.md").read_text() + "\nMore.\n")
    (stale,) = docsite.translations()
    assert stale.behind
    assert "docs/hub.md changed since docs/fr/hub.md was translated" in stale.advice
    assert "translations --stamp hub" in stale.advice
    assert docsite.main(["translations"]) == 1
    assert "docs/fr/hub.md: BEHIND" in capsys.readouterr().out
    docsite.stamp("hub")
    assert docsite.main(["translations"]) == 0


def test_the_readme_features_block_is_left_out_of_the_hash(repo):
    readme = (repo / "README.md").read_text()
    moved = readme.replace("\nold\n", "\n220 features\n")
    assert docsite.source_hash("README.md", readme) == docsite.source_hash("README.md", moved)
    assert docsite.source_hash("README.md", readme) != docsite.source_hash(
        "README.md", readme.replace("## Start", "## Begin")
    )


def test_a_french_page_with_no_english_page_or_other_headings_is_refused(repo):
    (repo / "docs" / "fr" / "nothing.md").write_text("# Rien\n")
    with pytest.raises(docsite.DocsError, match="no English page"):
        docsite.translation_sources()
    (repo / "docs" / "fr" / "nothing.md").unlink()
    (repo / "docs" / "fr" / "hub.md").write_text("# Le hub\n\n### Appairage\n")
    (wrong,) = docsite.heading_mismatches()
    assert wrong.startswith("docs/fr/hub.md: 2 headings (levels [1, 3]), docs/hub.md has 2")
