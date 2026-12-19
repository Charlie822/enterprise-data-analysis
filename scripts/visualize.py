"""Render the analyzed table as a Chinese PNG without recalculating metrics."""
import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager


def draw(report, output, report_unit=None):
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
    if report_unit:
        if not line:
            sys.exit("报告趋势插图需要月度趋势结果")
        if report_unit != report["unit"]:
            if (report["unit"], report_unit) != ("元", "万元"):
                sys.exit("报告插图仅支持原单位或元转万元")
            values = [v / 10000 if v is not None else None for v in values]
        fig, ax = plt.subplots(figsize=(14.4 / 2.54, 5.85 / 2.54), layout="constrained")
        ax.tick_params(length=0, colors="#425f79", pad=6, labelsize=9.5)
    else:
        fig, ax = plt.subplots(figsize=(10, 5 if line else min(24, 2 + .48 * len(rows))),
                               layout="constrained")
        ax.set_title(report["title"], loc="left", fontsize=17, weight="bold", pad=18, color="#17324d")
    axis = report.get("display_name", report["measure"]) + "（" + report["unit"] + "）"
    if line:
        x = range(len(rows))
        if report_unit:
            ax.plot(x, values, color="#2260a5", marker="o", ms=4, mec="white", lw=1.8)
            ax.fill_between(x, [float("nan") if v is None else v for v in values], color="#ebf4fc")
            if all(v is not None for v in values[-2:]):
                ax.plot(x[-2:], values[-2:], color="#007b74", marker="o", ms=5.5, mec="white", lw=2.2)
            ax.margins(x=.06, y=.18)
            same_year = len({s[:4] for s in labels}) == 1 and all(
                len(s) == 7 and s[4] == "-" and s[5:].isdigit() for s in labels)
            limit = 11 if same_year else 5
            ticks = list(x[::(len(rows) + limit - 1) // limit])
            ax.set_xticks(ticks, [str(int(labels[i][5:])) + "月" if same_year else labels[i] for i in ticks])
            if len(rows) <= 12:
                for i in sorted({0, len(rows)-2, len(rows)-1}):
                    if values[i] is not None:
                        ax.annotate(f"{values[i]:,.8f}".rstrip("0").rstrip("."), (i, values[i]),
                                    xytext=(0, 7), textcoords="offset points", ha="center",
                                    fontsize=10, weight="bold", color="#006c68" if i else "#184271")
        else:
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
    if not report_unit:
        fig.supxlabel("来源  " + report["source"], fontsize=9, color="#53697c", ha="left", x=.02)
    fig.savefig(output, dpi=250 if report_unit else 150, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report-unit", help="Word 趋势插图，单位和来源由报告正文标明")
    args = parser.parse_args()
    draw(json.loads(args.source.read_text(encoding="utf-8-sig")), args.output, args.report_unit)
