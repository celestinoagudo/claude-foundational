"""Fixture builders for document_path_to_markdown tests.

Documents are generated on the fly (python-docx / reportlab / pypdf) so no
extra binaries need to be committed.
"""

import sys
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table
from reportlab.pdfgen import canvas
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------- DOCX ----
def make_docx(path: Path, build=None) -> Path:
    doc = Document()
    if build:
        build(doc)
    doc.save(str(path))
    return path


def make_pdf(path: Path, paragraphs=None, pages: int = 1, flowables=None) -> Path:
    styles = getSampleStyleSheet()
    story = list(flowables or [])
    if not flowables:
        for page in range(pages):
            for text in paragraphs or []:
                story.append(Paragraph(text.replace("{n}", str(page + 1)), styles["Normal"]))
            if page < pages - 1:
                story.append(PageBreak())
    SimpleDocTemplate(str(path), pagesize=letter).build(story or [Paragraph(" ", styles["Normal"])])
    return path


def _unicode_font() -> str | None:
    for candidate in (
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        if Path(candidate).exists():
            pdfmetrics.registerFont(TTFont("UniFont", candidate))
            return "UniFont"
    return None


@pytest.fixture
def simple_docx(tmp_path):
    def build(doc):
        doc.add_paragraph("First paragraph of the simple document.")
        doc.add_paragraph("Second paragraph with different words.")

    return make_docx(tmp_path / "simple.docx", build)


@pytest.fixture
def simple_pdf(tmp_path):
    return make_pdf(
        tmp_path / "simple.pdf",
        ["First paragraph of the simple document.", "Second paragraph with different words."],
    )


@pytest.fixture
def formatted_docx(tmp_path):
    def build(doc):
        doc.add_heading("Main Title", level=1)
        doc.add_heading("Section Two", level=2)
        doc.add_heading("Subsection Three", level=3)
        doc.add_paragraph("Bullet one", style="List Bullet")
        doc.add_paragraph("Bullet two", style="List Bullet")
        doc.add_paragraph("Nested bullet", style="List Bullet 2")
        doc.add_paragraph("Step one", style="List Number")
        doc.add_paragraph("Step two", style="List Number")
        p = doc.add_paragraph()
        p.add_run("bold text").bold = True
        p.add_run(" and ")
        p.add_run("italic text").italic = True
        code = doc.add_paragraph()
        code.add_run("print('hi')").font.name = "Courier New"
        doc.add_paragraph("A quoted passage.", style="Quote")
        table = doc.add_table(rows=3, cols=2)
        table.style = "Table Grid"
        for r, row in enumerate([("Name", "Qty"), ("Apples", "3"), ("Pears", "")]):
            for c, val in enumerate(row):
                table.cell(r, c).text = val

    return make_docx(tmp_path / "formatted.docx", build)


@pytest.fixture
def merged_cells_docx(tmp_path):
    def build(doc):
        t = doc.add_table(rows=2, cols=3)
        t.style = "Table Grid"
        t.cell(0, 0).merge(t.cell(0, 2)).text = "Merged header"
        for i, v in enumerate(["a", "b", "c"]):
            t.cell(1, i).text = v

    return make_docx(tmp_path / "merged.docx", build)


@pytest.fixture
def tables_pdf(tmp_path):
    data = [["Name", "Qty"], ["Apples", "3"], ["Pears", "7"]]
    return make_pdf(tmp_path / "tables.pdf", flowables=[Table(data)])


@pytest.fixture
def empty_docx(tmp_path):
    return make_docx(tmp_path / "empty.docx")


@pytest.fixture
def empty_pdf(tmp_path):
    """Valid PDF with a blank page and no text layer."""
    path = tmp_path / "scanned.pdf"
    c = canvas.Canvas(str(path), pagesize=letter)
    c.rect(100, 100, 200, 200, fill=1)  # image-like content, no text
    c.save()
    return path


@pytest.fixture
def corrupt_docx(tmp_path, simple_docx):
    path = tmp_path / "corrupt.docx"
    path.write_bytes(simple_docx.read_bytes()[:200])
    return path


@pytest.fixture
def corrupt_pdf(tmp_path):
    path = tmp_path / "corrupt.pdf"
    path.write_bytes(b"%PDF-1.4\n garbage that is not a pdf body")
    return path


@pytest.fixture
def encrypted_pdf(tmp_path, simple_pdf):
    reader = PdfReader(str(simple_pdf))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt("secret")
    path = tmp_path / "encrypted.pdf"
    with open(path, "wb") as f:
        writer.write(f)
    return path


@pytest.fixture
def encrypted_docx(tmp_path):
    """Office-encrypted files are OLE containers, not zip files."""
    path = tmp_path / "encrypted.docx"
    path.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 512)
    return path


@pytest.fixture
def unicode_docx(tmp_path):
    def build(doc):
        doc.add_paragraph("Accents: café naïve résumé")
        doc.add_paragraph("CJK: 你好世界 こんにちは")
        doc.add_paragraph("Emoji: 🚀🙂")
        doc.add_paragraph("RTL: שלום עולם مرحبا")
        doc.add_paragraph("Math: ∑ ∞ ≠ π")

    return make_docx(tmp_path / "unicode.docx", build)


@pytest.fixture
def special_chars_docx(tmp_path):
    def build(doc):
        doc.add_paragraph("literal * star and _ underscore and # hash and | pipe")

    return make_docx(tmp_path / "special.docx", build)


@pytest.fixture
def whitespace_docx(tmp_path):
    def build(doc):
        doc.add_paragraph("Alpha")
        for _ in range(8):
            doc.add_paragraph("")
        doc.add_paragraph("Beta\u00a0with\u00a0nbsp")

    return make_docx(tmp_path / "whitespace.docx", build)


@pytest.fixture
def link_docx(tmp_path):
    def build(doc):
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        p = doc.add_paragraph("See ")
        rid = doc.part.relate_to("https://example.com/", RT.HYPERLINK, is_external=True)
        link = OxmlElement("w:hyperlink")
        link.set(qn("r:id"), rid)
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "the site"
        run.append(text)
        link.append(run)
        p._p.append(link)

    return make_docx(tmp_path / "link.docx", build)


@pytest.fixture
def large_pdf(tmp_path):
    return make_pdf(
        tmp_path / "large.pdf",
        [f"Page {{n}} marker PAGEMARK{{n}} " + "lorem ipsum dolor sit amet " * 20],
        pages=120,
    )


@pytest.fixture
def huge_docx(tmp_path):
    def build(doc):
        for i in range(2500):
            doc.add_paragraph(f"Paragraph {i} " + "filler text " * 20)

    return make_docx(tmp_path / "huge.docx", build)
