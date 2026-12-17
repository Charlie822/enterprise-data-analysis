"""Render the analyzed table as a Chinese PNG without recalculating metrics."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


def draw(report, output):
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    preferred = ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "Source Han Sans SC",
                 "Noto Sans CJK JP", "WenQuanYi Zen Hei", "SimSun")
    font = next((name for name in preferred if name in fonts), None)
    if not font:
        sys.exit("请配置中文字体，暂用结果表")
    plt.rcParams.update({"font.family": font, "axes.unicode_minus": False,
                         "text.parse_math": False, "font.size": 11})
    rows = report["rows"]
    if len(rows) < 2:
        sys.exit("单值请直接展示")
    labels = [r["label"] for r in rows]
    field = "delta" if report["mode"] == "variance" else "value"
    values = [None if r[field] is None else float(r[field]) for r in rows]
    line = report["mode"] == "trend"
    fig, ax = plt.subplots(figsize=(10, 5 if line else min(24, 2 + .48 * len(rows))),
                           layout="constrained")
    ax.set_title(report["title"], loc="left", fontsize=17, weight="bold", pad=18, color="#17324d")
    axis = report.get("display_name", report["measure"]) + "（" + report["unit"] + "）"
    if line:
        ax.plot(range(len(rows)), values, color="#087e83", marker="o", linewidth=2.4)
        ticks = list(range(0, len(rows), max(1, (len(rows) + 11) // 12)))
        ax.set_xticks(ticks, [labels[i] for i in ticks], rotation=30, ha="right")
        ax.set_ylabel(axis)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda n, _: f"{n:,.8f}".rstrip("0").rstrip(".")))
        if report["missing"]:
            ax.set_xlabel("断点表示缺少数据")
    else:
        if field == "delta":
            axis += " · 本期减基期"
            ax.axvline(0, color="#718096", linewidth=.9)
        bars = ax.barh(range(len(rows)), values, color=["#087e83" if n >= 0 else "#cb6343" for n in values], height=.6)
        ax.set_yticks(range(len(rows)), labels)
        ax.invert_yaxis()
        ax.bar_label(bars, labels=[str(r[field]) for r in rows], padding=5)
        ax.margins(x=.2)
        ax.set_xlabel(axis)
    ax.set_axisbelow(True)
    ax.grid(axis="y" if line else "x", color="#dde6ec")
    ax.spines[:].set_visible(False)
    fig.supxlabel("来源  " + report["source"], fontsize=9, color="#53697c", ha="left", x=.02)
    fig.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    draw(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")), sys.argv[2])

