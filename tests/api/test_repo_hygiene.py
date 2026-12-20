"""The repository carries nothing about the machines it runs on and no personal contact data.

Every tracked text file is checked for markers of private infrastructure (home-network addresses, host names, device
words, home directories) and for e-mail addresses outside example domains; the CI fixture for any e-mail address at
all (tools/make_fixture.py removes them). No database needed.
"""
from __future__ import annotations

import gzip
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
FIXTURE = ROOT / "tests" / "fixtures" / "opencompanyfacts-fixture.sql.gz"
SKIP_DIRS = {".git", "node_modules", ".venv", "data", "__pycache__", ".ruff_cache", ".pytest_cache", ".claude", "dist",
             "build", ".output", ".tanstack", "test-results", "playwright-report", "sbom", "backups"}
SKIP_FILES = {"web/package-lock.json"}
# 192.168.0.x is kept for examples; every other home-network address is a real one
PRIVATE = re.compile(r"\b192\.168\.(?!0\.)\d{1,3}\.\d{1,3}\b|\bNAS\b|\bUGREEN\b|\.dedomain\b|\bi[3579]-\d{4,5}[A-Z]*\b"
                     r"|(?<![\w.-])/home/[a-z]|\b[A-Z]:\\{1,2}Users\\")
EMAIL = re.compile(r"(?<![:/\w.+-])[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
ALLOWED_DOMAIN = re.compile(r"(^|\.)(example\.(org|com|net)|example|invalid|localhost)$|\.(png|jpe?g|svg|webp)$")


def _files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        names = [n for n in out.decode().split("\0") if n]
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                 if p.is_file() and not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)]
    files = []
    for n in names:
        p = ROOT / n
        if n.replace("\\", "/") in SKIP_FILES or not p.is_file() or p.resolve() == SELF:
            continue
        files.append(p)
    return files


def _text(p: Path) -> str | None:
    data = p.read_bytes()
    if b"\0" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def test_no_private_infrastructure_or_contact_data():
    hits = []
    for p in _files():
        s = _text(p)
        if s is None:
            continue
        for i, line in enumerate(s.splitlines(), 1):
            if PRIVATE.search(line):
                hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
            for m in EMAIL.finditer(line):
                if not ALLOWED_DOMAIN.search(m.group(1).lower()):
                    hits.append(f"{p.relative_to(ROOT)}:{i}: e-mail {m.group(0)}")
    assert not hits, "private details in the repository:\n" + "\n".join(hits[:50])


def test_fixture_has_no_email_addresses():
    if not FIXTURE.exists():
        return
    found = re.findall(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
                       gzip.decompress(FIXTURE.read_bytes()))
    assert not found, f"e-mail addresses in the fixture (run tools/make_fixture.py --scrub): {sorted(set(found))[:10]}"


def test_fixture_text_only_from_public_domain_filings():
    """Report prose is the issuer's copyright: the fixture carries text chunks of SEC EDGAR filings only."""
    if not FIXTURE.exists():
        return
    import sys
    sys.path.insert(0, str(ROOT))
    from tools.make_fixture import restrict_text
    dump = gzip.decompress(FIXTURE.read_bytes())
    assert restrict_text(dump) == dump, "text of non-SEC filings in the fixture (run tools/make_fixture.py --scrub)"
