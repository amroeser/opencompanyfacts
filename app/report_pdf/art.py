"""Own abstract artwork (SVG) for pages without a suitable picture. Drawn from a seed: the same company gets the same art."""
from __future__ import annotations

import hashlib
import math

PALETTES = [("#0f2f38", "#1b5e6b", "#c0612f", "#e8c9a4"), ("#17223b", "#31507a", "#b98b3e", "#e6dcc6"), ("#1d2a24", "#3f6b58", "#b5562f", "#e9dcc4")]


def art(seed: str, n: int = 0) -> str:
    b = hashlib.sha256(f"{seed}:{n}".encode()).digest()
    dark, mid, warm, light = PALETTES[b[0] % len(PALETTES)]
    w, h = 1240, 1754
    out = [f'<defs><linearGradient id="g{n}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{mid}"/><stop offset="1" stop-color="{dark}"/></linearGradient></defs>'
           f'<rect width="{w}" height="{h}" fill="url(#g{n})"/>']
    cx, cy, r = w * (0.3 + b[1] / 640), h * (0.22 + b[2] / 1200), 120 + b[3] * 0.6
    out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r:.0f}" fill="{warm}" opacity=".9"/>')
    for k in range(14):
        base = h * (0.36 + k * 0.048)
        amp, f, ph = 30 + b[4 + k % 20] * 0.35, 1.1 + b[(5 + k) % 32] / 160, b[(9 + k) % 32] / 40
        pts = [(x, base + amp * math.sin(f * x / w * 2 * math.pi + ph) + amp * .4 * math.sin(2.3 * x / w * 2 * math.pi + ph * 2)) for x in range(0, w + 1, 31)]
        d = f"M0,{h} " + " ".join(f"L{x:.0f},{y:.0f}" for x, y in pts) + f" L{w},{h} Z"
        out.append(f'<path d="{d}" fill="{dark if k % 3 else mid}" opacity="{0.16 + k * 0.045:.2f}"/>')
        out.append(f'<polyline points="{" ".join(f"{x:.0f},{y:.0f}" for x, y in pts)}" fill="none" stroke="{light}" stroke-width="1.2" opacity="{0.35 - k * 0.02:.2f}"/>')
    return f'<svg class="art" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{"".join(out)}</svg>'
