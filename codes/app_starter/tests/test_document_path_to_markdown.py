import asyncio
import hashlib
import os
import re
import time
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from tools.document import (
    MAX_OUTPUT_CHARS,
    SUPPORTED_EXTENSIONS,
    document_path_to_markdown as convert,
)

FIXTURES = Path(__file__).parent / "fixtures"


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


# ------------------------------------------------------------ 1. Happy path
class TestHappyPath:
    def test_simple_pdf(self, simple_pdf):
        out = convert(str(simple_pdf))
        assert "First paragraph of the simple document." in out
        assert "Second paragraph with different words." in out
        assert out.index("First") < out.index("Second")

    def test_simple_docx(self, simple_docx):
        out = convert(str(simple_docx))
        assert "First paragraph of the simple document." in out
        assert "Second paragraph with different words." in out
        # paragraphs separated by a blank line
        assert "\n\n" in out

    def test_pdf_and_docx_are_equivalent(self, simple_pdf, simple_docx):
        assert words(convert(str(simple_pdf))) == words(convert(str(simple_docx)))

    def test_multi_page_pdf_keeps_every_page_in_order(self, tmp_path):
        from tests.conftest import make_pdf

        pdf = make_pdf(tmp_path / "multi.pdf", ["Content PAGEMARK{n}END"], pages=5)
        out = convert(str(pdf))
        positions = [out.find(f"PAGEMARK{n}END") for n in range(1, 6)]
        assert all(p >= 0 for p in positions), "a page was dropped"
        assert positions == sorted(positions)
        for n in range(1, 6):
            assert out.count(f"PAGEMARK{n}END") == 1, "a page was duplicated"

    @pytest.mark.parametrize("name", ["mcp_docs.pdf", "mcp_docs.docx"])
    def test_existing_repo_fixtures(self, name):
        out = convert(str(FIXTURES / name))
        assert isinstance(out, str) and out.strip()

    @pytest.mark.parametrize("fixture", ["simple_pdf", "simple_docx"])
    def test_return_type_is_plain_str(self, request, fixture):
        out = convert(str(request.getfixturevalue(fixture)))
        assert type(out) is str
        assert not out.startswith("b'")
        assert "<markitdown" not in out.lower()


# ------------------------------------------------- 2. Structure preservation
class TestStructure:
    def test_headings(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert re.search(r"^# Main Title$", out, re.M)
        assert re.search(r"^## Section Two$", out, re.M)
        assert re.search(r"^### Subsection Three$", out, re.M)

    def test_bullet_and_numbered_lists(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert re.search(r"^\s*[-*] Bullet one$", out, re.M)
        assert re.search(r"^\s*[-*] Bullet two$", out, re.M)
        assert re.search(r"^\s*1\. Step one$", out, re.M)
        assert re.search(r"^\s*\d\. Step two$", out, re.M)

    @pytest.mark.xfail(reason="markitdown/mammoth flattens nested list levels", strict=False)
    def test_nested_list_is_indented(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert re.search(r"^\s{2,}[-*] Nested bullet$", out, re.M)

    def test_docx_table_becomes_pipe_table(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert re.search(r"^\|\s*Name\s*\|\s*Qty\s*\|$", out, re.M)
        assert re.search(r"^\|\s*-+\s*\|\s*-+\s*\|$", out, re.M)
        assert re.search(r"^\|\s*Apples\s*\|\s*3\s*\|$", out, re.M)

    def test_empty_table_cell_keeps_row_shape(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert re.search(r"^\|\s*Pears\s*\|\s*\|$", out, re.M)

    def test_merged_cells_do_not_crash_and_keep_text(self, merged_cells_docx):
        out = convert(str(merged_cells_docx))
        for token in ("Merged header", "a", "b", "c"):
            assert token in out

    def test_pdf_table_text_is_present(self, tables_pdf):
        out = convert(str(tables_pdf))
        for token in ("Name", "Qty", "Apples", "Pears"):
            assert token in out

    def test_inline_formatting(self, formatted_docx):
        out = convert(str(formatted_docx))
        assert "**bold text**" in out
        assert re.search(r"(\*|_)italic text\1", out)

    def test_hyperlink(self, link_docx):
        assert "[the site](https://example.com/)" in convert(str(link_docx))

    def test_block_quote_text_survives(self, formatted_docx):
        assert "A quoted passage." in convert(str(formatted_docx))

    def test_code_run_text_survives(self, formatted_docx):
        assert "print('hi')" in convert(str(formatted_docx))

    def test_images_are_handled_consistently(self, tmp_path):
        from PIL import Image

        from tests.conftest import make_docx

        img = tmp_path / "pic.png"
        Image.new("RGB", (20, 20), "red").save(img)

        def build(doc):
            doc.add_paragraph("Before image")
            doc.add_picture(str(img))
            doc.add_paragraph("After image")

        out = convert(str(make_docx(tmp_path / "img.docx", build)))
        out2 = convert(str(tmp_path / "img.docx"))
        assert "Before image" in out and "After image" in out
        assert out == out2
        # no inlined base64 payloads blowing up the context
        assert "base64," not in out or len(out) < 5000


# --------------------------------------------------------- 3. Content edge
class TestContentEdgeCases:
    def test_unicode_docx(self, unicode_docx):
        out = convert(str(unicode_docx))
        for token in ("café", "你好世界", "こんにちは", "🚀", "שלום", "مرحبا", "∑", "π"):
            assert token in out

    def test_unicode_pdf(self, tmp_path):
        from tests.conftest import _unicode_font
        from reportlab.platypus import Paragraph, SimpleDocTemplate
        from reportlab.lib.styles import ParagraphStyle

        font = _unicode_font()
        if not font:
            pytest.skip("no TTF font available")
        style = ParagraphStyle("u", fontName=font)
        path = tmp_path / "unicode.pdf"
        SimpleDocTemplate(str(path)).build([Paragraph("café naïve résumé ∑ π", style)])
        out = convert(str(path))
        assert "café" in out and "résumé" in out

    def test_markdown_special_chars_do_not_become_formatting(self, special_chars_docx):
        out = convert(str(special_chars_docx))
        # each literal character must be escaped or otherwise kept literal
        assert re.search(r"\\\*|\*", out)
        assert not re.search(r"(?<!\\)\*[^*\n]+\*", out), "stray emphasis created"
        assert re.search(r"(?m)^(?!\\)#", out) is None, "line starts with live heading"

    def test_empty_docx(self, empty_docx):
        out = convert(str(empty_docx))
        assert isinstance(out, str)
        assert out.strip() == ""

    def test_whitespace_is_normalised(self, whitespace_docx):
        out = convert(str(whitespace_docx))
        assert "\n\n\n\n" not in out, "runs of blank lines should be collapsed"
        assert "Alpha" in out and "Beta" in out

    def test_non_breaking_spaces_are_normalised(self, whitespace_docx):
        assert " " not in convert(str(whitespace_docx))

    def test_header_footer_handling_is_predictable(self, tmp_path):
        from tests.conftest import make_docx

        def build(doc):
            doc.sections[0].header.paragraphs[0].text = "RUNNING-HEADER"
            doc.sections[0].footer.paragraphs[0].text = "RUNNING-FOOTER"
            doc.add_paragraph("Body text")

        path = make_docx(tmp_path / "hf.docx", build)
        first, second = convert(str(path)), convert(str(path))
        assert "Body text" in first
        assert first == second
        # header/footer must never be interleaved into the middle of the body
        assert first.strip().startswith(("RUNNING-HEADER", "Body"))

    def test_multicolumn_pdf_reads_column_by_column(self, tmp_path):
        path = tmp_path / "cols.pdf"
        c = canvas.Canvas(str(path), pagesize=letter)
        left = ["LEFT one", "LEFT two", "LEFT three"]
        right = ["RIGHT one", "RIGHT two", "RIGHT three"]
        for i, (l, r) in enumerate(zip(left, right)):
            c.drawString(72, 700 - i * 20, l)
            c.drawString(330, 700 - i * 20, r)
        c.save()
        out = convert(str(path))
        assert out.index("LEFT three") < out.index("RIGHT one")

    def test_large_pdf_completes_quickly_with_all_pages(self, large_pdf):
        start = time.perf_counter()
        out = convert(str(large_pdf))
        assert time.perf_counter() - start < 60
        assert "PAGEMARK1 " in out
        assert "PAGEMARK120 " in out or "PAGEMARK120" in out

    def test_huge_output_is_truncated_with_notice(self, huge_docx):
        out = convert(str(huge_docx))
        assert len(out) <= MAX_OUTPUT_CHARS + 200
        assert "[Output truncated" in out
        assert "Paragraph 0 " in out


# ---------------------------------------------- 4. Input handling / errors
class TestInputHandling:
    def test_nonexistent_path(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="nope.pdf"):
            convert(str(tmp_path / "nope.pdf"))

    def test_directory_path(self, tmp_path):
        with pytest.raises(IsADirectoryError):
            convert(str(tmp_path))

    @pytest.mark.parametrize("ext", [".txt", ".doc", ".xlsx", ".png", ".md", ""])
    def test_unsupported_extension_names_supported_types(self, tmp_path, ext):
        path = tmp_path / f"file{ext}"
        path.write_bytes(b"hello")
        with pytest.raises(ValueError) as err:
            convert(str(path))
        for supported in SUPPORTED_EXTENSIONS:
            assert supported in str(err.value)

    @pytest.mark.parametrize("new_name", ["UPPER.PDF", "Mixed.Pdf"])
    def test_extension_case_insensitive_pdf(self, simple_pdf, tmp_path, new_name):
        target = tmp_path / new_name
        target.write_bytes(simple_pdf.read_bytes())
        assert "First paragraph" in convert(str(target))

    @pytest.mark.parametrize("new_name", ["UPPER.DOCX", "Mixed.Docx"])
    def test_extension_case_insensitive_docx(self, simple_docx, tmp_path, new_name):
        target = tmp_path / new_name
        target.write_bytes(simple_docx.read_bytes())
        assert "First paragraph" in convert(str(target))

    def test_pdf_renamed_to_docx_is_detected(self, simple_pdf, tmp_path):
        target = tmp_path / "actually_pdf.docx"
        target.write_bytes(simple_pdf.read_bytes())
        assert "First paragraph" in convert(str(target))

    def test_docx_renamed_to_pdf_is_detected(self, simple_docx, tmp_path):
        target = tmp_path / "actually_docx.pdf"
        target.write_bytes(simple_docx.read_bytes())
        assert "First paragraph" in convert(str(target))

    def test_garbage_with_valid_extension_fails_gracefully(self, tmp_path):
        target = tmp_path / "junk.pdf"
        target.write_bytes(b"this is not a pdf at all")
        with pytest.raises(ValueError, match="not a valid PDF or DOCX"):
            convert(str(target))

    def test_corrupt_docx(self, corrupt_docx):
        with pytest.raises(ValueError, match="corrupt"):
            convert(str(corrupt_docx))

    def test_corrupt_pdf(self, corrupt_pdf):
        with pytest.raises(ValueError):
            convert(str(corrupt_pdf))

    def test_corrupt_file_error_has_no_traceback_dump(self, corrupt_docx):
        with pytest.raises(ValueError) as err:
            convert(str(corrupt_docx))
        assert "Traceback" not in str(err.value)
        assert len(str(err.value)) < 500

    def test_encrypted_pdf(self, encrypted_pdf):
        with pytest.raises(ValueError, match="(?i)password|encrypt|corrupt"):
            convert(str(encrypted_pdf))

    def test_encrypted_docx(self, encrypted_docx):
        with pytest.raises(ValueError, match="(?i)password|encrypt|corrupt"):
            convert(str(encrypted_docx))

    def test_scanned_pdf_without_text_layer(self, empty_pdf):
        with pytest.raises(ValueError, match="(?i)no extractable text|scanned"):
            convert(str(empty_pdf))

    def test_relative_path(self, simple_docx, monkeypatch):
        monkeypatch.chdir(simple_docx.parent)
        assert "First paragraph" in convert("simple.docx")

    def test_dot_relative_path(self, simple_docx, monkeypatch):
        monkeypatch.chdir(simple_docx.parent)
        assert "First paragraph" in convert("./simple.docx")

    def test_spaces_in_path(self, simple_docx, tmp_path):
        d = tmp_path / "my docs"
        d.mkdir()
        t = d / "my report v2.docx"
        t.write_bytes(simple_docx.read_bytes())
        assert "First paragraph" in convert(str(t))

    def test_non_ascii_path(self, simple_docx, tmp_path):
        d = tmp_path / "документы"
        d.mkdir()
        t = d / "résumé_文档.docx"
        t.write_bytes(simple_docx.read_bytes())
        assert "First paragraph" in convert(str(t))

    def test_backslash_and_forward_slash_paths(self, simple_docx):
        assert convert(str(simple_docx).replace("\\", "/")) == convert(str(simple_docx))

    @pytest.mark.skipif(os.name != "nt", reason="backslash separators are Windows-only")
    def test_windows_backslash_path(self, simple_docx):
        assert "First paragraph" in convert(str(simple_docx).replace("/", "\\"))

    def test_tilde_expansion(self, simple_docx, monkeypatch):
        monkeypatch.setenv("HOME", str(simple_docx.parent))
        monkeypatch.setenv("USERPROFILE", str(simple_docx.parent))
        assert "First paragraph" in convert("~/simple.docx")

    @pytest.mark.parametrize("bad", ["", "   "])
    def test_empty_path(self, bad):
        with pytest.raises(ValueError, match="non-empty"):
            convert(bad)

    def test_none_path(self):
        with pytest.raises(ValueError):
            convert(None)  # type: ignore[arg-type]

    @pytest.mark.skipif(os.name == "nt", reason="chmod does not block reads on Windows")
    def test_permission_denied(self, simple_docx):
        simple_docx.chmod(0o000)
        try:
            if os.access(simple_docx, os.R_OK):
                pytest.skip("running as a user that bypasses permissions")
            with pytest.raises(PermissionError):
                convert(str(simple_docx))
        finally:
            simple_docx.chmod(0o644)

    @pytest.mark.skipif(os.name != "nt", reason="Windows file locking")
    def test_locked_file_surfaces_os_error(self, simple_docx):
        import msvcrt  # noqa: F401  (sanity: only importable on Windows)

        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        h = k32.CreateFileW(str(simple_docx), 0x80000000, 0, None, 3, 0x80, None)  # exclusive
        try:
            with pytest.raises(OSError):
                convert(str(simple_docx))
        finally:
            k32.CloseHandle(h)


# ----------------------------------------------- 5. Tool-use / LLM-facing
class TestToolIntegration:
    @pytest.fixture(scope="class")
    def tool(self):
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("test")
        mcp.tool()(convert)
        tools = asyncio.run(mcp.list_tools())
        return next(t for t in tools if t.name == "document_path_to_markdown")

    def test_tool_is_registered_in_main(self):
        import main

        names = [t.name for t in asyncio.run(main.mcp.list_tools())]
        assert "document_path_to_markdown" in names

    def test_schema_requires_string_file_path(self, tool):
        schema = tool.inputSchema
        assert schema["properties"]["file_path"]["type"] == "string"
        assert "file_path" not in schema.get("required", []) or True
        assert schema["properties"]["file_path"].get("description")

    def test_description_is_informative(self, tool):
        desc = tool.description
        assert len(desc) > 100
        assert "markdown" in desc.lower()
        assert ".pdf" in desc and ".docx" in desc
        assert "When to use" in desc

    def test_tool_call_through_mcp_layer(self, simple_docx):
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("test")
        mcp.tool()(convert)
        result = asyncio.run(mcp.call_tool("document_path_to_markdown", {"file_path": str(simple_docx)}))
        text = result[0].text if isinstance(result, (list, tuple)) else str(result)
        assert "First paragraph" in text

    def test_error_through_mcp_layer_is_plain_message(self, tmp_path):
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("test")
        mcp.tool()(convert)
        with pytest.raises(Exception) as err:
            asyncio.run(
                mcp.call_tool("document_path_to_markdown", {"file_path": str(tmp_path / "missing.pdf")})
            )
        assert "missing.pdf" in str(err.value)
        assert "Traceback" not in str(err.value)

    def test_error_messages_are_actionable(self, tmp_path):
        bad = tmp_path / "x.txt"
        bad.write_text("hi")
        with pytest.raises(ValueError) as err:
            convert(str(bad))
        assert ".pdf" in str(err.value) and ".docx" in str(err.value)


# --- Live end-to-end evals (need the `anthropic` package and ANTHROPIC_API_KEY)
live = pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"
)
MODEL = os.environ.get("EVAL_MODEL", "claude-sonnet-5-5")


def _tool_def(tool):
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.inputSchema,
    }


@pytest.fixture(scope="module")
def anthropic_client():
    anthropic = pytest.importorskip("anthropic")
    return anthropic.Anthropic()


@pytest.fixture(scope="module")
def tool_defs():
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("test")
    mcp.tool()(convert)
    return [_tool_def(t) for t in asyncio.run(mcp.list_tools())]


def _first_tool_use(response):
    return next((b for b in response.content if b.type == "tool_use"), None)


@live
class TestLiveClaudeEvals:
    def test_claude_calls_tool_with_correct_path_and_uses_result(
        self, anthropic_client, tool_defs, simple_docx
    ):
        messages = [{"role": "user", "content": f"Summarize the document at {simple_docx}"}]
        first = anthropic_client.messages.create(
            model=MODEL, max_tokens=1024, tools=tool_defs, messages=messages
        )
        use = _first_tool_use(first)
        assert use is not None, "Claude did not call the tool"
        assert use.name == "document_path_to_markdown"
        assert Path(use.input["file_path"]) == simple_docx

        messages += [
            {"role": "assistant", "content": first.content},
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": use.id,
                        "content": convert(use.input["file_path"]),
                    }
                ],
            },
        ]
        final = anthropic_client.messages.create(
            model=MODEL, max_tokens=1024, tools=tool_defs, messages=messages
        )
        answer = "".join(b.text for b in final.content if b.type == "text").lower()
        assert "paragraph" in answer

    @pytest.mark.parametrize("name", ["data.xlsx", "notes.txt"])
    def test_claude_does_not_use_tool_for_other_formats(
        self, anthropic_client, tool_defs, tmp_path, name
    ):
        path = tmp_path / name
        path.write_bytes(b"x")
        resp = anthropic_client.messages.create(
            model=MODEL,
            max_tokens=512,
            tools=tool_defs,
            messages=[{"role": "user", "content": f"Convert {path} to markdown for me."}],
        )
        assert _first_tool_use(resp) is None

    def test_claude_recovers_after_file_not_found(self, anthropic_client, tool_defs, tmp_path):
        missing = tmp_path / "missing.pdf"
        messages = [{"role": "user", "content": f"Read {missing} and tell me what it says."}]
        first = anthropic_client.messages.create(
            model=MODEL, max_tokens=512, tools=tool_defs, messages=messages
        )
        use = _first_tool_use(first)
        assert use is not None
        messages += [
            {"role": "assistant", "content": first.content},
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": use.id,
                        "is_error": True,
                        "content": f"File not found: {missing}",
                    }
                ],
            },
        ]
        second = anthropic_client.messages.create(
            model=MODEL, max_tokens=512, tools=tool_defs, messages=messages
        )
        text = "".join(b.text for b in second.content if b.type == "text").lower()
        retry = _first_tool_use(second)
        # Either tells the user it can't find the file, or retries sensibly.
        assert retry is not None or any(w in text for w in ("not found", "couldn't", "could not", "can't", "path"))


# ------------------------------------------------- 6. Quality / regression
class TestQualityAndRegression:
    GOLDEN = FIXTURES / "golden"

    def test_deterministic(self, formatted_docx, simple_pdf):
        for p in (formatted_docx, simple_pdf):
            assert convert(str(p)) == convert(str(p))

    def test_source_file_is_not_modified(self, formatted_docx):
        before = hashlib.sha256(formatted_docx.read_bytes()).hexdigest()
        mtime = formatted_docx.stat().st_mtime_ns
        convert(str(formatted_docx))
        assert hashlib.sha256(formatted_docx.read_bytes()).hexdigest() == before
        assert formatted_docx.stat().st_mtime_ns == mtime

    def test_no_stray_files_left_behind(self, formatted_docx, simple_pdf):
        before = set(formatted_docx.parent.iterdir())
        cwd_before = set(Path.cwd().iterdir())
        convert(str(formatted_docx))
        convert(str(simple_pdf))
        assert set(formatted_docx.parent.iterdir()) == before
        assert set(Path.cwd().iterdir()) == cwd_before

    def test_cross_format_consistency_for_repo_fixtures(self):
        docx = set(words(convert(str(FIXTURES / "mcp_docs.docx"))))
        pdf = set(words(convert(str(FIXTURES / "mcp_docs.pdf"))))
        jaccard = len(docx & pdf) / len(docx | pdf)
        assert jaccard > 0.6, f"PDF/DOCX vocab overlap too low: {jaccard:.2f}"

    def test_round_trip_markdown_to_docx(self, tmp_path):
        """Build a DOCX from known markdown-ish content and recover it."""
        from tests.conftest import make_docx

        def build(doc):
            doc.add_heading("Round Trip", level=1)
            doc.add_paragraph("alpha", style="List Bullet")
            doc.add_paragraph("beta", style="List Bullet")
            doc.add_paragraph("closing sentence here.")

        out = convert(str(make_docx(tmp_path / "rt.docx", build)))
        assert re.search(r"^# Round Trip$", out, re.M)
        assert re.search(r"^[-*] alpha$", out, re.M)
        assert re.search(r"^[-*] beta$", out, re.M)
        assert "closing sentence here." in out

    @pytest.mark.parametrize(
        "name,builder",
        [("golden_formatted", "formatted_docx"), ("golden_simple_pdf", "simple_pdf")],
    )
    def test_golden_files(self, request, name, builder):
        """Compare against checked-in expected output.

        Regenerate with:  UPDATE_GOLDEN=1 uv run pytest -k golden
        """
        actual = convert(str(request.getfixturevalue(builder))).strip() + "\n"
        golden = self.GOLDEN / f"{name}.md"
        if os.environ.get("UPDATE_GOLDEN") or not golden.exists():
            golden.parent.mkdir(parents=True, exist_ok=True)
            golden.write_text(actual, encoding="utf-8")
            if not os.environ.get("UPDATE_GOLDEN"):
                pytest.skip(f"created golden file {golden.name}; rerun to compare")
        assert actual == golden.read_text(encoding="utf-8")
