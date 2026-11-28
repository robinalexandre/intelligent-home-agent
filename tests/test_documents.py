import socket
import urllib.request
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from intelligent_home_agent.conversations import Attachment
from intelligent_home_agent.tools import ToolError, ToolRegistry, build_document_tools, documents
from intelligent_home_agent.tools.documents import (
    FONT_DIR,
    can_write_pdfs,
    find_fonts,
    paper_for,
    render_document,
    render_pdf,
    written_here,
)

needs_weasyprint = pytest.mark.skipif(
    not can_write_pdfs(), reason="needs the documents extra and Pango"
)


def tools(font_dir: Path = FONT_DIR, **kwargs):
    return {t.name: t for t in build_document_tools(font_dir, **kwargs)}


def _image(size=(800, 400), kind="PNG") -> bytes:
    out = BytesIO()
    Image.new("RGB", size, "red").save(out, kind)
    return out.getvalue()


def _pdf(data: bytes) -> PdfReader:
    return PdfReader(BytesIO(data))


def _images_in(data: bytes) -> int:
    return sum(len(page.images) for page in _pdf(data).pages)


@needs_weasyprint
async def test_creates_a_pdf_kept_by_name_and_shared(ctx):
    result = await tools()["create_pdf"].handler(
        {
            "title": "Packing list",
            "html": "<h1>Statement</h1><p>For the trip, Sam packs… 1 200 € — Zoë</p>"
            "<ul><li>No outstanding debt</li></ul>",
            "file_name": "statement",
        },
        ctx,
    )

    assert result == {"created": "statement.pdf", "pages": 1, "size_kb": result["size_kb"]}
    file = ctx.conversation.files["statement.pdf"]
    assert file.data.startswith(b"%PDF") and file.origin == "agent"
    assert ctx.actions == [{"type": "share_file", "name": "statement.pdf"}]
    text = _pdf(file.data).pages[0].extract_text()
    assert "1 200 €" in text and "Zoë" in text
    assert _pdf(file.data).metadata["/Title"] == "Packing list"
    assert written_here(file)
    assert not written_here(Attachment("invoice.pdf", "application/pdf", file.data, "mail"))


def test_the_paper_is_a_setting_and_follows_the_country_when_left_to_it():
    assert paper_for("auto", "US") == "letter" and paper_for("auto", "Canada") == "letter"
    assert paper_for("auto", "FR") == "a4" and paper_for("auto", None) == "a4"
    assert paper_for("A4", "US") == "a4" and paper_for("letter", "DE") == "letter"


@needs_weasyprint
def test_a_pdf_is_laid_out_on_the_paper_asked():
    def size(paper: str) -> tuple[int, int]:
        box = _pdf(render_pdf("x", "<p>Hello</p>", paper=paper)).pages[0].mediabox
        return round(box.width), round(box.height)

    assert size("a4") == (595, 842)
    assert size("letter") == (612, 792)
    # The document's own @page wins over the setting.
    own = render_pdf("x", "<style>@page { size: A5 }</style><p>Hello</p>", paper="letter")
    assert round(_pdf(own).pages[0].mediabox.width) == 420


@needs_weasyprint
def test_the_tool_tells_the_model_the_paper_the_language_and_the_country():
    here = tools(paper="letter", language="en", country="US")["create_pdf"]
    assert "on US Letter paper" in here.description
    assert "English unless asked otherwise" in here.description
    assert "the way it is done in US" in here.description
    there = tools(language="fr")["create_pdf"]
    assert "on A4 paper" in there.description
    assert "French unless asked otherwise" in there.description
    assert "where the user lives" in there.description
    assert '"callout"' in there.description and "nothing else loads" in there.description


@needs_weasyprint
async def test_a_pdf_without_a_title_is_named_in_the_users_language(ctx):
    result = await tools(language="fr")["create_pdf"].handler(
        {"title": " ", "html": "<p>Bonjour</p>"}, ctx
    )
    assert result["created"] == "Document.pdf"


def test_fonts_are_found_by_family_in_the_folder_given(tmp_path):
    assert find_fonts(tmp_path) is None and find_fonts(tmp_path / "absent") is None
    for name in ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-Italic.ttf", "x.txt"):
        (tmp_path / name).write_bytes(b"")
    noto = find_fonts(tmp_path)
    assert noto.family == "NotoSans" and noto.italic.name == "NotoSans-Italic.ttf"
    assert noto.bold_italic.name == "NotoSans-Bold.ttf"  # no bold italic: the bold file
    for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
        (tmp_path / name).write_bytes(b"")
    dejavu = find_fonts(tmp_path)
    assert dejavu.family == "DejaVuSans" and dejavu.italic.name == "DejaVuSans.ttf"


@needs_weasyprint
def test_the_font_folder_s_family_is_used_and_only_its_files_are_read(tmp_path):
    serif = Path("/usr/share/fonts/truetype/dejavu")
    if not (serif / "DejaVuSerif.ttf").exists():
        pytest.skip("needs DejaVu Serif on this machine")
    (tmp_path / "Book-Regular.ttf").write_bytes((serif / "DejaVuSerif.ttf").read_bytes())
    (tmp_path / "Book-Bold.ttf").write_bytes((serif / "DejaVuSerif-Bold.ttf").read_bytes())
    rendered = render_document("x", "<p>Hello <b>Sam</b></p>", font_dir=tmp_path, language="en")
    fonts = _pdf(rendered.data).pages[0]["/Resources"]["/Font"].values()
    names = {str(font.get_object()["/BaseFont"]).split("+")[-1] for font in fonts}
    assert names and all(name.startswith("Book") for name in names)
    assert rendered.missing == []


def test_without_the_pdf_libraries_only_the_file_tools_are_there(monkeypatch):
    monkeypatch.setattr(documents, "can_write_pdfs", lambda: False)
    assert set(tools()) == {"list_saved_files", "read_saved_file"}


@needs_weasyprint
def test_nothing_outside_the_kept_images_is_ever_loaded(tmp_path, monkeypatch):
    secret = tmp_path / "token.png"
    secret.write_bytes(_image())
    (tmp_path / "x.css").write_text("p { color: red }")

    def no_network(*args, **kwargs):
        raise AssertionError("the renderer reached the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", no_network)
    rendered = render_document(
        "x",
        f'<link rel="stylesheet" href="file://{tmp_path}/x.css">'
        "<style>@import url(https://evil.example/a.css);"
        "@font-face { font-family: F; src: url(https://evil.example/f.woff) }"
        "p { background: url(http://169.254.169.254/latest) }</style>"
        f'<p>Hello</p><IMG src="{secret}"><img src="file://{secret}">'
        '<img src="http://intranet/a.png"><img src="/app/data/login.json">'
        '<img src="https://fonts.invalid/DejaVuSans.ttf">'
        '<img src="data:image/png;base64,iVBORw0KGgo=">'
        '<svg width="10" height="10"><image href="https://evil.example/s.png"/></svg>'
        '<object data="https://evil.example/o.html"></object>',
    )
    assert rendered.data.startswith(b"%PDF")
    assert _images_in(rendered.data) == 0
    assert any("evil.example/a.css" in url for url in rendered.missing)
    assert any("169.254.169.254" in url for url in rendered.missing)
    assert any(str(secret) in url for url in rendered.missing)


@needs_weasyprint
async def test_kept_images_show_in_text_tables_and_css(ctx):
    ctx.conversation.files.update(
        {
            "drawing 1.png": Attachment("drawing 1.png", "image/png", _image(), "agent"),
            "start.jpg": Attachment("start.jpg", "image/jpeg", _image(kind="JPEG"), "web"),
            "anim.gif": Attachment("anim.gif", "image/gif", _image(kind="GIF"), "agent"),
            "logo.png": Attachment("logo.png", "image/png", _image((100, 100)), "user"),
        }
    )
    result = await tools()["create_pdf"].handler(
        {
            "title": "Program",
            "html": '<h1>Program</h1><img src="drawing 1.png" width="200">'
            "<table><tr><th>Exercise</th><th>Start</th></tr>"
            '<tr><td>Curl</td><td><img src="start.jpg"></td></tr></table>'
            '<p><img src="anim.gif"><img src="absent.png"></p>'
            '<div style="width: 20mm; height: 20mm; background: url(logo.png)"></div>',
        },
        ctx,
    )
    # The CSS background is drawn through a pattern, which pypdf doesn't list as an image.
    assert _images_in(ctx.conversation.files["Program.pdf"].data) == 3
    assert result["not_shown"] == ["absent.png"]


@needs_weasyprint
def test_a_tall_image_fits_on_its_page():
    tall = Attachment("tall.png", "image/png", _image((1000, 3000)))
    broken = Attachment("broken.png", "image/png", b"\x89PNG not really")
    rendered = render_document(
        "x",
        '<h1>Plan</h1><img src="tall.png"><img src="broken.png">',
        {"tall.png": tall, "broken.png": broken},
    )
    assert rendered.pages == 1 and _images_in(rendered.data) == 1
    assert rendered.missing == ["broken.png"]


@needs_weasyprint
def test_the_document_s_own_css_and_rich_cells_are_laid_out():
    rendered = render_document(
        "Budget",
        "<style>.big { font-size: 30pt }</style>"
        '<div class="kpis"><div class="kpi"><div class="value big">2 300 €</div>'
        '<div class="label">a month</div></div></div>'
        "<table><tr><th>Who</th><th class=num>Amount</th></tr>"
        "<tr><td><p>Sam</p><ul><li>tent + stove</li></ul></td>"
        "<td class=num><b>2 300 €</b> / month<br>rounded</td></tr></table>",
    )
    text = _pdf(rendered.data).pages[0].extract_text()
    assert "tent + stove" in text and "rounded" in text and "a month" in text


@needs_weasyprint
def test_its_own_pdfs_are_marked_whatever_the_html_claims():
    data = render_pdf(
        "Receipt",
        '<html><head><meta name="generator" content="Example Store"><title>Invoice</title>'
        "</head><body><p>Receipt</p></body></html>",
    )
    assert written_here(Attachment("r.pdf", "application/pdf", data, "agent"))
    assert _pdf(data).metadata["/Title"] == "Receipt"


@needs_weasyprint
def test_a_document_too_long_is_refused():
    with pytest.raises(ToolError, match="pages"):
        render_pdf("x", '<p style="break-after: page">a</p>' * 70)


async def test_listing_files_from_elsewhere_taints_the_request(ctx):
    listing = tools()["list_saved_files"]
    ctx.conversation.files["quote.pdf"] = Attachment("quote.pdf", "application/pdf", b"x")
    await listing.handler({}, ctx)
    assert not ctx.tainted

    ctx.conversation.files["page.pdf"] = Attachment("page.pdf", "application/pdf", b"x", "web")
    result = await listing.handler({}, ctx)
    assert ctx.tainted
    assert {f["name"] for f in result["files"]} == {"quote.pdf", "page.pdf"}


@needs_weasyprint
async def test_empty_html_is_refused(ctx):
    with pytest.raises(ToolError, match="html is required"):
        await tools()["create_pdf"].handler({"title": "x", "html": " "}, ctx)


async def test_a_kept_file_opens_tainting_unless_the_user_sent_it(ctx):
    read = tools()["read_saved_file"]
    sent = Attachment("quote.pdf", "application/pdf", b"x")
    copy = Attachment("quote p2.pdf", "application/pdf", b"y", "agent")
    ctx.conversation.files.update({"quote.pdf": sent, "quote p2.pdf": copy})

    assert await read.handler({"file_name": "quote.pdf"}, ctx) is sent
    assert not ctx.tainted
    assert await read.handler({"file_name": "quote p2.pdf"}, ctx) is copy
    assert ctx.tainted
    with pytest.raises(ToolError, match="No saved file"):
        await read.handler({"file_name": "nope.pdf"}, ctx)
    assert read.taints


async def test_reading_a_kept_file_taints_the_rest_of_the_request(ctx):
    registry = ToolRegistry()
    registry.extend(build_document_tools())
    ctx.conversation.files["quote.pdf"] = Attachment("quote.pdf", "application/pdf", b"%PDF-1.4")

    result = await registry.run("read_saved_file", {"file_name": "quote.pdf"}, ctx)

    assert result.filename == "quote.pdf"
    # The agent taints the request after the batch, even for a file the user sent: others
    # wrote most of it. Listing and writing a PDF read nothing.
    assert registry.taints("read_saved_file")
    assert not registry.taints("list_saved_files") and not registry.taints("create_pdf")
