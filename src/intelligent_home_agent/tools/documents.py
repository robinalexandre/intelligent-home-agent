"""Documents the agent writes itself: a PDF from HTML and CSS, with the kept images it names,
handed to the user and kept in the conversation so another tool can attach it. Also the two
tools that list and open the conversation's files.

Writing a PDF needs the ``documents`` extra (WeasyPrint, which needs Pango on the machine);
without it only the file tools are there. WeasyPrint lays the HTML out as a browser prints
it, under a house stylesheet (document.css) the document's own CSS overrides. The paper size
and the fonts are settings, so nothing here assumes a country: the letter's layout and its
date format are the model's, told the language and the country in the tool's description.

fill_pdf (pdf_forms.py) still writes with fpdf2, from the font files found here.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from functools import cache
from html import escape
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote

from intelligent_home_agent.conversations import Attachment
from intelligent_home_agent.i18n import strings
from intelligent_home_agent.tools.base import Tool, ToolContext, ToolError

if TYPE_CHECKING:
    from fpdf import FPDF

log = logging.getLogger(__name__)

MAX_HTML_CHARS = 60_000
MAX_PAGES = 60
# The Creator of every PDF render_pdf writes, so a receipt can't be one of them.
WRITTEN_HERE = "intelligent-home-agent"
IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
MAX_IMAGES = 40
# Relative addresses in the HTML resolve under this one, which only names kept images; the
# fonts of PDF_FONT_DIR are served under the other. The renderer never reaches the network
# or any other file of the server.
KEPT = "https://kept.invalid/"
FONTS = "https://fonts.invalid/"
STYLE = Path(__file__).with_name("document.css")
# DejaVu covers Latin with accents, Greek, Cyrillic, currency signs and most symbols; the
# Docker image installs it (fonts-dejavu-core). PDF_FONT_DIR names another folder.
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
FONT_SUFFIXES = (".ttf", ".otf")

# Paper sizes in millimetres. "auto" picks Letter where it is the usual paper.
PAPER_SIZES = {"a4": (210.0, 297.0), "letter": (215.9, 279.4)}
PAPER_NAMES = {"a4": "A4", "letter": "US Letter"}
PAPER_CSS = {"a4": "A4", "letter": "letter"}
LETTER_COUNTRIES = frozenset(
    {"us", "usa", "united states", "ca", "canada", "mx", "mexico", "ph", "philippines",
     "co", "colombia", "cl", "chile", "ve", "venezuela", "cr", "costa rica", "gt",
     "guatemala", "pa", "panama", "do", "dominican republic", "pr", "puerto rico"}
)  # fmt: skip


def paper_for(setting: str, country: str | None = None) -> str:
    """ "a4" or "letter": the setting, or with "auto" the country's usual paper."""
    setting = (setting or "auto").strip().casefold()
    if setting in PAPER_SIZES:
        return setting
    return "letter" if (country or "").strip().casefold() in LETTER_COUNTRIES else "a4"


@cache
def can_write_pdfs() -> bool:
    """WeasyPrint is installed and finds Pango (its import fails without it)."""
    if not all(find_spec(module) for module in ("weasyprint", "PIL", "pypdf")):
        return False
    try:
        import weasyprint  # noqa: F401
    except OSError as exc:
        log.warning("create_pdf is off: WeasyPrint can't load Pango (%s)", exc)
        return False
    return True


@dataclass(frozen=True)
class Fonts:
    """The files of one font family; italics fall back to the upright files."""

    family: str
    regular: Path
    bold: Path
    italic: Path
    bold_italic: Path


_DEJAVU = {"regular": "", "bold": "-Bold", "italic": "-Oblique", "bold_italic": "-BoldOblique"}
_USUAL = {
    "regular": "-Regular",
    "bold": "-Bold",
    "italic": "-Italic",
    "bold_italic": "-BoldItalic",
}


def find_fonts(font_dir: Path = FONT_DIR) -> Fonts | None:
    """The fonts of a folder: DejaVu Sans when it is there, else the first family that has
    a Regular and a Bold file (NotoSans-Regular.ttf, NotoSans-Bold.ttf...)."""
    if not font_dir.is_dir():
        return None
    files = {f.name: f for f in sorted(font_dir.iterdir()) if f.suffix.lower() in FONT_SUFFIXES}

    def family(stem: str, marks: dict[str, str]) -> Fonts | None:
        def pick(style: str) -> Path | None:
            names = (f"{stem}{marks[style]}{ext}" for ext in FONT_SUFFIXES)
            return next((files[n] for n in names if n in files), None)

        regular, bold = pick("regular"), pick("bold")
        if regular is None or bold is None:
            return None
        return Fonts(stem, regular, bold, pick("italic") or regular, pick("bold_italic") or bold)

    if (dejavu := family("DejaVuSans", _DEJAVU)) is not None:
        return dejavu
    for name in files:
        stem, dash, style = Path(name).stem.rpartition("-")
        if dash and style == "Regular" and (found := family(stem, _USUAL)) is not None:
            return found
    return None


def add_fonts(pdf: FPDF, font_dir: Path = FONT_DIR) -> str:
    """The font family fpdf writes with: the folder's when it has one, else Helvetica
    (Latin-1 only)."""
    fonts = find_fonts(font_dir)
    if fonts is None:
        return "Helvetica"
    pdf.add_font(fonts.family, "", str(fonts.regular))
    pdf.add_font(fonts.family, "B", str(fonts.bold))
    pdf.add_font(fonts.family, "I", str(fonts.italic))
    pdf.add_font(fonts.family, "BI", str(fonts.bold_italic))
    return fonts.family


def printable(text: str, family: str) -> str:
    if family != "Helvetica":
        return text
    return text.replace("€", "EUR").encode("latin-1", "replace").decode("latin-1")


def written_here(file: Attachment) -> bool:
    """A PDF render_pdf wrote: the agent's own words, never a vendor's invoice or receipt."""
    if file.origin != "agent" or file.mimetype != "application/pdf":
        return False
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        metadata = PdfReader(BytesIO(file.data)).metadata or {}
    except (PyPdfError, ValueError):
        return False
    return metadata.get("/Creator") == WRITTEN_HERE


@dataclass
class Rendered:
    data: bytes
    pages: int
    # What the document asked to load and did not get: an address, a file, a missing image.
    missing: list[str] = field(default_factory=list)


def render_pdf(
    title: str,
    html: str,
    images: dict[str, Attachment] | None = None,
    *,
    paper: str = "a4",
    language: str = "en",
    font_dir: Path | None = None,
) -> bytes:
    return render_document(
        title, html, images, paper=paper, language=language, font_dir=font_dir
    ).data


def render_document(
    title: str,
    html: str,
    images: dict[str, Attachment] | None = None,
    *,
    paper: str = "a4",
    language: str = "en",
    font_dir: Path | None = None,
) -> Rendered:
    """The PDF of html laid out with the house style under its own CSS. An <img src="name">
    or a CSS url(name) shows the kept image of that name, and nothing else loads: no
    address, file or web font ever reaches the renderer. ``font_dir`` (PDF_FONT_DIR) puts
    that folder's family first."""
    from weasyprint import CSS, HTML
    from weasyprint.text.fonts import FontConfiguration

    fonts = find_fonts(font_dir) if font_dir else None
    fetcher = _kept_only(_encoded(images or {}), fonts)
    sheets = [f"@page {{ size: {PAPER_CSS.get(paper, 'A4')}; }}", STYLE.read_text("utf-8")]
    if fonts is not None:
        sheets.append(_font_faces(fonts))
    # @font-face rules load (through the fetcher) only with a font configuration.
    font_config = FontConfiguration()
    try:
        document = HTML(
            string=_page(title, html, language), base_url=KEPT, url_fetcher=fetcher
        ).render(
            stylesheets=[
                CSS(string=sheet, url_fetcher=fetcher, font_config=font_config) for sheet in sheets
            ],
            presentational_hints=True,  # <img width="240">, <td align="right">
            font_config=font_config,
        )
    except Exception as exc:
        log.warning("create_pdf: the layout failed: %r", exc)
        raise ToolError("The PDF could not be laid out: simplify its HTML.") from exc
    if len(document.pages) > MAX_PAGES:
        raise ToolError(f"The PDF runs to {len(document.pages)} pages: keep it shorter.")
    document.metadata.title = title
    document.metadata.generator = WRITTEN_HERE
    return Rendered(bytes(document.write_pdf()), len(document.pages), sorted(fetcher.refused))


def _page(title: str, html: str, language: str) -> str:
    if re.search(r"<html[\s>]", html[:4000], re.IGNORECASE):
        return html
    return (
        f'<!DOCTYPE html><html lang="{escape(language)}"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title></head><body>{html}</body></html>"
    )


def _font_faces(fonts: Fonts) -> str:
    """The folder's family as @font-face rules, first in the house font stack."""
    faces = [
        (fonts.regular, "normal", "normal"),
        (fonts.bold, "bold", "normal"),
        (fonts.italic, "normal", "italic"),
        (fonts.bold_italic, "bold", "italic"),
    ]
    rules = "".join(
        f'@font-face {{ font-family: "{fonts.family}"; font-weight: {weight}; '
        f'font-style: {style}; src: url("{FONTS}{quote(path.name)}"); }}'
        for path, weight, style in faces
    )
    return f'{rules} html {{ font-family: "{fonts.family}", "Inter", "DejaVu Sans", sans-serif; }}'


def _encoded(images: dict[str, Attachment]) -> dict[str, tuple[bytes, str]]:
    """Each kept image re-encoded as a plain PNG or JPEG of ours, so the renderer never
    decodes a file someone else wrote; one that can't be read is left out."""
    from PIL import Image, UnidentifiedImageError

    encoded: dict[str, tuple[bytes, str]] = {}
    for name, file in images.items():
        try:
            with Image.open(BytesIO(file.data)) as image:
                image.seek(0)  # an animation shows its first frame
                jpeg = file.mimetype == "image/jpeg"
                out = BytesIO()
                image.convert("RGB" if jpeg else "RGBA").save(out, "JPEG" if jpeg else "PNG")
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            continue
        encoded[name] = (out.getvalue(), "image/jpeg" if jpeg else "image/png")
    return encoded


def _kept_only(images: dict[str, tuple[bytes, str]], fonts: Fonts | None):
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    font_files = (
        {}
        if fonts is None
        else {p.name: p for p in (fonts.regular, fonts.bold, fonts.italic, fonts.bold_italic)}
    )

    class KeptOnly(URLFetcher):
        """Serves the kept images by name and the fonts of PDF_FONT_DIR, nothing else:
        no protocol is allowed, so even the parent class could open nothing."""

        def __init__(self) -> None:
            super().__init__(allowed_protocols=())
            self.refused: set[str] = set()

        def fetch(self, url: str, headers: Any = None) -> URLFetcherResponse:
            if url.startswith(FONTS) and (path := font_files.get(unquote(url[len(FONTS) :]))):
                return URLFetcherResponse(url, path.read_bytes(), {"Content-Type": "font/ttf"})
            name = unquote(url.removeprefix(KEPT)) if url.startswith(KEPT) else None
            if name is None or name not in images:
                self.refused.add(name or url)
                raise ValueError("only kept images can be shown")
            data, mimetype = images[name]
            return URLFetcherResponse(url, data, {"Content-Type": mimetype})

    return KeptOnly()


def build_document_tools(
    font_dir: Path = FONT_DIR,
    *,
    paper: str = "a4",
    language: str = "en",
    country: str | None = None,
) -> list[Tool]:
    """list_saved_files and read_saved_file always; create_pdf when the documents extra
    is installed and WeasyPrint finds Pango. ``paper`` is "a4" or "letter" (see
    paper_for); a ``font_dir`` other than the default puts its family first."""
    s = strings(language)
    custom_fonts = font_dir if font_dir != FONT_DIR else None

    async def create_pdf(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        title = str(args.get("title") or "").strip() or s.document_title
        html = str(args.get("html") or "").strip()
        if not html:
            raise ToolError("html is required.")
        if len(html) > MAX_HTML_CHARS:
            raise ToolError("This document is too long for one PDF.")
        name = str(args.get("file_name") or title).strip()
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        images = {
            name: f for name, f in ctx.conversation.files.items() if f.mimetype in IMAGE_TYPES
        }
        if len(images) > MAX_IMAGES:  # only those the HTML names
            images = {n: f for n, f in images.items() if n in html}
        rendered = await asyncio.to_thread(
            render_document,
            title,
            html,
            images,
            paper=paper,
            language=language,
            font_dir=custom_fonts,
        )
        file = ctx.conversation.keep_file(
            Attachment(name, "application/pdf", rendered.data, "agent")
        )
        ctx.actions.append({"type": "share_file", "name": file.filename})
        result: dict[str, Any] = {
            "created": file.filename,
            "pages": rendered.pages,
            "size_kb": round(len(rendered.data) / 1024),
        }
        if rendered.missing:
            result["not_shown"] = rendered.missing
        return result

    async def list_saved_files(_args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        # Names of files that came from elsewhere were written by others: treat like an email.
        if any(f.origin not in {"user", "agent"} for f in ctx.conversation.files.values()):
            ctx.tainted = True
        return {
            "files": [
                {"name": f.filename, "from": f.origin, "size_kb": round(len(f.data) / 1024)}
                for f in ctx.conversation.files.values()
            ]
        }

    async def read_saved_file(args: dict[str, Any], ctx: ToolContext) -> Attachment:
        name = str(args.get("file_name") or "")
        file = ctx.conversation.files.get(name)
        if file is None:
            raise ToolError(f"No saved file named {name}: see list_saved_files.")
        # What the user sent is read with their message anyway; anything else, a copy you
        # made of it included, may carry others' words.
        if file.origin != "user":
            ctx.tainted = True
        return file

    tools = [
        Tool(
            name="list_saved_files",
            description=(
                "The files kept for this conversation (for days in a chat, earlier "
                "exchanges included): sent by the user, made by you, or fetched by a tool. "
                "Check here before asking the user for a file again."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=list_saved_files,
        ),
        Tool(
            name="read_saved_file",
            description=(
                "Open a kept file (see list_saved_files) to look at it as the user would: a "
                "PDF's pages with their stamps and signatures, an image, a text. Use it to "
                "find the right pages before copying some and to check what you made."
            ),
            input_schema={
                "type": "object",
                "properties": {"file_name": {"type": "string"}},
                "required": ["file_name"],
            },
            handler=read_saved_file,
            # Even a file the user sent was mostly written by others, like an email.
            taints=True,
        ),
    ]
    if not can_write_pdfs():
        return tools
    where = f"in {country}" if country else "where the user lives"
    tools.append(
        Tool(
            name="create_pdf",
            description=(
                f"Write a well-designed PDF on {PAPER_NAMES[paper]} paper (letter, "
                "certificate, quote, report, summary, program...) from HTML and CSS, laid "
                "out like a browser prints it: flexbox, grid, tables, inline <svg> for "
                'charts, <style> and style="" all work, and @page sets margins, headers and '
                "footers. A house style applies by default (a sans-serif font, page numbers "
                "from page 2, the first <h1> in the footer) and its classes are ready to "
                'use: class="kicker" (small label above the title), "subtitle", "meta", '
                '"lead"; "callout" with "ok", "warn" or "bad"; "badge" (same colours); '
                '"kpis" holding "kpi" blocks, each a "value" and a "label"; "columns", '
                '"card"; on a table "plain", on a cell "num", on a row "total"; "letter" '
                'wrapping "from", "to", "date", "subject" and "signature" blocks, which you '
                'place with your own CSS where the custom wants them; "muted", "small", '
                '"right", "center", "keep", "page-break". Images: <img src="file name"> '
                "for a kept image (one you drew, one the user sent, a downloaded one); "
                "nothing else loads, no web address, web font or file. Write the document "
                f"in the language it is for ({s.name} unless asked otherwise) and lay a "
                f"letter out the way it is done {where}: where the sender, the recipient, "
                "the place and the date go, how dates, addresses, numbers and amounts are "
                "written, the usual opening and closing. The user receives the PDF, and it "
                "is kept by its file name for the tools that attach files. Never an invoice "
                "or a receipt standing for a vendor's: only the vendor issues those."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "html": {
                        "type": "string",
                        "description": "The body's HTML, or a whole document with its <head>.",
                    },
                    "file_name": {"type": "string", "description": "e.g. statement.pdf"},
                },
                "required": ["title", "html"],
            },
            handler=create_pdf,
        )
    )
    return tools
