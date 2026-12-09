"""lineup-agent.tech (site/): the pages build in both languages, load nothing from elsewhere,
the association file hands /h/ links to the app, the shared link's page never moves on by
itself, and the container and its Traefik labels are locked down."""

import html
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
TEAM_APP = "ABCDE12345.com.example.lineup"


def _load_build():
    spec = importlib.util.spec_from_file_location("site_build", SITE / "build.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["site_build"] = module
    spec.loader.exec_module(module)
    return module


build = _load_build()


def built(tmp_path: Path, **env: str) -> Path:
    out = tmp_path / "public"
    build.build(out, env)
    return out


def test_every_language_and_every_page_are_built(tmp_path):
    out = built(tmp_path)
    for lang in ("en", "fr", "es", "zh"):
        for page in ("index.html", "h.html", "404.html"):
            text = (out / lang / page).read_text()
            assert f'<html lang="{lang}">' in text
            assert "{{" not in text and "[[" not in text
    assert (out / "assets" / "site.css").is_file()
    assert (out / "assets" / "h.js").is_file()
    assert (out / "favicon.svg").is_file()
    assert "Disallow: /h/" in (out / "robots.txt").read_text()
    assert "It asks before it acts." in (out / "en" / "index.html").read_text()
    assert "Il demande avant d&#x27;agir." in (out / "fr" / "index.html").read_text()


def test_spanish_and_chinese_lead_to_the_english_features_and_docs(tmp_path):
    out = built(tmp_path)
    words = json.loads((SITE / "src" / "strings.json").read_text())
    for lang in ("es", "zh"):
        page = (out / lang / "index.html").read_text()
        assert 'href="/en/features/"' in page and f'href="/{lang}/features/"' not in page
        assert html.escape(words[lang]["docs_language_note"]) in page
        assert not (out / lang / "features").exists()
        assert f'hreflang="{lang}"' in (out / "en" / "index.html").read_text()
    assert words["fr"]["docs_language_note"] == "" and words["en"]["docs_language_note"] == ""
    conf = (SITE / "nginx.conf").read_text()
    assert '"~*^\\s*es" es;' in conf and '"~*^\\s*zh" zh;' in conf
    assert "try_files /$features_lang/features/index.html" in conf


def test_the_strings_of_every_language_have_the_same_keys():
    words = json.loads((SITE / "src" / "strings.json").read_text())
    assert list(words) == ["en", "fr", "es", "zh"]
    for lang in ("fr", "es", "zh"):
        assert set(words[lang]) == set(words["en"]), lang


def test_nothing_is_loaded_from_elsewhere_and_nothing_runs_inline(tmp_path):
    out = built(tmp_path, LINEUP_SITE_BUY_ME_A_COFFEE="someone")
    for page in out.rglob("*.html"):
        text = page.read_text()
        for tag, attribute in (("script", "src"), ("link", "href"), ("img", "src")):
            for match in re.finditer(rf"<{tag}\b[^>]*>", text):
                element = match.group(0)
                if tag == "link" and 'rel="alternate"' in element or 'rel="canonical"' in element:
                    continue
                value = re.search(rf'{attribute}="([^"]*)"', element)
                assert value is None or value.group(1).startswith("/"), f"{page}: {element}"
        assert not re.search(r"<script\b(?![^>]*\bsrc=)", text), page
        assert "<style" not in text and " style=" not in text, page
        assert not re.search(r"\son[a-z]+=", text), page
        assert "http-equiv" not in text, page


def test_the_association_hands_every_h_link_but_pairing_to_the_app(tmp_path):
    out = built(tmp_path, LINEUP_SITE_APP_IDS=f"{TEAM_APP}, nonsense")
    association = json.loads((out / ".well-known" / "apple-app-site-association").read_text())
    (details,) = association["applinks"]["details"]
    assert details["appIDs"] == [TEAM_APP]
    components = details["components"]
    assert [c["/"] for c in components] == ["/h/*/pair", "/h/*/pair/*", "/h/*"]
    assert [bool(c.get("exclude")) for c in components] == [True, True, False]
    # The connectors' sign-in callback (ASWebAuthenticationSession's https callback).
    assert association["webcredentials"] == {"apps": [TEAM_APP]}
    assert set(association) == {"applinks", "webcredentials"}


def test_no_app_id_no_association_and_a_bad_one_stops_the_build(tmp_path):
    assert not (built(tmp_path).joinpath(".well-known")).exists()
    with pytest.raises(build.SettingError):
        built(tmp_path, LINEUP_SITE_APP_IDS="not-an-app-id")


def test_the_app_store_and_donation_buttons_follow_the_settings(tmp_path):
    page = (built(tmp_path) / "en" / "index.html").read_text()
    assert "App Store: coming soon" in page and "apps.apple.com" not in page
    assert 'href="https://github.com/sponsors/robinalexandre"' in page
    assert 'href="https://buymeacoffee.com/robinalexandre"' in page
    page = (
        built(tmp_path, LINEUP_SITE_BUY_ME_A_COFFEE="off", LINEUP_SITE_GITHUB_SPONSORS="OFF")
        / "en"
        / "index.html"
    ).read_text()
    assert "buymeacoffee.com" not in page and "github.com/sponsors" not in page
    page = (
        built(tmp_path, LINEUP_SITE_APP_STORE_ID="1234567890", LINEUP_SITE_BUY_ME_A_COFFEE="jo")
        / "en"
        / "index.html"
    ).read_text()
    assert 'href="https://apps.apple.com/app/id1234567890"' in page
    assert 'content="app-id=1234567890"' in page
    assert 'href="https://buymeacoffee.com/jo"' in page


HOSTINGER_COMPOSE = "https://raw.githubusercontent.com/example/lineup/main/deploy/hostinger.yml"


def test_get_it_shows_the_generic_path_and_no_hostinger_without_its_settings(tmp_path):
    out = built(tmp_path)
    assert (out / "assets" / "get.js").is_file()
    for lang in ("en", "fr"):
        page = (out / lang / "index.html").read_text()
        assert 'id="get-it"' in page and 'id="cloud-config"' in page
        assert "#cloud-config" in page and "# LINEUP_SETUP_HASH=" in page
        assert "deploy/install.sh | sudo sh" in page
        assert "hostinger.com" not in page and "REFERRALCODE" not in page
    # A Compose file but no referral code: nothing either.
    page = built(tmp_path, LINEUP_SITE_HOSTINGER_COMPOSE_URL=HOSTINGER_COMPOSE) / "en"
    assert "hostinger.com" not in (page / "index.html").read_text()
    # The code alone deploys the project's own file.
    page = (
        built(tmp_path, LINEUP_SITE_HOSTINGER_REFERRAL="JO123") / "en" / "index.html"
    ).read_text()
    assert "robinalexandre%2Flineup%2Fmain%2Fdeploy%2Fhostinger.yml" in page


def test_the_hostinger_button_carries_the_code_and_says_it_is_an_affiliate_link(tmp_path):
    out = built(
        tmp_path,
        LINEUP_SITE_HOSTINGER_REFERRAL="JO123",
        LINEUP_SITE_HOSTINGER_COMPOSE_URL=HOSTINGER_COMPOSE,
    )
    words = json.loads((SITE / "src" / "strings.json").read_text())
    for lang in ("en", "fr"):
        page = (out / lang / "index.html").read_text()
        href = re.search(r'<a class="button" href="(https://www\.hostinger\.com/[^"]+)"', page)
        assert href is not None
        url = href.group(1).replace("&amp;", "&")
        assert url.startswith("https://www.hostinger.com/docker-hosting?compose_url=")
        assert "REFERRALCODE=JO123" in url and "example%2Flineup" in url
        assert 'rel="sponsored noopener"' in page
        notice = words[lang]["hostinger_affiliate"]
        assert notice.split(":")[0] in page.replace("&#x27;", "'")
    with pytest.raises(build.SettingError):
        built(tmp_path, LINEUP_SITE_HOSTINGER_REFERRAL="x&y=1")


def test_the_get_it_page_makes_secrets_from_the_setup_pages_alphabet():
    script = (SITE / "src" / "assets" / "get.js").read_text()
    web = (SITE.parent / "scripts" / "setup_web.py").read_text()
    js = re.search(r"export const ALPHABET = '([^']+)'", script).group(1)
    py = re.search(r'^ALPHABET = "([^"]+)"', web, flags=re.M).group(1)
    assert js == py


def _sponsors(tmp_path: Path, sponsors: list[dict], logos: tuple[str, ...] = ()) -> tuple:
    folder = tmp_path / "logos"
    folder.mkdir(exist_ok=True)
    for name in logos:
        (folder / name).write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    data = tmp_path / "sponsors.json"
    tiers = {"name": 10, "logo": 25, "featured": 100}
    data.write_text(json.dumps({"tiers": tiers, "sponsors": sponsors}))
    return data, folder


def test_no_sponsor_yet_invites_the_first_with_the_published_tiers(tmp_path):
    out = built(tmp_path)
    page = (out / "en" / "index.html").read_text()
    assert "No sponsors yet: become the first." in page
    assert "from $10 a month your name" in page and "from $25 your logo" in page
    assert "from $100 a featured place" in page
    assert "dès 10 $ par mois" in (out / "fr" / "index.html").read_text()
    assert not (out / "sponsors").exists()
    page = (built(tmp_path, LINEUP_SITE_GITHUB_SPONSORS="off") / "en" / "index.html").read_text()
    assert "sponsors-title" not in page


def test_each_sponsor_shows_as_its_tier_gives(tmp_path):
    data, logos = _sponsors(
        tmp_path,
        [
            {"name": "Acme", "tier": "featured", "url": "https://acme.example", "logo": "acme.svg"},
            {"name": "Jo's shop", "tier": "logo", "logo": "jo.svg"},
            {"name": "Sam <b>", "tier": "name", "url": "https://sam.example/"},
        ],
        logos=("acme.svg", "jo.svg", "unused.svg"),
    )
    out = tmp_path / "public"
    build.build(out, {}, data, logos)
    page = (out / "en" / "index.html").read_text()
    assert "No sponsors yet" not in page
    featured = re.search(r'<ul class="sponsors-featured">(.*?)</ul>', page).group(1)
    assert 'href="https://acme.example" rel="sponsored noopener"' in featured
    assert '<img src="/sponsors/acme.svg" alt="Acme"' in featured
    assert "<span>Acme</span>" in featured
    logos_shown = re.search(r'<ul class="sponsors-logos">(.*?)</ul>', page).group(1)
    assert 'alt="Jo&#x27;s shop"' in logos_shown
    names = re.search(r'<ul class="sponsors-names">(.*?)</ul>', page).group(1)
    assert "Sam &lt;b&gt;" in names and "<b>" not in names
    assert sorted(p.name for p in (out / "sponsors").iterdir()) == ["acme.svg", "jo.svg"]


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "Acme", "tier": "gold"},
        {"name": "", "tier": "name"},
        {"name": "Acme", "tier": "name", "url": "http://acme.example"},
        {"name": "Acme", "tier": "name", "url": "javascript:alert(1)"},
        {"name": "Acme", "tier": "logo"},
        {"name": "Acme", "tier": "logo", "logo": "missing.svg"},
        {"name": "Acme", "tier": "featured", "logo": "../acme.svg"},
        {"name": "Acme", "tier": "logo", "logo": "acme.html"},
    ],
)
def test_a_sponsor_that_could_load_or_lead_anywhere_else_stops_the_build(tmp_path, entry):
    data, logos = _sponsors(tmp_path, [entry], logos=("acme.svg",))
    with pytest.raises(build.SettingError):
        build.build(tmp_path / "public", {}, data, logos)


def test_the_readme_lists_the_same_sponsors_and_tiers_as_the_site():
    data = build.load_sponsors()
    readme = (ROOT / "README.md").read_text()
    section = readme.split("\n## Sponsors\n", 1)[1].split("\n## ", 1)[0]
    tiers = data["tiers"]
    for tier, words in (("name", "your name"), ("logo", "your logo"), ("featured", "featured")):
        assert re.search(rf"\${tiers[tier]}\b[^\n]*{words}", section), tier
    for sponsor in data["sponsors"]:
        assert sponsor["name"] in section, sponsor["name"]
    if not data["sponsors"]:
        assert "first sponsor" in section
    assert "https://github.com/sponsors/robinalexandre" in section
    assert "https://buymeacoffee.com/robinalexandre" in section


@pytest.mark.parametrize(
    "env",
    [
        {"LINEUP_SITE_URL": "http://lineup-agent.tech"},
        {"LINEUP_SITE_URL": "https://lineup-agent.tech/sub"},
        {"LINEUP_SITE_REPO_URL": "javascript:alert(1)"},
        {"LINEUP_SITE_APP_STORE_ID": "id123"},
        {"LINEUP_SITE_BUY_ME_A_COFFEE": "a/b"},
        {"LINEUP_SITE_GITHUB_SPONSORS": '"><script>'},
    ],
)
def test_a_setting_that_could_lead_anywhere_else_stops_the_build(tmp_path, env):
    with pytest.raises(build.SettingError):
        built(tmp_path, **env)


def test_the_shared_link_page_never_moves_on_by_itself(tmp_path):
    out = built(tmp_path)
    page = (out / "en" / "h.html").read_text()
    assert 'data-shared-host="lineup-agent.tech"' in page
    button = re.search(r'<a id="open"[^>]*>', page).group(0)
    assert "href" not in button and 'rel="noreferrer noopener"' in button
    assert '<meta name="referrer" content="no-referrer">' in page
    script = (out / "assets" / "h.js").read_text()
    assert "location.href =" not in script and "location.assign" not in script
    assert "location.replace" not in script and "window.open" not in script
    assert ".innerHTML" not in script


NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="needs Node.js")
def test_the_page_reads_links_as_the_agent_does():
    result = subprocess.run(
        [NODE, "--test", "tests/h.test.js"], cwd=SITE, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]


@pytest.mark.skipif(NODE is None, reason="needs Node.js")
def test_get_it_makes_the_block_and_copies_it_with_its_hash():
    result = subprocess.run(
        [NODE, "--test", "tests/get.test.js", "tests/copy.test.js"],
        cwd=SITE,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]


def test_every_copy_button_has_its_words_in_both_languages(tmp_path):
    out = built(tmp_path)
    assert (out / "assets" / "copy.js").is_file()
    for lang, copied in (("en", "Copied"), ("fr", "Copié")):
        page = (out / lang / "index.html").read_text()
        assert 'id="copy-block"' in page and 'data-copy="install-command"' in page
        assert f'data-done="{copied}"' in page and 'id="copy-status"' in page
        assert "{{" not in page
    doc = (out / "fr" / "docs" / "install" / "index.html").read_text()
    assert 'id="copy-status"' in doc and 'data-copy="Copier"' in doc


def test_nginx_sends_the_headers_serves_the_association_as_json_and_logs_no_hub():
    conf = (SITE / "nginx.conf").read_text()
    headers = (SITE / "site-headers.conf").read_text()
    csp = re.search(r'Content-Security-Policy "([^"]+)"', headers).group(1)
    assert "default-src 'none'" in csp and "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp and "unsafe" not in csp
    for name in ("Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy"):
        assert name in headers
    association = re.search(
        r"location = /\.well-known/apple-app-site-association \{(.*?)\}", conf, re.S
    ).group(1)
    assert "default_type application/json;" in association and "return" not in association
    shared = re.search(r"location \^~ /h/ \{(.*?)\}", conf, re.S).group(1)
    assert "access_log off;" in shared and "return" not in shared
    blocks = re.findall(r"location [^{]+\{(.*?)\}", conf, re.S)
    for block in blocks:
        if "add_header" in block:
            assert "include /etc/nginx/site-headers.conf;" in block, block
    assert "application/json" not in re.search(r"charset_types ([^;]+);", conf).group(1)


def test_nginx_answers_a_french_address_in_french():
    conf = (SITE / "nginx.conf").read_text()
    errors = re.search(r"map \$request_uri \$error_lang \{(.*?)\}", conf, re.S).group(1)
    assert '"~^/fr/" fr;' in errors and "default $site_lang;" in errors
    not_found = re.search(r"location = /404\.html \{(.*?)\}", conf, re.S).group(1)
    assert "/$error_lang/404.html" in not_found
    slash = re.search(r"location ~ \^/\(\(en\|fr\)/features\|([^ ]+) \{", conf).group(1)
    pattern = "^/((en|fr)/features|" + slash
    for path in ("/fr/docs", "/fr/docs/setup", "/docs", "/docs/setup"):
        assert re.match(pattern, path), path


def test_the_container_is_read_only_unprivileged_and_routed_by_traefik():
    service = yaml.safe_load((SITE / "compose.yml").read_text())["services"]["site"]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in service["security_opt"]
    assert "ports" not in service
    labels = "\n".join(service["labels"])
    assert "Host(`${SITE_DOMAIN:-lineup-agent.tech}`)" in labels
    assert "Host(`www.${SITE_DOMAIN:-lineup-agent.tech}`)" in labels
    assert "certresolver=${TRAEFIK_CERTRESOLVER:-letsencrypt}" in labels
    assert "redirectregex.permanent=true" in labels
    dockerfile = (SITE / "Dockerfile").read_text()
    assert "nginx-unprivileged" in dockerfile
