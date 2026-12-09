"""The docs and the features page of lineup-agent.tech, written from the repository's Markdown
by site/build.py.

- docs/*.md, README.md (/docs/), CONTRIBUTING.md and SECURITY.md become /docs/<page>/:
  Markdown through markdown-it-py; the raw HTML a doc holds goes through an allow-list (a
  few tags, src/href/alt/width only, rewritten like every link), everything else dropped or
  shown as text, since pull requests from anyone change the docs; links between docs
  rewritten to the site's addresses, links to other files of the repository to GitHub;
  code coloured on the server by Pygments; a search index for assets/docs.js.
- docs/fr/<page>.md, the French twin of a page, becomes /fr/docs/<page>/ (docs/fr/README.md
  is /fr/docs/). Its front matter names the English page and the hash of the English text it
  was translated from, so a test fails when the English page moves on; its headings follow
  the English ones one for one, which maps the English anchors to the French ones. Pages
  with no twin stay English, listed apart in the French sidebar.
- docs/features.md and docs/features.fr.md (one line per feature, a fixed structure that
  parse_features checks) become /en/features/ and /fr/features/, and the README's overview
  between its two markers (python3 site/docsite.py readme writes it, in both READMEs).

    python3 site/docsite.py readme [--check]
    python3 site/docsite.py translations [--stamp <page>...]
"""

from __future__ import annotations

import hashlib
import html
import json
import posixpath
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS = ROOT / "docs"
TRANSLATIONS = DOCS / "fr"
README = ROOT / "README.md"
NAV = HERE / "src" / "docs-nav.json"
LANGS = ("en", "fr")
FEATURE_SOURCES = {"en": "docs/features.md", "fr": "docs/features.fr.md"}
README_START = "<!-- features:start -->"
README_END = "<!-- features:end -->"
# Files of docs/ copied next to the pages, for the docs' images and clips. No SVG: opened on
# its own it is a document of the site's origin.
ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4"}


class DocsError(ValueError):
    pass


# --- Markdown ---------------------------------------------------------------------------


def slugify(text: str) -> str:
    """The anchor GitHub gives a heading, so links written for GitHub land on the site too."""
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


ALLOWED_TAGS = {"a", "b", "br", "code", "details", "em", "i", "img", "kbd"}
ALLOWED_TAGS |= {"p", "strong", "sub", "summary", "sup"}
VOID_TAGS = {"br", "img"}
# Dropped with what they hold (in a block of HTML; inline, what they hold is shown as text).
DROPPED_TAGS = {"iframe", "math", "noscript", "object", "script", "style", "svg", "template"}
DROPPED_TAGS |= {"textarea", "title"}


class _Sanitizer(HTMLParser):
    """Raw HTML of a doc, re-written from an allow-list: comments, unknown tags and every
    attribute but a link's href and an image's src, alt and size are left out."""

    def __init__(self, links: Links, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self.links, self.source = links, source
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROPPED_TAGS:
            self.skip += 1
        elif not self.skip and tag in ALLOWED_TAGS:
            self.out.append(self._tag(tag, {k: v or "" for k, v in attrs}))
            if tag not in VOID_TAGS:
                self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.skip and tag in ALLOWED_TAGS and tag not in DROPPED_TAGS:
            self.out.append(self._tag(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag: str) -> None:
        if tag in DROPPED_TAGS:
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self.out.append(f"</{tag}>")
            if tag in self.open:
                self.open.remove(tag)

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.out.append(html.escape(data, quote=False))

    def _tag(self, tag: str, attrs: dict[str, str]) -> str:
        if tag == "img":
            src = self.links.resolve(attrs.get("src", ""), self.source) or ""
            alt = html.escape(attrs.get("alt", ""))
            if src.startswith("https://"):
                return f'<a href="{html.escape(src)}">{alt or html.escape(src)}</a>'
            if not src.startswith("/"):
                return alt
            size = "".join(
                f' {name}="{attrs[name]}"'
                for name in ("width", "height")
                if attrs.get(name, "").isdigit()
            )
            return f'<img src="{html.escape(src)}" alt="{alt}"{size} loading="lazy">'
        if tag == "a":
            href = self.links.resolve(attrs.get("href", ""), self.source)
            return f'<a href="{html.escape(href)}">' if href else "<a>"
        if tag == "p" and attrs.get("align", "").lower() == "center":
            return '<p class="center">'
        return f"<{tag}>"


def sanitize(raw: str, links: Links, source: str, block: bool) -> str:
    parser = _Sanitizer(links, source)
    parser.feed(raw)
    parser.close()
    closing = "".join(f"</{tag}>" for tag in reversed(parser.open)) if block else ""
    return "".join(parser.out) + closing


def _raw_html(block: bool):
    def rule(self, tokens, idx, options, env) -> str:
        return sanitize(tokens[idx].content, env["links"], env["source"], block)

    return rule


def _highlight(code: str, lang: str, _attrs: str) -> str:
    if not lang:
        return ""
    try:
        lexer = get_lexer_by_name(lang.split()[0].lower())
    except ClassNotFound:
        return ""
    return highlight(code, lexer, HtmlFormatter(nowrap=True, classprefix="hl-"))


def _image(self, tokens, idx, options, env) -> str:
    token = tokens[idx]
    src = token.attrGet("src") or ""
    alt = self.renderInlineAsText(token.children or [], options, env)
    if src.startswith("/"):
        return f'<img src="{html.escape(src)}" alt="{html.escape(alt)}" loading="lazy">'
    if src.startswith("https://"):
        return f'<a href="{html.escape(src)}">{html.escape(alt or src)}</a>'
    return html.escape(alt)


def _heading_close(self, tokens, idx, options, env) -> str:
    anchor = tokens[idx - 2].attrGet("id")
    link = f'<a class="anchor" href="#{html.escape(anchor)}" aria-hidden="true" tabindex="-1">#</a>'
    return f"{link}</{tokens[idx].tag}>\n"


def markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": True, "linkify": False, "typographer": False}).enable(
        ["table", "strikethrough"]
    )
    md.options["highlight"] = _highlight
    md.add_render_rule("html_block", _raw_html(block=True))
    md.add_render_rule("html_inline", _raw_html(block=False))
    md.add_render_rule("image", _image)
    md.add_render_rule("heading_close", _heading_close)
    md.add_render_rule("table_open", lambda *_: '<div class="table"><table>\n')
    md.add_render_rule("table_close", lambda *_: "</table></div>\n")
    return md


@dataclass
class Links:
    """Where a link of the repository's Markdown leads on the site. For the French pages,
    twins sends a page that has a French twin to the twin, and anchors maps the English
    page's anchors to the twin's."""

    repo_url: str
    routes: dict[str, str]
    twins: dict[str, str] = field(default_factory=dict)
    anchors: dict[str, dict[str, str]] = field(default_factory=dict)

    def resolve(self, href: str, source: str) -> str | None:
        href = href.strip()
        if href.startswith("#"):
            return "#" + self.anchors.get(source, {}).get(href[1:], href[1:])
        if re.match(r"^(https?:|mailto:)", href, re.I):
            return href
        if re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I) or href.startswith("//"):
            return None
        path, _, fragment = href.partition("#")
        if not path:
            return f"#{fragment}" if fragment else None
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
        if target.startswith(".."):
            return None
        target = self.twins.get(target, target)
        fragment = self.anchors.get(target, {}).get(fragment, fragment)
        fragment = f"#{fragment}" if fragment else ""
        if target in self.routes:
            return self.routes[target] + fragment
        for lang, features in FEATURE_SOURCES.items():
            if target == features:
                return f"/{lang}/features/{fragment}"
        if target.startswith("docs/") and Path(target).suffix.lower() in ASSET_SUFFIXES:
            return f"/{target}"
        return f"{self.repo_url}/blob/main/{target}{fragment}"


def plain(children) -> str:
    words = []
    for child in children or []:
        if child.type in ("text", "code_inline"):
            words.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            words.append(" ")
    return "".join(words)


@dataclass
class Section:
    heading: str
    anchor: str
    level: int
    text: list[str] = field(default_factory=list)


@dataclass
class Rendered:
    title: str
    html: str
    toc: list[Section]
    sections: list[Section]
    links: list[tuple[str, str]]
    headings: list[tuple[int, str]] = field(default_factory=list)


def _unique(anchor: str, seen: dict[str, int]) -> str:
    if anchor in seen:
        seen[anchor] += 1
        return f"{anchor}-{seen[anchor]}"
    seen[anchor] = 0
    return anchor


def headings(md: MarkdownIt, text: str) -> list[tuple[int, str]]:
    """Every heading of a page, (level, anchor), in order."""
    tokens = md.parse(text)
    seen: dict[str, int] = {}
    return [
        (int(token.tag[1]), _unique(slugify(plain(tokens[i + 1].children)), seen))
        for i, token in enumerate(tokens)
        if token.type == "heading_open"
    ]


def render_markdown(md: MarkdownIt, text: str, source: str, links: Links) -> Rendered:
    tokens = md.parse(text)
    seen: dict[str, int] = {}
    title = ""
    sections = [Section("", "", 1)]
    found: list[tuple[str, str]] = []
    all_headings: list[tuple[int, str]] = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            words = plain(tokens[i + 1].children)
            anchor = _unique(slugify(words), seen)
            token.attrSet("id", anchor)
            level = int(token.tag[1])
            all_headings.append((level, anchor))
            if level == 1 and not title:
                title = words
            elif level in (2, 3):
                sections.append(Section(words, anchor, level))
            continue
        if token.type == "inline":
            for child in token.children or []:
                for name in ("href", "src"):
                    value = child.attrGet(name)
                    if value is None:
                        continue
                    found.append((value, source))
                    resolved = links.resolve(value, source)
                    if resolved is None:
                        child.attrs.pop(name, None)
                    else:
                        child.attrSet(name, resolved)
            if tokens[i - 1].type != "heading_open":
                sections[-1].text.append(plain(token.children))
        elif token.type in ("fence", "code_block"):
            sections[-1].text.append(token.content)
    body = md.renderer.render(tokens, md.options, {"links": links, "source": source})
    toc = [s for s in sections if s.level in (2, 3)]
    return Rendered(title, body, toc, sections, found, all_headings)


def inline_html(md: MarkdownIt, text: str, source: str, links: Links) -> str:
    tokens = md.parseInline(text)
    for token in tokens:
        for child in token.children or []:
            href = child.attrGet("href")
            if href is not None:
                resolved = links.resolve(href, source)
                if resolved is None:
                    child.attrs.pop("href", None)
                else:
                    child.attrSet("href", resolved)
    return md.renderer.render(tokens, md.options, {"links": links, "source": source})


# --- Features -----------------------------------------------------------------------------

WORDS = {
    "en": {"built_in": "Built in", "optional": "Optional", "soon": "Coming soon"},
    "fr": {"built_in": "Intégré", "optional": "En option", "soon": "Bientôt"},
}
_ITEM = re.compile(
    r"^- \*\*(?P<name>[^*]+)\*\*\s?: (?P<text>.+?) _(?P<tag>[^_:()]+?)"
    r"(?: \((?P<note>[^)]+)\))?(?:\s?: (?P<needs>[^_]+?))?\._"
    r"(?: \[(?P<more>[^\]]+)\]\((?P<href>[^)\s]+)\))?"
    r"(?: <!-- (?P<keys>[^>]*?) -->)?$"
)
# What a line names: modules of tools/, features of hub_features.FEATURES, and the services
# docs/connectors.md documents (its "Services documented here" table).
_KEYS = re.compile(r"^(tools|hub|connectors): ([a-z0-9_]+(?:, [a-z0-9_]+)*)$")
_CATEGORY = re.compile(
    r"^<!-- category: (?P<slug>[a-z][a-z0-9-]{0,30})(?:; alt: (?P<alt>[^<>]+))? -->$"
)
MEDIA = DOCS / "images" / "features"
IMAGE_SUFFIXES = (".webp", ".png", ".jpg", ".gif")


@dataclass
class Feature:
    name: str
    text: str
    kind: str
    note: str
    needs: str
    more: str
    href: str
    tools: tuple[str, ...]
    hub: tuple[str, ...]
    connectors: tuple[str, ...] = ()

    @property
    def built_in(self) -> bool:
        return self.kind == "built_in"


@dataclass
class Category:
    """A category; its anchor is the stable slug of its comment line, the same in every
    language, and names its optional picture or clip, docs/images/features/<anchor>.*"""

    title: str
    anchor: str
    summary: str
    features: list[Feature]
    alt: str = ""


@dataclass
class FeaturePage:
    lang: str
    title: str
    intro: str
    categories: list[Category]

    @property
    def features(self) -> list[Feature]:
        return [f for c in self.categories for f in c.features]


def _keys(raw: str | None, where: str) -> dict[str, tuple[str, ...]]:
    keys: dict[str, tuple[str, ...]] = {"tools": (), "hub": (), "connectors": ()}
    for part in (raw or "").split(";"):
        part = part.strip()
        if not part:
            continue
        match = _KEYS.match(part)
        if not match:
            raise DocsError(f"{where}: keys are 'tools: a, b; hub: c; connectors: d', not {part!r}")
        keys[match.group(1)] = tuple(match.group(2).split(", "))
    return keys


def parse_features(text: str, lang: str) -> FeaturePage:
    """docs/features.md's fixed structure: a title, an intro, then for each category a
    heading, one summary paragraph and one line per feature."""
    words = WORDS[lang]
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        raise DocsError("line 1: the page starts with '# <title>'")
    title, intro, categories = lines[0][2:].strip(), [], []
    paragraph: list[str] = []
    for number, line in enumerate(lines[1:], start=2):
        where = f"line {number}"
        if line.startswith("## "):
            name = line[3:].strip()
            categories.append(Category(name, "", "", []))
            paragraph = []
        elif categories and line.startswith("<!-- category:"):
            match = _CATEGORY.match(line)
            if not match or categories[-1].anchor or categories[-1].summary:
                raise DocsError(
                    f"{where}: right under the heading, '<!-- category: <slug> -->' "
                    "(optionally '; alt: <the picture in words>')"
                )
            categories[-1].anchor = match.group("slug")
            categories[-1].alt = (match.group("alt") or "").strip()
        elif not categories:
            intro.append(line)
        elif line.startswith("- "):
            match = _ITEM.match(line)
            if not match:
                raise DocsError(
                    f"{where}: a feature is '- **Name**: what it does. _{words['built_in']}._ "
                    f"or _{words['optional']}: what it needs._ [link](page.md)'"
                )
            tag = match.group("tag").strip()
            kinds = {word: kind for kind, word in words.items()}
            if tag not in kinds:
                raise DocsError(f"{where}: {tag!r} is not one of {', '.join(words.values())}")
            kind = kinds[tag]
            if (kind == "optional") != bool(match.group("needs")):
                raise DocsError(f"{where}: an optional feature says what it needs, and only it")
            keys = _keys(match.group("keys"), where)
            categories[-1].features.append(
                Feature(
                    name=match.group("name").strip(),
                    text=match.group("text").strip(),
                    kind=kind,
                    note=match.group("note") or "",
                    needs=(match.group("needs") or "").strip(),
                    more=match.group("more") or "",
                    href=match.group("href") or "",
                    tools=keys["tools"],
                    hub=keys["hub"],
                    connectors=keys["connectors"],
                )
            )
        elif line.strip():
            if categories[-1].features:
                raise DocsError(f"{where}: after the features of a category, only features")
            paragraph.append(line.strip())
            categories[-1].summary = " ".join(paragraph)
    for category in categories:
        if not category.anchor:
            raise DocsError(f"{category.title}: no '<!-- category: <slug> -->' line")
        if not category.summary or not category.features:
            raise DocsError(f"{category.title}: a summary paragraph and at least one feature")
    slugs = [category.anchor for category in categories]
    if len(slugs) != len(set(slugs)):
        raise DocsError("two categories have the same slug")
    if not categories:
        raise DocsError("no category ('## <name>')")
    return FeaturePage(lang, title, "\n".join(intro).strip(), categories)


def load_features(lang: str) -> FeaturePage:
    return parse_features((ROOT / FEATURE_SOURCES[lang]).read_text(), lang)


def category_media(category: Category, media: Path | None = None) -> dict[str, str]:
    """The category's picture or clip in docs/images/features/, by its slug: a clip
    (<slug>.mp4, with <slug>.webp as its poster when there is one), else a picture. Empty
    when there is none: the pages then show nothing for it."""
    media = media or MEDIA
    found: dict[str, str] = {}
    for suffix in IMAGE_SUFFIXES:
        if (media / f"{category.anchor}{suffix}").is_file():
            found["image"] = f"images/features/{category.anchor}{suffix}"
            break
    if (media / f"{category.anchor}.mp4").is_file():
        found["video"] = f"images/features/{category.anchor}.mp4"
    return found


def media_html(category: Category, media: Path | None = None) -> str:
    found = category_media(category, media)
    alt = html.escape(category.alt or category.title)
    if "video" in found:
        poster = f' poster="/docs/{found["image"]}"' if "image" in found else ""
        return (
            f'<video class="media" src="/docs/{found["video"]}"{poster} muted loop playsinline'
            f' preload="none" aria-label="{alt}" data-play-when-seen></video>'
        )
    if "image" in found:
        return f'<img class="media" src="/docs/{found["image"]}" alt="{alt}" loading="lazy">'
    return ""


# The README's overview in each language: README.md, and docs/fr/README.md one folder down.
OVERVIEW = {
    "en": {
        "readme": "README.md",
        "docs": "docs/",
        "colon": ":",
        "head": "{total} features in {categories} categories, each in a line here:",
        "all": "**[All {total} features, one line each]({docs}features.md)**, also on",
    },
    "fr": {
        "readme": "docs/fr/README.md",
        "docs": "../",
        "colon": " :",
        "head": "{total} fonctions en {categories} catégories, chacune en une ligne ici :",
        "all": "**[Les {total} fonctions, une ligne chacune]({docs}features.fr.md)**, aussi sur",
    },
}


def readme_overview(page: FeaturePage, site_url: str, media: Path | None = None) -> str:
    words = OVERVIEW[page.lang]
    rows = []
    for c in page.categories:
        row = f"- **{c.title}** ({len(c.features)}){words['colon']} {c.summary}"
        image = category_media(c, media).get("image")
        if image:
            alt = html.escape(c.alt or c.title)
            row += f'<br><img src="{words["docs"]}{image}" width="420" alt="{alt}">'
        rows.append(row)
    total, categories = len(page.features), len(page.categories)
    return "\n".join(
        [
            README_START,
            words["head"].format(total=total, categories=categories),
            "",
            *rows,
            "",
            words["all"].format(total=total, docs=words["docs"])
            + f" [{site_url.removeprefix('https://')}]({site_url}/{page.lang}/features/).",
            README_END,
        ]
    )


def readme_with_overview(readme: str, overview: str) -> str:
    start, end = readme.find(README_START), readme.find(README_END)
    if start < 0 or end < start:
        raise DocsError(f"README.md has no {README_START} … {README_END} block")
    return readme[:start] + overview + readme[end + len(README_END) :]


def features_html(md: MarkdownIt, page: FeaturePage, links: Links, text: dict[str, str]) -> str:
    source = FEATURE_SOURCES[page.lang]
    total = len(page.features)
    built_in = sum(f.built_in for f in page.features)
    count = (
        text["features_count"]
        .replace("{features}", str(total))
        .replace("{categories}", str(len(page.categories)))
        .replace("{built_in}", str(built_in))
    )
    chips = "".join(
        f'<li><a href="#{html.escape(c.anchor)}">{html.escape(c.title)}'
        f"<span>{len(c.features)}</span></a></li>"
        for c in page.categories
    )
    intro = render_markdown(md, page.intro, source, links).html
    jump = html.escape(text["features_jump"])
    out = [
        '<section class="features-hero" aria-labelledby="features-title">',
        f'<h1 id="features-title">{html.escape(page.title)}</h1>',
        f'<div class="lead">{intro}</div>',
        f'<p class="stats">{html.escape(count)}</p>',
        f'<nav class="chips" aria-label="{jump}"><ul>{chips}</ul></nav>',
        "</section>",
    ]
    for category in page.categories:
        anchor = html.escape(category.anchor)
        out.append(f'<section class="feature-group" id="{anchor}" aria-labelledby="{anchor}-t">')
        out.append(f'<header><h2 id="{anchor}-t">{html.escape(category.title)}</h2>')
        summary = inline_html(md, category.summary, source, links)
        out.append(f"<p>{summary}</p></header>")
        out.append(media_html(category))
        out.append('<ul class="feature-list">')
        for feature in category.features:
            badge = WORDS[page.lang][feature.kind]
            css = feature.kind.replace("_", "-")
            out.append("<li>")
            out.append(
                f'<div class="feature-head"><h3>{html.escape(feature.name)}</h3>'
                f'<span class="badge {css}">{html.escape(badge)}</span></div>'
            )
            sentence = feature.text[:1].upper() + feature.text[1:]
            out.append(f"<p>{inline_html(md, sentence, source, links)}</p>")
            detail = feature.needs or feature.note
            if detail:
                label = text["features_needs"] if feature.needs else text["features_note"]
                out.append(
                    f'<p class="needs"><span>{html.escape(label)}</span> '
                    f"{inline_html(md, detail, source, links)}</p>"
                )
            if feature.href:
                target = links.resolve(feature.href, source)
                if target:
                    out.append(
                        f'<a class="more" href="{html.escape(target)}">'
                        f"{html.escape(feature.more)}</a>"
                    )
            out.append("</li>")
        out.append("</ul></section>")
    return "\n".join(out)


def categories_html(page: FeaturePage) -> str:
    """The landing page's list of categories, each leading to its part of the features page."""
    items = []
    for category in page.categories:
        href = f"/{page.lang}/features/#{category.anchor}"
        items.append(
            f'<li><a href="{html.escape(href)}"><strong>{html.escape(category.title)}</strong>'
            f"<span>{len(category.features)}</span></a>"
            f"<p>{html.escape(category.summary)}</p></li>"
        )
    return '<ul class="categories">' + "".join(items) + "</ul>"


# --- Docs ---------------------------------------------------------------------------------


@dataclass
class Doc:
    name: str
    source: str
    url: str
    label: str
    topic: str
    rendered: Rendered
    lang: str = "en"
    # The same page in the other language, when there is one.
    twin: str = ""

    @property
    def title(self) -> str:
        """The page's heading; the README's is the project's name, so it is the overview."""
        if self.name == "README":
            return self.label
        return self.rendered.title or self.label


def nav() -> dict:
    return json.loads(NAV.read_text())


def nav_topics() -> list[dict]:
    return nav()["topics"]


def doc_words(lang: str) -> dict[str, str]:
    """The words of the docs' pages around the page itself (search, menu, pager…)."""
    return nav()["words"][lang]


COMMUNITY = ("CONTRIBUTING.md", "SECURITY.md")
DOC_NAME = re.compile(r"[a-z0-9-]+")


def doc_sources() -> dict[str, str]:
    """Every page the docs show, by name: README.md as the overview, docs/*.md but the
    features (they have their own page), the design notes of docs/design/*.md as
    `design-<name>`, and the community files at the root."""
    sources = {"README": "README.md"}
    features = {Path(p).name for p in FEATURE_SOURCES.values()}
    pages = [(path, path.stem) for path in sorted(DOCS.glob("*.md")) if path.name not in features]
    pages += [(path, f"design-{path.stem}") for path in sorted((DOCS / "design").glob("*.md"))]
    for path, name in pages:
        source = f"docs/{path.relative_to(DOCS).as_posix()}"
        # The name becomes a path and a link of the site.
        if not DOC_NAME.fullmatch(path.stem):
            raise DocsError(f"{source}: a page's name is lowercase words and dashes")
        if name in sources:
            raise DocsError(f"{source}: /docs/{name}/ is already {sources[name]}")
        sources[name] = source
    for name in COMMUNITY:
        if (ROOT / name).is_file():
            sources[Path(name).stem.lower()] = name
    return sources


def doc_url(name: str, lang: str = "en") -> str:
    base = "/docs/" if lang == "en" else f"/{lang}/docs/"
    return base if name == "README" else f"{base}{name}/"


# --- Translations -------------------------------------------------------------------------

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def front_matter(text: str) -> tuple[dict[str, str], str]:
    """The `key: value` lines between the two `---` a translated page starts with, and the
    page without them."""
    match = _FRONT_MATTER.match(text)
    if not match:
        return {}, text
    meta = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    return meta, text[match.end() :].lstrip("\n")


def source_hash(source: str, text: str) -> str:
    """What a translation records of its English page. The README's features overview is
    left out: it is written from the features pages, in both languages, by `readme`."""
    if source == "README.md":
        start, end = text.find(README_START), text.find(README_END)
        if 0 <= start < end:
            text = text[:start] + text[end:]
    return hashlib.sha256(text.encode()).hexdigest()


def translation_sources() -> dict[str, str]:
    """The French twins, by the name of their English page."""
    english = doc_sources()
    found: dict[str, str] = {}
    if not TRANSLATIONS.is_dir():
        return found
    for path in sorted(TRANSLATIONS.glob("*.md")):
        if path.stem not in english:
            raise DocsError(f"docs/fr/{path.name}: there is no English page of that name")
        found[path.stem] = f"docs/fr/{path.name}"
    return found


def read_page(source: str) -> str:
    """A page's Markdown, without the front matter of a translation."""
    return front_matter((ROOT / source).read_text())[1]


@dataclass
class Translation:
    name: str
    source: str
    english: str
    recorded: str
    current: str

    @property
    def behind(self) -> bool:
        return self.recorded != self.current

    @property
    def advice(self) -> str:
        return (
            f"{self.english} changed since {self.source} was translated: bring the French page "
            f"in line (git log -p {self.english} shows what changed), then run "
            f"python3 site/docsite.py translations --stamp {self.name}"
        )


def translations() -> list[Translation]:
    english = doc_sources()
    found = []
    for name, source in translation_sources().items():
        meta, _ = front_matter((ROOT / source).read_text())
        if meta.get("source") != english[name]:
            raise DocsError(f"{source}: its front matter starts with 'source: {english[name]}'")
        current = source_hash(english[name], (ROOT / english[name]).read_text())
        found.append(
            Translation(name, source, english[name], meta.get("source-sha256", ""), current)
        )
    return found


def heading_mismatches(md: MarkdownIt | None = None) -> list[str]:
    """French pages whose headings don't follow their English page's one for one."""
    md = md or markdown()
    english = doc_sources()
    wrong = []
    for name, source in translation_sources().items():
        en = [level for level, _ in headings(md, read_page(english[name]))]
        fr = [level for level, _ in headings(md, read_page(source))]
        if en != fr:
            wrong.append(
                f"{source}: {len(fr)} headings (levels {fr}), {english[name]} has {len(en)} "
                f"(levels {en}); keep one French heading for each English one"
            )
    return wrong


def anchor_map(md: MarkdownIt, english: str, french: str) -> dict[str, str]:
    """The English page's anchors to its twin's, heading by heading; nothing when the two
    don't have the same headings (heading_mismatches says so)."""
    en, fr = headings(md, english), headings(md, french)
    if [level for level, _ in en] != [level for level, _ in fr]:
        return {}
    return {a: b for (_, a), (_, b) in zip(en, fr, strict=True) if a != b}


def site_links(repo_url: str, lang: str = "en", md: MarkdownIt | None = None) -> Links:
    """In French, a link to a page that has a twin leads to the twin, at the same heading."""
    english = doc_sources()
    routes = {source: doc_url(name) for name, source in english.items()}
    if lang == "en":
        return Links(repo_url, routes)
    md = md or markdown()
    twins = {"docs/features.md": FEATURE_SOURCES[lang]}
    anchors = {}
    for name, source in translation_sources().items():
        routes[source] = doc_url(name, lang)
        twins[english[name]] = source
        anchors[source] = anchor_map(md, read_page(english[name]), read_page(source))
    return Links(repo_url, routes, twins, anchors)


_FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.M | re.S)
_TARGET = re.compile(r"(\]\()([^)\s]+)(\))|(\b(?:href|src)=[\"'])([^\"']+)([\"'])")


def localize_links(text: str, name: str, links: Links) -> str:
    """The links of a page translated with its English link targets, rewritten for
    docs/fr/: a page with a twin leads to the twin at the matching heading, the others to
    the English page. A target that already works from docs/fr/ is left as it is."""
    english = doc_sources()[name]
    here = translation_sources().get(name, f"docs/fr/{name}.md")

    def target(href: str) -> str:
        if re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I) or href.startswith("//"):
            return href
        path, _, fragment = href.partition("#")
        if not path:
            mapped = links.anchors.get(here, {}).get(fragment, fragment)
            return f"#{mapped}" if fragment else href
        local = posixpath.normpath(posixpath.join("docs/fr", path))
        if local in links.routes or (ROOT / local).exists():
            repo_path = local
        else:
            repo_path = posixpath.normpath(posixpath.join(posixpath.dirname(english), path))
        if repo_path.startswith(".."):
            return href
        repo_path = links.twins.get(repo_path, repo_path)
        fragment = links.anchors.get(repo_path, {}).get(fragment, fragment)
        new = posixpath.relpath(repo_path, "docs/fr")
        return f"{new}#{fragment}" if fragment else new

    def fix(match: re.Match[str]) -> str:
        if match.group(1):
            return match.group(1) + target(match.group(2)) + match.group(3)
        return match.group(4) + target(match.group(5)) + match.group(6)

    out, last = [], 0
    for code in _FENCE.finditer(text):
        out.append(_TARGET.sub(fix, text[last : code.start()]))
        out.append(code.group(0))
        last = code.end()
    out.append(_TARGET.sub(fix, text[last:]))
    return "".join(out)


def stamp(name: str, md: MarkdownIt | None = None) -> Translation:
    """Records that docs/fr/<name>.md now follows its English page: its links rewritten for
    docs/fr/ and the English text's hash in its front matter."""
    english = doc_sources()[name]
    source = f"docs/fr/{name}.md"
    path = ROOT / source
    if not path.is_file():
        raise DocsError(f"{source}: no such translation")
    links = site_links("https://example.invalid", "fr", md)
    body = localize_links(read_page(source), name, links)
    current = source_hash(english, (ROOT / english).read_text())
    path.write_text(f"---\nsource: {english}\nsource-sha256: {current}\n---\n\n{body}")
    return Translation(name, source, english, current, current)


# --- Pages --------------------------------------------------------------------------------


def load_docs(repo_url: str, lang: str = "en") -> list[Doc]:
    """The pages of the docs in one language, in the sidebar's order. In French, the pages
    with no twin come last under their own heading, as the English pages they are."""
    sources = doc_sources()
    md = markdown()
    links = site_links(repo_url, lang, md)
    translated = translation_sources()
    placed: list[tuple[str, str, str]] = []
    for topic in nav_topics():
        title = topic["title"] if lang == "en" else topic[f"title_{lang}"]
        for name, label, *other in topic["pages"]:
            if name in sources:
                placed.append((name, label if lang == "en" else other[0], title))
    named = {name for name, _, _ in placed}
    more = doc_words(lang)["more"]
    for name in sources:
        if name not in named:
            placed.append((name, name.replace("-", " ").capitalize(), more))
    if lang != "en":
        english_only = nav()["english_only"][lang]
        placed = [p for p in placed if p[0] in translated] + [
            (name, label, english_only) for name, label, _ in placed if name not in translated
        ]
    docs = []
    for name, label, topic in placed:
        if lang == "en" or name not in translated:
            source, url, page_lang = sources[name], doc_url(name), "en"
            twin = doc_url(name, "fr") if lang == "en" and name in translated else ""
        else:
            source, url, page_lang, twin = (
                translated[name],
                doc_url(name, lang),
                lang,
                doc_url(name),
            )
        rendered = render_markdown(md, read_page(source), source, links)
        docs.append(Doc(name, source, url, label, topic, rendered, page_lang, twin))
    return docs


def description(doc: Doc) -> str:
    """The page's opening words, its "What it does" row on most pages."""
    words = re.sub(r"\s+", " ", " ".join(doc.rendered.sections[0].text)).strip()
    for label in ("What it does ", "Ce que ça fait "):
        words = words.removeprefix(label).strip()
    if len(words) > 160:
        words = words[:157].rsplit(" ", 1)[0] + "…"
    return words or doc.label


def search_index(docs: list[Doc]) -> list[dict[str, str]]:
    entries = []
    for doc in docs:
        title = doc.title
        for section in doc.rendered.sections:
            words = re.sub(r"\s+", " ", " ".join(section.text)).strip()
            if not words and not section.heading:
                continue
            anchor = f"#{section.anchor}" if section.anchor else ""
            entries.append({"p": title, "h": section.heading, "u": doc.url + anchor, "t": words})
    return entries


def nav_html(docs: list[Doc], current: Doc | None, lang: str = "en") -> str:
    words = doc_words(lang)
    out: list[str] = [
        f'<p class="docs-all"><a href="/{lang}/features/">{html.escape(words["all_features"])}'
        "</a></p>"
    ]
    topic = None
    for doc in docs:
        if doc.topic != topic:
            if topic is not None:
                out.append("</ul>")
            topic = doc.topic
            out.append(f"<h2>{html.escape(topic)}</h2><ul>")
        mark = ' aria-current="page"' if doc is current else ""
        if doc.lang != lang:
            mark += f' hreflang="{doc.lang}" lang="{doc.lang}"'
        url = html.escape(doc.url, quote=True)
        out.append(f'<li><a href="{url}"{mark}>{html.escape(doc.label)}</a></li>')
    out.append("</ul>")
    return "\n".join(out)


def lang_switch(doc: Doc) -> str:
    """English and Français, each leading to the page in that language: the twin, or the
    French docs' first page for an English page that has none."""
    names = {lang: doc_words(lang)["lang_name"] for lang in LANGS}
    urls = {doc.lang: doc.url}
    other = next(lang for lang in LANGS if lang != doc.lang)
    urls[other] = doc.twin or doc_url("README", other)
    links = []
    for lang in LANGS:
        mark = ' aria-current="page"' if lang == doc.lang else ""
        href = html.escape(urls[lang], quote=True)
        links.append(
            f'<a href="{href}" hreflang="{lang}" lang="{lang}"{mark}>{html.escape(names[lang])}</a>'
        )
    return f'<span class="langs">{" ".join(links)}</span>'


def alternates(doc: Doc, base_url: str) -> str:
    """hreflang links, only between a page and its twin."""
    if not doc.twin:
        return ""
    by_lang = {doc.lang: doc.url, next(lang for lang in LANGS if lang != doc.lang): doc.twin}
    base = html.escape(base_url, quote=True)
    lines = [
        f'<link rel="alternate" hreflang="{lang}" href="{base}{html.escape(by_lang[lang])}">'
        for lang in LANGS
    ]
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{base}{by_lang["en"]}">')
    return "\n".join(lines)


def toc_html(doc: Doc, lang: str = "en") -> str:
    if len(doc.rendered.toc) < 2:
        return ""
    items = []
    for section in doc.rendered.toc:
        css = ' class="sub"' if section.level == 3 else ""
        items.append(
            f'<li{css}><a href="#{html.escape(section.anchor)}">'
            f"{html.escape(section.heading)}</a></li>"
        )
    title = html.escape(doc_words(lang)["on_this_page"])
    return (
        f'<nav class="toc" aria-labelledby="toc-title"><h2 id="toc-title">{title}</h2>'
        f"<ul>{''.join(items)}</ul></nav>"
    )


def pager_html(docs: list[Doc], index: int, lang: str = "en") -> str:
    words = {key: html.escape(value) for key, value in doc_words(lang).items()}
    parts = []
    if index > 0:
        prev = docs[index - 1]
        parts.append(
            f'<a class="prev" href="{html.escape(prev.url, quote=True)}">'
            f"<span>{words['previous']}</span>{html.escape(prev.label)}</a>"
        )
    if index + 1 < len(docs):
        nxt = docs[index + 1]
        parts.append(
            f'<a class="next" href="{html.escape(nxt.url, quote=True)}">'
            f"<span>{words['next']}</span>{html.escape(nxt.label)}</a>"
        )
    return f'<nav class="pager" aria-label="{words["pages"]}">{"".join(parts)}</nav>'


def copy_assets(out: Path) -> list[str]:
    copied = []
    for path in sorted(DOCS.rglob("*")):
        if path.is_file() and path.suffix.lower() in ASSET_SUFFIXES and not path.is_symlink():
            target = out / "docs" / path.relative_to(DOCS)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
            copied.append(str(path.relative_to(ROOT)))
    return copied


def readme_command(check: bool) -> int:
    behind = 0
    for lang in LANGS:
        page = load_features(lang)
        path = ROOT / OVERVIEW[lang]["readme"]
        if not path.is_file():
            continue
        current = path.read_text()
        overview = readme_overview(page, "https://lineup-agent.tech")
        wanted = readme_with_overview(current, overview)
        if check:
            if wanted != current:
                print(
                    f"{OVERVIEW[lang]['readme']} is behind {FEATURE_SOURCES[lang]}: "
                    "run python3 site/docsite.py readme"
                )
                behind = 1
            continue
        path.write_text(wanted)
        print(
            f"{OVERVIEW[lang]['readme']}: {len(page.categories)} categories, "
            f"{len(page.features)} features"
        )
    return behind


def translations_command(names: list[str]) -> int:
    if names:
        for name in names:
            stamped = stamp(name)
            print(f"{stamped.source}: follows {stamped.english}")
        return 0
    behind = [t for t in translations() if t.behind]
    for translation in translations():
        print(f"{translation.source}: {'BEHIND' if translation.behind else 'up to date'}")
    for translation in behind:
        print(translation.advice, file=sys.stderr)
    return 1 if behind else 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "readme":
        return readme_command("--check" in args)
    if args and args[0] == "translations":
        if args[1:] and args[1] != "--stamp":
            print("usage: translations [--stamp <page>...]", file=sys.stderr)
            return 2
        return translations_command(args[2:])
    print("\n".join(__doc__.strip().splitlines()[-2:]), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
