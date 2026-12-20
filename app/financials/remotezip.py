"""Read selected members of a remote ZIP (ESEF report package) with HTTP Range requests.

ESEF packages are 5–60 MB, mostly images inside the XHTML. The linkbases we need are a few hundred KB,
so we read the central directory from the end of the file and fetch only the members we want.
Falls back to a full download if the server ignores Range.
"""
import struct
import time
import zlib

import httpx

UA = "opencompanyfacts/0.1 (open-source research project)"
_client = httpx.Client(headers={"User-Agent": UA}, timeout=120, follow_redirects=True)
_last = [0.0]
SPAN_LIMIT = 24 * 1024 * 1024  # largest single Range request for package members


def _get(url: str, headers: dict | None = None) -> httpx.Response:
    """Polite GET: >= 2 s between requests, exponential backoff on network errors, 429 and 5xx."""
    for attempt in range(6):
        wait = 2.0 - (time.time() - _last[0])
        if attempt:
            wait = max(wait, 2.0 * 2 ** attempt)
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _client.get(url, headers=headers or {})
        except httpx.TransportError:
            continue
        if r.status_code == 429 or r.status_code >= 500:
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"giving up on {url}")


def get_json(url: str) -> dict:
    return _get(url).json()


def _range(url: str, start: int, end: int) -> bytes:
    r = _get(url, {"Range": f"bytes={start}-{end}"})
    if r.status_code != 206:
        raise ValueError("range not supported")
    return r.content


def fetch_members(url: str, want) -> dict[str, bytes]:
    """Return {member_name: bytes} for members where want(name) is true."""
    head = _get(url, {"Range": "bytes=0-0"})
    total = int(head.headers.get("Content-Range", "/0").split("/")[-1] or 0)
    if head.status_code != 206 or not total:
        return _full(url, want)
    tail_len = min(total, 128 * 1024)
    tail = _range(url, total - tail_len, total - 1)
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        return _full(url, want)
    _, _, _, _, n_entries, cd_size, cd_offset, _ = struct.unpack("<IHHHHIIH", tail[eocd: eocd + 22])
    if cd_offset == 0xFFFFFFFF or n_entries == 0xFFFF:  # zip64: rare for ESEF, use the simple path
        return _full(url, want)
    cd_start_in_tail = cd_offset - (total - tail_len)
    cd = tail[cd_start_in_tail: cd_start_in_tail + cd_size] if cd_start_in_tail >= 0 else _range(url, cd_offset, cd_offset + cd_size - 1)
    entries, p = [], 0
    while p + 46 <= len(cd) and cd[p: p + 4] == b"PK\x01\x02":
        (_, _, _, _, method, _, _, _, csize, usize, nlen, xlen, clen, _, _, _, lho) = struct.unpack("<IHHHHHHIIIHHHHHII", cd[p: p + 46])
        name = cd[p + 46: p + 46 + nlen].decode("utf-8", "replace")
        entries.append((name, method, csize, usize, lho))
        p += 46 + nlen + xlen + clen
    out = {}
    wanted = [e for e in entries if want(e[0]) and e[3] <= 50 * 1024 * 1024]
    # One Range request for all wanted members when they lie close together (taxonomy files usually do):
    # local header (30 bytes + name + extra, extra <= 1 KiB margin) + compressed data. Otherwise one request per member.
    span = None
    if wanted:
        lo, hi = min(e[4] for e in wanted), max(e[4] + 30 + 1024 + e[2] for e in wanted)
        if hi - lo <= SPAN_LIMIT:
            span = (lo, _range(url, lo, min(hi, total) - 1))
    for name, method, csize, _usize, lho in wanted:
        if span is not None:
            base = lho - span[0]
            hdr = span[1][base: base + 30]
        else:
            blob = _range(url, lho, lho + 30 + 1024 + csize - 1)
            base, span_blob = 0, blob
            hdr = blob[:30]
        nlen, xlen = struct.unpack("<HH", hdr[26:30])
        buf = span[1] if span is not None else span_blob
        start = base + 30 + nlen + xlen
        raw = buf[start: start + csize] if csize else b""
        if len(raw) < csize:  # extra field larger than the margin: fetch the data exactly
            abs_start = (span[0] if span is not None else lho) + start
            raw = _range(url, abs_start, abs_start + csize - 1)
        if method == 0:
            out[name] = raw
        elif method == 8:
            out[name] = zlib.decompress(raw, -15)
    return out


def _full(url: str, want) -> dict[str, bytes]:
    import io
    import zipfile

    data = _get(url).content
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {i.filename: z.read(i) for i in z.infolist() if want(i.filename) and i.file_size < 50 * 1024 * 1024}
