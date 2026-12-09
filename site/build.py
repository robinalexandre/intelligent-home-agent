"""Builds lineup-agent.tech: the landing page in English, French, Spanish and Simplified
Chinese, the features page in English and French, the docs (/docs/, site/docsite.py), the
page of a shared link (/h/…), a 404, and the apple-app-site-association that hands /h/
links to the published app. The sponsors come from site/src/sponsors.json. Needs
site/requirements.txt for the docs' Markdown.

    python3 site/build.py --out site/public [--env site/site.env]

Settings come from the environment (an --env file fills what the environment leaves unset);
site/site.env.example lists them. The Dockerfile next to this file runs it at build time.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import os
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
LINK_HOST_MODULE = HERE.parent / "src" / "lineup_agent" / "link_host.py"
DOCSITE_MODULE = HERE / "docsite.py"
# The landing pages speak every language; the features page and the docs, English and French.
LANGUAGES = ("en", "fr", "es", "zh")
DOC_LANGUAGES = ("en", "fr")
PAGES = ("index.html", "h.html", "404.html")
SPONSORS = SRC / "sponsors.json"
SPONSOR_LOGOS = SRC / "sponsors"
# The GitHub Sponsors tiers, highest first: what a sponsor of each gets on the page.
TIERS = ("featured", "logo", "name")
_LOGO_FILE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}\.(svg|png|webp)$")

DEFAULTS = {
    "LINEUP_SITE_URL": "https://lineup-agent.tech",
    "LINEUP_SITE_APP_IDS": "",
    "LINEUP_SITE_APP_STORE_ID": "",
    "LINEUP_SITE_REPO_URL": "https://github.com/robinalexandre/lineup",
    "LINEUP_SITE_GITHUB_SPONSORS": "robinalexandre",
    "LINEUP_SITE_BUY_ME_A_COFFEE": "robinalexandre",
    # Hostinger's "Deploy on Hostinger" link (hostinger.com/support/deploy-on-hostinger-button):
    # shown only with the project's referral code, and said to be an affiliate link where it
    # shows. No code: no button. It deploys deploy/hostinger.yml.
    "LINEUP_SITE_HOSTINGER_REFERRAL": "",
    "LINEUP_SITE_HOSTINGER_COMPOSE_URL": (
        "https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/hostinger.yml"
    ),
}
HOSTINGER = "https://www.hostinger.com/docker-hosting"
CLOUD_INIT = HERE.parent / "deploy" / "cloud-init.yaml"
INSTALL_COMMAND = (
    "curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh"
    " | sudo sh"
)
# A donation handle set to this shows no button.
OFF = "off"
_HANDLE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}|\[\[(\w+)\]\]")


class SettingError(ValueError):
    pass


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_link_host():
    return load_module("link_host", LINK_HOST_MODULE)


docsite = load_module("docsite", DOCSITE_MODULE)


def read_env_file(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip()] = value.strip().strip("'\"")
    return values


def settings(env: dict[str, str]) -> dict[str, str]:
    values = {name: (env.get(name) or default).strip() for name, default in DEFAULTS.items()}
    referral = values["LINEUP_SITE_HOSTINGER_REFERRAL"]
    if referral and not _HANDLE.match(referral):
        raise SettingError("LINEUP_SITE_HOSTINGER_REFERRAL is a code: letters, digits, - and _")
    for name in ("LINEUP_SITE_URL", "LINEUP_SITE_REPO_URL", "LINEUP_SITE_HOSTINGER_COMPOSE_URL"):
        values[name] = values[name].rstrip("/")
        if values[name] and not re.match(r"^https://[A-Za-z0-9.-]+(/[^\s\"'<>]*)?$", values[name]):
            raise SettingError(f"{name} must be an https:// address")
    if values["LINEUP_SITE_APP_STORE_ID"] and not values["LINEUP_SITE_APP_STORE_ID"].isdigit():
        raise SettingError("LINEUP_SITE_APP_STORE_ID is the app's number, digits only")
    for name in ("LINEUP_SITE_GITHUB_SPONSORS", "LINEUP_SITE_BUY_ME_A_COFFEE"):
        if values[name].lower() == OFF:
            values[name] = ""
        if values[name] and not _HANDLE.match(values[name]):
            raise SettingError(f"{name} is a handle: letters, digits, - and _")
    return values


def load_sponsors(path: Path = SPONSORS, logos: Path = SPONSOR_LOGOS) -> dict:
    """The sponsors file, checked: a tier each, a name, an https link if any, and a logo
    kept next to the file for the logo and featured tiers (the page loads nothing from
    elsewhere)."""
    data = json.loads(path.read_text())
    tiers = data.get("tiers", {})
    if set(tiers) != set(TIERS) or not all(isinstance(v, int) and v > 0 for v in tiers.values()):
        raise SettingError(f"{path.name}: tiers must give a monthly amount for {', '.join(TIERS)}")
    sponsors = []
    for entry in data.get("sponsors", []):
        name = str(entry.get("name", "")).strip()
        tier = entry.get("tier")
        url = str(entry.get("url", "")).strip()
        logo = str(entry.get("logo", "")).strip()
        if not name or len(name) > 80 or tier not in TIERS:
            raise SettingError(f"{path.name}: each sponsor needs a name and a tier ({TIERS})")
        if url and not re.match(r"^https://[A-Za-z0-9.-]+(/[^\s\"'<>]*)?$", url):
            raise SettingError(f"{path.name}: {name}'s url must be an https:// address")
        if tier != "name" and not (_LOGO_FILE.match(logo) and (logos / logo).is_file()):
            raise SettingError(f"{path.name}: {name} needs a logo file in site/src/sponsors/")
        sponsors.append({"name": name, "tier": tier, "url": url, "logo": logo})
    return {"tiers": tiers, "sponsors": sponsors}


def sponsor_block(text: dict[str, str], data: dict) -> str:
    def named(sponsor: dict, inner: str) -> str:
        if not sponsor["url"]:
            return inner
        return f'<a href="{html.escape(sponsor["url"])}" rel="sponsored noopener">{inner}</a>'

    def logo(sponsor: dict) -> str:
        return (
            f'<img src="/sponsors/{sponsor["logo"]}" alt="{html.escape(sponsor["name"])}"'
            ' loading="lazy">'
        )

    def featured(sponsor: dict) -> str:
        return named(sponsor, logo(sponsor) + f"<span>{html.escape(sponsor['name'])}</span>")

    by_tier = {tier: [s for s in data["sponsors"] if s["tier"] == tier] for tier in TIERS}
    tiers_line = html.escape(text["sponsors_tiers"].format(**data["tiers"]))
    parts = [f'<h3 id="sponsors-title">{html.escape(text["sponsors_title"])}</h3>']
    if not data["sponsors"]:
        parts.append(f'<p class="sponsors-empty">{html.escape(text["sponsors_empty"])}</p>')
    if by_tier["featured"]:
        items = "".join(f"<li>{featured(s)}</li>" for s in by_tier["featured"])
        parts.append(f'<ul class="sponsors-featured">{items}</ul>')
    if by_tier["logo"]:
        items = "".join(f"<li>{named(s, logo(s))}</li>" for s in by_tier["logo"])
        parts.append(f'<ul class="sponsors-logos">{items}</ul>')
    if by_tier["name"]:
        items = "".join(f"<li>{named(s, html.escape(s['name']))}</li>" for s in by_tier["name"])
        parts.append(f'<ul class="sponsors-names">{items}</ul>')
    parts.append(f'<p class="sponsors-tiers">{tiers_line}</p>')
    return '<div class="sponsors">' + "\n".join(parts) + "</div>"


def render(template: str, text: dict[str, str], raw: dict[str, str]) -> str:
    def fill(match: re.Match[str]) -> str:
        escaped, fragment = match.groups()
        if escaped is not None:
            if escaped not in text:
                raise KeyError(f"No string {escaped!r}")
            return html.escape(text[escaped])
        if fragment not in raw:
            raise KeyError(f"No fragment {fragment!r}")
        return raw[fragment]

    return _PLACEHOLDER.sub(fill, template)


# The server's size by what the user wants (docs/install.md, "How big a server"), with the
# Hostinger plan of the same size; the second is the one recommended.
SIZES = (("size1", "KVM 1"), ("size2", "KVM 2"), ("size3", "KVM 4"))
RECOMMENDED_SIZE = "size2"


def sizing_block(text: dict[str, str], *, plans: bool, heading: str) -> str:
    items = []
    for key, plan in SIZES:
        name = html.escape(text[f"{key}_name"])
        if key == RECOMMENDED_SIZE:
            name += f' <span class="badge">{html.escape(text["size_recommended"])}</span>'
        plan_line = (
            f'<p class="size-plan">{html.escape(text["size_plan"].format(plan=plan))}</p>'
            if plans
            else ""
        )
        css = "size recommended" if key == RECOMMENDED_SIZE else "size"
        items.append(
            f'<li class="{css}"><p class="size-name">{name}</p>'
            f'<p class="size-what">{html.escape(text[f"{key}_what"])}</p>'
            f'<p class="size-specs">{html.escape(text[f"{key}_specs"])}</p>{plan_line}</li>'
        )
    return (
        '<div class="sizes">'
        f"<{heading}>{html.escape(text['size_title'])}</{heading}>"
        f'<p class="sizes-lead">{html.escape(text["size_lead"])}</p>'
        f'<ul class="size-list">{"".join(items)}</ul>'
        f'<p class="note">{html.escape(text["size_local"])}</p>'
        "</div>"
    )


def hostinger_block(text: dict[str, str], values: dict[str, str]) -> str:
    """Hostinger's one-click link, with the project's referral code and said to be an
    affiliate link right under it; nothing without a code."""
    code = values["LINEUP_SITE_HOSTINGER_REFERRAL"]
    if not code or not values["LINEUP_SITE_HOSTINGER_COMPOSE_URL"]:
        return ""
    query = urllib.parse.urlencode(
        {"compose_url": values["LINEUP_SITE_HOSTINGER_COMPOSE_URL"], "REFERRALCODE": code}
    )
    href = html.escape(f"{HOSTINGER}?{query}")
    return (
        '<div class="hostinger">'
        f"<h3>{html.escape(text['hostinger_title'])}</h3>"
        f"<p>{html.escape(text['hostinger_text'])}</p>"
        + sizing_block(text, plans=True, heading="h4")
        + f'<p><a class="button" href="{href}" rel="sponsored noopener">'
        f"{html.escape(text['hostinger_button'])}</a></p>"
        f'<p class="affiliate">{html.escape(text["hostinger_affiliate"])}</p>'
        "</div>"
    )


def link(href: str, label: str, css: str = "button") -> str:
    return f'<a class="{css}" href="{html.escape(href)}">{html.escape(label)}</a>'


def fragments(
    lang: str, words: dict[str, dict[str, str]], values: dict[str, str], sponsor_data: dict
) -> dict:
    text = words[lang]
    base = values["LINEUP_SITE_URL"]
    store_id = values["LINEUP_SITE_APP_STORE_ID"]
    if store_id:
        app_store = link(f"https://apps.apple.com/app/id{store_id}", text["cta_app"])
        banner = f'<meta name="apple-itunes-app" content="app-id={store_id}">'
    else:
        app_store = f'<span class="button soon">{html.escape(text["cta_app_soon"])}</span>'
        banner = ""
    donate = []
    if values["LINEUP_SITE_GITHUB_SPONSORS"]:
        sponsors = f"https://github.com/sponsors/{values['LINEUP_SITE_GITHUB_SPONSORS']}"
        donate.append(link(sponsors, text["support_sponsors"]))
    if values["LINEUP_SITE_BUY_ME_A_COFFEE"]:
        coffee = f"https://buymeacoffee.com/{values['LINEUP_SITE_BUY_ME_A_COFFEE']}"
        donate.append(link(coffee, text["support_coffee"], "button secondary"))
    switch = " ".join(
        f'<a href="/{other}/" hreflang="{other}" lang="{other}"'
        + (' aria-current="page"' if other == lang else "")
        + f">{html.escape(words[other]['lang_name'])}</a>"
        for other in LANGUAGES
    )
    alternates = "\n".join(
        f'<link rel="alternate" hreflang="{other}" href="{html.escape(base)}/{other}/">'
        for other in LANGUAGES
    )
    alternates += f'\n<link rel="alternate" hreflang="x-default" href="{html.escape(base)}/">'
    hostinger = hostinger_block(text, values)
    # With Hostinger first, the sizes are in its block; without it, before the three steps.
    generic = text["get_generic"] if hostinger else text["get_generic_alone"]
    return {
        "mark": (SRC / "mark.svg").read_text().strip(),
        "cloud_config": html.escape(CLOUD_INIT.read_text()),
        "install_command": html.escape(INSTALL_COMMAND),
        "hostinger": hostinger,
        "sizing": "" if hostinger else sizing_block(text, plans=False, heading="h3"),
        "get_generic": f'<h3 class="get-generic">{html.escape(generic)}</h3>',
        "app_store": app_store,
        "app_banner": banner,
        "donate": "\n".join(donate),
        "sponsors": (
            sponsor_block(text, sponsor_data) if values["LINEUP_SITE_GITHUB_SPONSORS"] else ""
        ),
        "lang_switch": f'<span class="langs">{switch}</span>',
        "alternates": alternates,
    }


def feature_fragments(lang: str, words: dict, values: dict[str, str], page, md, links) -> dict:
    base = html.escape(values["LINEUP_SITE_URL"])
    switch = " ".join(
        f'<a href="/{other}/features/" hreflang="{other}" lang="{other}"'
        + (' aria-current="page"' if other == lang else "")
        + f">{html.escape(words[other]['lang_name'])}</a>"
        for other in DOC_LANGUAGES
    )
    alternates = "\n".join(
        f'<link rel="alternate" hreflang="{other}" href="{base}/{other}/features/">'
        for other in DOC_LANGUAGES
    )
    return {
        "feature_categories": docsite.categories_html(page),
        "feature_lang_switch": f'<span class="langs">{switch}</span>',
        "feature_alternates": alternates,
        "features": docsite.features_html(md, page, links, words[lang]),
    }


def build_docs(out: Path, values: dict[str, str], mark: str) -> int:
    """/docs/ and /fr/docs/: every page of docsite.load_docs in each language, a search
    index per language (the French one also finds the pages only in English, as its
    sidebar lists them) and the docs' images."""
    template = (SRC / "doc.html").read_text()
    built = 0
    for lang in DOC_LANGUAGES:
        docs = docsite.load_docs(values["LINEUP_SITE_REPO_URL"], lang)
        body = json.dumps(docsite.search_index(docs), ensure_ascii=True, separators=(",", ":"))
        index = f"docs-index.{lang}.{hashlib.sha256(body.encode()).hexdigest()[:12]}.js"
        (out / "assets" / index).write_text(f"export default {body};\n")
        words = docsite.doc_words(lang)
        pages = [doc for doc in docs if doc.lang == lang]
        for number, doc in enumerate(pages):
            text = {
                **words,
                "lang": lang,
                "page_title": doc.title,
                "page_description": docsite.description(doc),
                "page_url": doc.url,
                "page_topic": doc.topic,
                "docs_url": docsite.doc_url("README", lang),
                "privacy_url": docsite.doc_url("privacy", lang),
                "terms_url": docsite.doc_url("terms", lang),
                "base_url": values["LINEUP_SITE_URL"],
                "repo_url": values["LINEUP_SITE_REPO_URL"],
                "edit_url": f"{values['LINEUP_SITE_REPO_URL']}/edit/main/{doc.source}",
                "search_index": f"/assets/{index}",
            }
            raw = {
                "mark": mark,
                "alternates": docsite.alternates(doc, values["LINEUP_SITE_URL"]),
                "lang_switch": docsite.lang_switch(doc),
                "docs_nav": docsite.nav_html(docs, doc, lang),
                "article": doc.rendered.html,
                "toc": docsite.toc_html(doc, lang),
                "pager": docsite.pager_html(pages, number, lang),
            }
            target = out / doc.url.strip("/") / "index.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render(template, text, raw))
        built += len(pages)
    docsite.copy_assets(out)
    return built


def build(
    out: Path,
    env: dict[str, str],
    sponsors_file: Path = SPONSORS,
    logos: Path = SPONSOR_LOGOS,
) -> dict[str, str]:
    values = settings(env)
    link_host = load_link_host()
    words = json.loads((SRC / "strings.json").read_text())
    sponsors = load_sponsors(sponsors_file, logos)
    shared_host = link_host.hostname(values["LINEUP_SITE_URL"].removeprefix("https://"))
    if shared_host is None:
        raise SettingError("LINEUP_SITE_URL must be https://<a DNS name>, with no path")
    try:
        feature_pages = {lang: docsite.load_features(lang) for lang in DOC_LANGUAGES}
    except docsite.DocsError as error:
        raise SettingError(f"docs/features: {error}") from error
    md = docsite.markdown()
    links = {
        lang: docsite.site_links(values["LINEUP_SITE_REPO_URL"], lang, md) for lang in DOC_LANGUAGES
    }
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    for lang in LANGUAGES:
        # A language without docs of its own links to the English features page and docs.
        content = lang if lang in DOC_LANGUAGES else "en"
        page = feature_pages[content]
        text = {
            **words[lang],
            "lang": lang,
            "features_lang": content,
            "base_url": values["LINEUP_SITE_URL"],
            "repo_url": values["LINEUP_SITE_REPO_URL"],
            # The docs in the page's language: a link to a page leads to its twin when it
            # has one, at the same heading.
            "docs_url": links[content].resolve("README.md", "README.md"),
            "setup_url": links[content].resolve("docs/setup.md", "README.md"),
            "install_url": links[content].resolve("docs/install.md", "README.md"),
            "security_url": links[content].resolve("README.md#security-model", "README.md"),
            "leaves_url": links[content].resolve("docs/faq.md#what-leaves-my-server", "README.md"),
            "privacy_url": links[content].resolve("docs/privacy.md", "README.md"),
            "terms_url": links[content].resolve("docs/terms.md", "README.md"),
            "shared_host": shared_host,
            "features_all": words[lang]["features_all"].format(count=len(page.features)),
        }
        note = words[lang]["docs_language_note"]
        raw = {
            **fragments(lang, words, values, sponsors),
            **feature_fragments(content, words, values, page, md, links[content]),
            "docs_language_note": f'<p class="note">{html.escape(note)}</p>' if note else "",
        }
        (out / lang).mkdir(parents=True)
        for name in PAGES:
            (out / lang / name).write_text(render((SRC / name).read_text(), text, raw))
        if lang in DOC_LANGUAGES:
            (out / lang / "features").mkdir()
            features = render((SRC / "features.html").read_text(), text, raw)
            (out / lang / "features" / "index.html").write_text(features)
    build_docs(out, values, (SRC / "mark.svg").read_text().strip())
    for asset in ("site.css", "docs.css", "h.js", "docs.js", "features.js", "get.js", "copy.js"):
        shutil.copyfile(SRC / "assets" / asset, out / "assets" / asset)
    shutil.copyfile(SRC / "mark.svg", out / "favicon.svg")
    used = sorted({s["logo"] for s in sponsors["sponsors"] if s["logo"]})
    if used:
        (out / "sponsors").mkdir()
        for name in used:
            shutil.copyfile(logos / name, out / "sponsors" / name)
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /h/\n")
    app_ids = link_host.app_id_list(values["LINEUP_SITE_APP_IDS"])
    if app_ids:
        association = link_host.shared_site_association(app_ids)
        (out / ".well-known").mkdir()
        body = json.dumps(association, separators=(",", ":"))
        (out / ".well-known" / "apple-app-site-association").write_text(body)
    elif values["LINEUP_SITE_APP_IDS"]:
        raise SettingError("LINEUP_SITE_APP_IDS holds no <team id>.<bundle id>")
    return values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=HERE / "public")
    parser.add_argument("--env", type=Path, help="a file of NAME=value lines")
    args = parser.parse_args(argv)
    env = dict(os.environ)
    if args.env:
        env = {**read_env_file(args.env), **{k: v for k, v in env.items() if v}}
    try:
        values = build(args.out, env)
    except SettingError as error:
        print(f"site/build.py: {error}", file=sys.stderr)
        return 2
    association = args.out / ".well-known" / "apple-app-site-association"
    print(f"Built {values['LINEUP_SITE_URL']} into {args.out}")
    print("apple-app-site-association: " + ("yes" if association.exists() else "none (no app id)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
