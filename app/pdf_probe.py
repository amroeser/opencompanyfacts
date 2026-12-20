"""The first pages of a PDF as text, in a process of its own: python -m app.pdf_probe < report.pdf

app.discover_reports runs this per candidate PDF with a hard time limit and kills it when the limit is reached.
pdfminer can spend hours on one malformed or deeply nested PDF (XObjects that draw XObjects, huge object streams);
a thread cannot be stopped, a process can. Prints {"pages": n, "text": "..."} or {"error": "ExceptionName"}.
"""
from __future__ import annotations

import io
import json
import sys

MEMORY_LIMIT = 3 * 1024 ** 3  # address space of the child: a PDF that would need more is "unreadable"


def head(body: bytes, pages: int = 5) -> tuple[int, str]:
    """(page count, metadata title + text of the first pages)."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(body)) as pdf:
        n = len(pdf.pages)
        title = str((pdf.metadata or {}).get("Title") or "")  # covers set in images still carry a title
        return n, " ".join([title] + [(pdf.pages[i].extract_text() or "") for i in range(min(pages, n))])


def main() -> int:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except (ImportError, ValueError, OSError):
        pass
    body = sys.stdin.buffer.read()
    try:
        n, text = head(body)
        out = {"pages": n, "text": text}
    except Exception as e:  # noqa: BLE001 - every failure is a reason, not a crash
        out = {"error": e.__class__.__name__}
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
