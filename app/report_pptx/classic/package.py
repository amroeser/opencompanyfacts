"""Save so that the same input gives the same bytes: fixed times in the zip and in the workbooks inside the charts."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

STAMP = (2000, 1, 1, 0, 0, 0)


def _rezip(data: bytes, when: str) -> bytes:
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in src.namelist():
            blob = src.read(name)
            if name.endswith(".xlsx"):
                blob = _rezip(blob, when)
            elif name == "docProps/core.xml":
                blob = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*", lambda m: m.group(1) + when.encode(), blob)
            elif name.endswith((".jpg", ".jpeg", ".png")):
                z.writestr(zipfile.ZipInfo(name, STAMP), blob, zipfile.ZIP_STORED)
                continue
            z.writestr(zipfile.ZipInfo(name, STAMP), blob, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def save(prs, path: Path, day: str) -> int:
    buf = io.BytesIO()
    prs.save(buf)
    data = _rezip(buf.getvalue(), f"{day}T00:00:00Z")
    path.write_bytes(data)
    return len(data)
