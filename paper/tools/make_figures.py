"""Evaluation figures for the paper, from paper/data/*.json. Vector PDF, one accent colour plus neutrals.

    .venv/bin/python paper/tools/make_figures.py      # writes paper/figures/fig-*.pdf

Identity never relies on colour alone: every series also has its own line style and marker, and is labelled directly.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parents[1]
DATA, OUT = HERE / "data", HERE / "figures"

ACCENT = "#6b2d84"   # Open Company Facts plum
INK = "#262626"
MID = "#5c5c5c"
SOFT = "#8a8a8a"
GRID = "#e3e3e3"
EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT",
       "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO"}

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Latin Modern Roman", "CMU Serif", "DejaVu Serif"], "mathtext.fontset": "cm",
    "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "axes.edgecolor": SOFT, "axes.linewidth": 0.6, "axes.labelcolor": INK, "xtick.color": MID, "ytick.color": MID,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5,
    "axes.axisbelow": True, "legend.frameon": False, "legend.fontsize": 7.5, "pdf.fonttype": 42,
    "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})


def load(name):
    return json.loads((DATA / name).read_text())


def coverage():
    m, r = load("measurements.json"), load("resources.json")
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.6, 2.35), gridspec_kw={"width_ratios": [1, 1.35], "wspace": 0.55})
    src = m["coverage"]["filings_by_source"]
    names = {"sec_edgar": "SEC EDGAR", "xbrl_org_esef": "ESEF (filings.xbrl.org)", "de_issuer_ir": "German issuer websites",
             "eu_issuer_ir": "other EU issuer websites"}
    items = sorted(src.items(), key=lambda kv: kv[1])
    y = range(len(items))
    a.barh(y, [v for _, v in items], color=[ACCENT if k != "sec_edgar" else MID for k, _ in items], height=0.55)
    a.set_xscale("log")
    a.set_yticks(list(y), [names.get(k, k) for k, _ in items])
    for i, (_, v) in enumerate(items):
        a.text(v * 1.25, i, f"{v:,}", va="center", fontsize=7, color=INK)
    a.set_xlim(1, 1e7)
    a.set_xlabel("filings (log scale)")
    a.set_title("(a) Filings by source", loc="left")
    a.grid(axis="y", visible=False)

    by = r["companies_with_values_by_country"]
    top = [(k, v) for k, v in by.items() if k != "unknown"][:12]
    if "DE" not in dict(top):
        top.append(("DE", by.get("DE", 0)))
    top = sorted(top, key=lambda kv: kv[1])
    y = range(len(top))
    b.barh(y, [v for _, v in top], color=[ACCENT if k in EEA else MID for k, _ in top], height=0.62)
    b.set_yticks(list(y), [k for k, _ in top])
    for i, (_, v) in enumerate(top):
        b.text(v + 60, i, f"{v:,}", va="center", fontsize=6.5, color=INK)
    b.set_xlim(0, max(v for _, v in top) * 1.18)
    b.set_xlabel("companies with standardised values")
    b.set_title("(b) Companies with values, by country (top 12 and DE)", loc="left")
    b.grid(axis="y", visible=False)
    b.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=ACCENT), plt.Rectangle((0, 0), 1, 1, color=MID)],
             labels=["EU/EEA (ESEF mandate)", "other"], loc="lower right")
    fig.savefig(OUT / "fig-coverage.pdf")


def claims():
    v1, v2 = load("claim_check_v1.json")["by_variant"], load("claim_check_v2.json")["by_variant"]
    rate = lambda d, k: 100 * d[k]["flagged"] / d[k]["n"]  # noqa: E731
    sizes = [("+0.5 %", 0.5), ("+2 %", 2), ("-5 %", 5), ("+10 %", 10)]
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.6, 2.3), gridspec_kw={"width_ratios": [1.35, 1], "wspace": 0.38})
    for d, lab, col, ls, mk in ((v1, "first version", MID, "--", "s"), (v2, "current version", ACCENT, "-", "o")):
        xs = [s for _, s in sizes]
        ys = [rate(d, k) for k, _ in sizes]
        a.plot(xs, ys, ls=ls, marker=mk, color=col, lw=1.6, ms=5, mec="white", mew=0.8)
        a.annotate(lab, (xs[-1], ys[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=7.5, color=col)
    a.set_xscale("log")
    a.set_xticks([0.5, 2, 5, 10], ["0.5 %", "2 %", "5 %", "10 %"])
    a.minorticks_off()
    a.set_xlim(0.38, 40)
    a.set_ylim(60, 101)
    a.set_xlabel("size of the change to the figure")
    a.set_ylabel("wrong figures caught (%)")
    a.set_title("(a) Detection by size of the error", loc="left")

    cats = [("correct\nfigure", "true"), ("unit slip\n(x10)", "x10 (unit slip)"), ("swapped\ndigits", "digits swapped")]
    for j, (d, col, mk, off) in enumerate(((v1, MID, "s", -0.12), (v2, ACCENT, "o", 0.12))):
        for i, (_, k) in enumerate(cats):
            val = rate(d, k)
            b.plot(i + off, val, marker=mk, color=col, ms=5.5, mec="white", mew=0.8, ls="none")
            b.text(i + off, val + (4 if k != "true" or j else 4), f"{val:.0f}", ha="center", fontsize=6.5, color=col)
    b.set_xticks(range(len(cats)), [c for c, _ in cats])
    b.set_xlim(-0.5, len(cats) - 0.5)
    b.set_ylim(-5, 112)
    b.set_ylabel("sentences flagged (%)")
    b.set_title("(b) Other errors; correct figures", loc="left")
    b.grid(axis="x", visible=False)
    fig.savefig(OUT / "fig-claims.pdf")


def retrieval():
    d = load("retrieval.json")
    ks = list(range(1, 11))
    style = {"hybrid": (ACCENT, "-", "o"), "vector": (MID, "--", "s"), "text": (SOFT, ":", "^")}
    names = {"hybrid": "hybrid", "vector": "vector", "text": "full text"}
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.3), sharey=True, gridspec_kw={"wspace": 0.12})
    for ax, form, title in ((axes[0], "question", "(a) Natural question"), (axes[1], "keywords", "(b) Keyword query")):
        ends = {}
        for mode in ("text", "vector", "hybrid"):
            ranks = d["ranks"][form][mode]
            ys = [100 * sum(1 for r in ranks if r and r <= k) / len(ranks) for k in ks]
            col, ls, mk = style[mode]
            ax.plot(ks, ys, color=col, ls=ls, marker=mk, ms=3.8, lw=1.6, mec="white", mew=0.6)
            ends[mode] = ys[-1]
        placed = []  # label positions, nudged apart by at least 4.5 percentage points
        for mode, y in sorted(ends.items(), key=lambda kv: kv[1]):
            if placed and y - placed[-1] < 4.5:
                y = placed[-1] + 4.5
            placed.append(y)
            ax.annotate(names[mode], (10, ends[mode]), xytext=(10.35, y), textcoords="data", va="center", fontsize=7.5,
                        color=ACCENT if mode == "hybrid" else INK)
        ax.set_xticks([1, 2, 4, 6, 8, 10])
        ax.set_xlim(0.7, 12.6)
        ax.set_xlabel("number of results read ($k$)")
        ax.set_title(title, loc="left")
    axes[0].set_ylabel("questions answered in top $k$ (%)")
    axes[0].set_ylim(0, 65)
    fig.savefig(OUT / "fig-retrieval.pdf")


def latency():
    lat = load("measurements.json")["latency"]
    rename = {"full-text search": "passage search (hybrid)"}  # the route's default mode is hybrid
    order = sorted(((rename.get(k, k), v) for k, v in lat.items()), key=lambda kv: kv[1]["p50_ms"])
    fig, ax = plt.subplots(figsize=(3.3, 1.95))
    for i, (_name, v) in enumerate(order):
        ax.plot([v["p50_ms"], v["p95_ms"]], [i, i], color=SOFT, lw=1.4, solid_capstyle="round")
        ax.plot(v["p50_ms"], i, "o", color=ACCENT, ms=5.5, mec="white", mew=0.8)
        ax.plot(v["p95_ms"], i, "|", color=MID, ms=7, mew=1.2)
        ax.text(v["p95_ms"] * 1.12, i, f'{v["p50_ms"]:.0f} ms', va="center", fontsize=6.8, color=INK)
    ax.set_yticks(range(len(order)), [n for n, _ in order])
    ax.set_xscale("log")
    ax.set_xticks([10, 30, 100, 300, 1000], ["10", "30", "100", "300", "1000"])
    ax.minorticks_off()
    ax.set_xlim(8, 1600)
    ax.set_xlabel("response time (ms, log scale)")
    ax.grid(axis="y", visible=False)
    ax.legend(handles=[plt.Line2D([], [], marker="o", color=ACCENT, ls="none", ms=5),
                       plt.Line2D([], [], marker="|", color=MID, ls="none", ms=7, mew=1.2)],
              labels=["median", "95th percentile"], loc="lower right", fontsize=6.8, handletextpad=0.2)
    fig.savefig(OUT / "fig-latency.pdf")


def sandbox():
    d = load("sandbox_check.json")
    vec = d["vectors"]
    names = {"inline-script": "inline script", "external-script": "external script", "image": "external image",
             "css-import": "stylesheet import", "form-submit": "form submission", "meta-refresh": "meta refresh",
             "top-navigation": "navigate the app page", "read-parent": "read the app page"}
    setups = [("control", "no\nprotection"), ("iframe", "frame\nsandbox only"), ("csp", "CSP\nonly"), ("both", "both layers\n(deployed)")]
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    for j, (key, _) in enumerate(setups):
        reached = set(d["setups"][key]["reached"])
        for i, v in enumerate(vec):
            if v in reached:
                ax.scatter(j, i, marker="o", s=46, color=MID, zorder=3)
            else:
                ax.scatter(j, i, marker="x", s=28, color=ACCENT, linewidths=1.3, zorder=3)
        ax.text(j, len(vec) - 0.25, f"{len(reached)}/{len(vec)}", ha="center", fontsize=7, color=INK)
    ax.set_yticks(range(len(vec)), [names[v] for v in vec])
    ax.set_xticks(range(len(setups)), [s for _, s in setups])
    ax.set_xlim(-0.5, len(setups) - 0.5)
    ax.set_ylim(-0.6, len(vec) + 0.2)
    ax.invert_yaxis()
    ax.grid(visible=False)
    ax.tick_params(axis="x", labelsize=6.8)
    ax.legend(handles=[plt.Line2D([], [], marker="o", color=MID, ls="none", ms=6),
                       plt.Line2D([], [], marker="x", color=ACCENT, ls="none", ms=6, mew=1.3)],
              labels=["request reached the outside server", "blocked"], loc="upper center", bbox_to_anchor=(0.45, -0.22),
              ncol=2, fontsize=6.8, handletextpad=0.2, columnspacing=0.8)
    fig.savefig(OUT / "fig-sandbox-result.pdf")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for f in (coverage, claims, retrieval, latency, sandbox):
        f()
        print("wrote", f.__name__)
