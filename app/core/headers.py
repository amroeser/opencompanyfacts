"""Header values built from request paths, slugs or file names: always ASCII.

HTTP header values are Latin-1 at most (Starlette encodes them so); a path parameter such as "Łódź" or a file name
with a non-Latin character made the response fail with a 500. URLs in headers are percent-encoded (RFC 3986: UTF-8,
then %XX), file names get an ASCII fallback plus the RFC 6266 / RFC 8187 filename* form.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from app.core.translit import ascii_fold

# characters RFC 3986 allows unencoded in a path (pchar and "/"), and "?", "#", "%" (already encoded)
_URL_SAFE = "/:@!$&'()*+,;=-._~?#%"


def url(u: str) -> str:
    """u with everything outside RFC 3986's allowed characters percent-encoded (UTF-8); existing %XX stay."""
    return quote(u, safe=_URL_SAFE)


def path_param(v: str) -> str:
    """One path segment value, fully encoded ("/" too)."""
    return quote(str(v), safe="-._~!$&'()*+,;=:@")


def content_disposition(filename: str, kind: str = "attachment") -> str:
    """attachment; filename="<ASCII fallback>"; filename*=UTF-8''<encoded> (RFC 6266)."""
    ascii_name = ascii_fold(filename).replace('"', "")
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]+', "_", ascii_name).strip() or "download"
    if ascii_name == filename:
        return f'{kind}; filename="{filename}"'
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"
