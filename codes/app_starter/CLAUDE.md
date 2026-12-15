# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

"Document Tools": a Python package (managed with `uv`, Python >=3.10) of document-conversion tools exposed to AI assistants through an MCP server built on `FastMCP` (`mcp[cli]==1.8.0`). Document conversion uses `markitdown`.

## Commands

```bash
uv venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
uv pip install -e .                    # install in development mode
uv run main.py                         # start the MCP server
uv run pytest                          # run all tests
uv run pytest tests/test_document.py::TestBinaryDocumentToMarkdown::test_binary_document_to_markdown_with_docx   # single test
```

No linter or formatter is configured.

## Architecture

- `main.py` creates the `FastMCP("docs")` server and registers each tool with `mcp.tool()(fn)`. A new tool is only exposed once it is imported and registered here.
- `tools/` holds the tool implementations, one module per area (`math.py`, `document.py`). Functions are plain Python and are tested directly, without the MCP layer.
- `tools/document.py` (`binary_document_to_markdown`) is not yet registered in `main.py`; only `add` from `tools/math.py` is.
- `tests/fixtures/` has sample `.docx` and `.pdf` files used by the document tests.

## Defining MCP Tools

Tools are defined as Python functions and registered with the MCP server:

```python
mcp.tool()(my_function)
```

Tool descriptions (the docstring) should:

- Begin with a one-line summary
- Provide a detailed explanation of functionality
- Explain when to use (and not use) the tool
- Include usage examples with expected input/output

Use `Field` from pydantic for parameter descriptions:

```python
from pydantic import Field

def my_tool(
    param1: str = Field(description="Detailed description of this parameter"),
    param2: int = Field(description="Explain what this parameter does")
) -> ReturnType:
    """Comprehensive docstring here"""
    # Implementation
```

Always apply appropriate types to function args.

`tools/math.py::add` is the reference example of this convention (summary, details, "When to use", doctest-style examples, `Field` descriptions).
