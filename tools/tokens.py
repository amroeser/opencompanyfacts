"""Design tokens: DTCG source -> CSS for the web app + flat hex files for the contrast check.

Source of truth: design/tokens.dtcg.json (W3C Design Tokens format, colours in OKLCH
with a hex fallback, as the DTCG colour spec allows).

    python3 tools/tokens.py            # generate
    python3 tools/tokens.py --migrate  # one-time: build tokens.dtcg.json from the old flat tokens.json

Writes:
  web/src/styles/tokens.css        CSS custom properties (light, dark via .dark class and system preference)
  design/tokens.json       flat hex, light  -> python3 contrast.py design/tokens.json
  design/tokens.dark.json  flat hex, dark   -> python3 contrast.py design/tokens.dark.json
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "design"
SRC = DESIGN / "tokens.dtcg.json"
CSS_OUT = ROOT / "web" / "src" / "styles" / "tokens.css"


# ── colour maths (sRGB <-> OKLCH, Björn Ottosson's OKLab) ──────────────────────
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def hex_to_oklch(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    r, g, b = (_lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    A = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    B = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    C = math.hypot(A, B)
    H = math.degrees(math.atan2(B, A)) % 360
    return round(L, 4), round(C, 4), round(H, 2) if C > 1e-4 else 0.0


def oklch_to_hex(L: float, C: float, H: float) -> str:
    A, B = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l_ = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m_ = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s_ = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    b = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return "#" + "".join(f"{round(max(0, min(1, _gam(x))) * 255):02x}" for x in (r, g, b))


def css_oklch(v: dict) -> str:
    L, C, H = v["components"]
    return f"oklch({L:.4f} {C:.4f} {H:.2f})"


# ── migrate (one-time) ─────────────────────────────────────────────────────────
def migrate() -> None:
    old = json.loads((DESIGN / "tokens.json").read_text())

    def colour_group(pal: dict) -> dict:
        out = {}
        for k, hx in pal.items():
            if k.startswith("_"):
                continue
            L, C, H = hex_to_oklch(hx)
            out[k] = {"$type": "color", "$value": {"colorSpace": "oklch", "components": [L, C, H], "hex": hx}}
        return out

    dt = {
        "$description": "Open Company Facts design tokens (W3C DTCG format). Role names are stable; values are our own. "
                        "Edit here, then run python3 tools/tokens.py. Change values, never role names.",
        "color": {"light": colour_group(old["color"]), "dark": colour_group(old["color_dark"])},
        "contrastPairs": {"$description": "checked by contrast.py; third item 'ui' = 3:1 rule", "$value": old["pairs"]},
        "font": {
            "sans": {"$type": "fontFamily", "$value": ["IBM Plex Sans Variable", "IBM Plex Sans", "system-ui", "sans-serif"]},
            "mono": {"$type": "fontFamily", "$value": ["IBM Plex Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"]},
        },
        "type": {k: {"$type": "typography", "$value": {"fontSize": {"value": v["size"], "unit": "px"},
                                                      "lineHeight": v["line"] / v["size"], "fontWeight": v["weight"]}}
                 for k, v in old["type"].items()},
        "radius": {k: {"$type": "dimension", "$value": {"value": v, "unit": "px"}} for k, v in old["radius"].items()},
        "shadow": {k: {"$type": "shadow", "$value": v} for k, v in old["shadow"].items()},
        "duration": {"fast": {"$type": "duration", "$value": {"value": 120, "unit": "ms"}},
                     "base": {"$type": "duration", "$value": {"value": 200, "unit": "ms"}}},
        "easing": {"standard": {"$type": "cubicBezier", "$value": [0.2, 0.8, 0.2, 1]}},
        "layout": {k: {"$type": "dimension", "$value": {"value": v, "unit": "px"}}
                   for k, v in old["layout"].items() if isinstance(v, int)},
    }
    SRC.write_text(json.dumps(dt, indent=2) + "\n")
    print(f"wrote {SRC.relative_to(ROOT)}")


# ── generate ───────────────────────────────────────────────────────────────────
def generate() -> None:
    dt = json.loads(SRC.read_text())
    light, dark = dt["color"]["light"], dt["color"]["dark"]

    # keep hex in sync with OKLCH (OKLCH is authoritative)
    for pal in (light, dark):
        for tok in pal.values():
            tok["$value"]["hex"] = oklch_to_hex(*tok["$value"]["components"])

    def block(pal: dict, indent: str = "  ") -> str:
        return "\n".join(f"{indent}--of-{k}: {css_oklch(t['$value'])};" for k, t in pal.items())

    px = lambda d: f"{d['$value']['value'] / 16:.4g}rem"  # noqa: E731
    type_vars = "\n".join(
        f"  --text-{k}: {px({'$value': t['$value']['fontSize']})};\n"
        f"  --text-{k}--line-height: {t['$value']['lineHeight']:.4g};\n"
        f"  --text-{k}--font-weight: {t['$value']['fontWeight']};"
        for k, t in dt["type"].items()
    )
    fonts = {k: ", ".join(f'"{f}"' if " " in f else f for f in v["$value"]) for k, v in dt["font"].items()}
    radius = "\n".join(f"  --of-radius-{k}: {v['$value']['value']}px;" for k, v in dt["radius"].items())
    shadows = "\n".join(f"  --of-shadow-{k}: {v['$value']};" for k, v in dt["shadow"].items())
    lay = "\n".join(f"  --of-layout-{k}: {v['$value']['value']}px;" for k, v in dt["layout"].items())
    ease = ", ".join(str(x) for x in dt["easing"]["standard"]["$value"])

    css = f"""/* generated by tools/tokens.py from design/tokens.dtcg.json; do not edit by hand */
:root {{
  color-scheme: light;
{block(light)}
  --of-font-sans: {fonts['sans']};
  --of-font-mono: {fonts['mono']};
{radius}
{shadows}
{lay}
  --of-duration-fast: {dt['duration']['fast']['$value']['value']}ms;
  --of-duration-base: {dt['duration']['base']['$value']['value']}ms;
  --of-ease: cubic-bezier({ease});
}}
@media (prefers-color-scheme: dark) {{
  :root:not(.light) {{
    color-scheme: dark;
{block(dark, '    ')}
  }}
}}
:root.dark {{
  color-scheme: dark;
{block(dark)}
}}

/* type scale for Tailwind v4 (@theme reads these names) */
@theme {{
{type_vars}
}}
"""
    CSS_OUT.parent.mkdir(parents=True, exist_ok=True)
    CSS_OUT.write_text(css)

    pairs = dt["contrastPairs"]["$value"]
    for name, pal in (("tokens.json", light), ("tokens.dark.json", dark)):
        flat = {"_about": "generated by tools/tokens.py for contrast.py; edit tokens.dtcg.json instead",
                "color": {k: t["$value"]["hex"] for k, t in pal.items()}, "pairs": pairs}
        (DESIGN / name).write_text(json.dumps(flat, indent=2) + "\n")
    SRC.write_text(json.dumps(dt, indent=2) + "\n")
    print(f"wrote {CSS_OUT.relative_to(ROOT)}, design/tokens.json, tokens.dark.json")


if __name__ == "__main__":
    migrate() if "--migrate" in sys.argv else generate()
