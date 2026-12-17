"""Render an offline dashboard from a reviewed analyze.py report."""
import argparse
import base64
import json
from decimal import Decimal
from pathlib import Path


def render(report, title, logo=None):
    mode = report["mode"]
    if mode not in {"trend", "rank", "stats", "variance"}:
        raise ValueError("未知分析模式")
    if not title.strip() or len(title) > 22:
        raise ValueError("请提供 1–22 字的看板标题")
    fields = {
        "trend": ("value", "mom_delta", "mom_pct", "ma3", "cumulative"),
        "rank": ("value", "rank", "share_pct", "cumulative_pct"),
        "stats": ("value", "outlier"),
        "variance": ("delta", "base", "current", "change_pct")
    }[mode]
    data = {k: report[k] for k in ("title", "unit", "mode", "source", "grain", "dimension")}
    data["metric"] = report.get("display_name") or report["measure"]
    if mode == "variance":
        data["periods"] = report["periods"]
    rows = []
    for row in report["rows"]:
        item = {"label": str(row["label"])}
        for f in fields:
            v = row.get(f)
            if v is not None and f != "outlier":
                number = Decimal(str(v))
                if not number.is_finite() or abs(number) > 9007199254740991:
                    raise ValueError("数值不适合浏览器展示，请核对单位或使用精确表格")
            item[f] = v
        rows.append(item)
    if len(rows) < 2 or len({r["label"] for r in rows}) != len(rows):
        raise ValueError("看板需要至少两项且标签唯一")
    if not any(r[fields[0]] is not None for r in rows):
        raise ValueError("无可展示数值")
    data["rows"] = rows
    data["heading"] = title
    if logo:
        image = Path(logo).read_bytes()
        if not image.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("请使用 PNG 联名标识")
        data["logo"] = "data:image/png;base64," + base64.b64encode(image).decode()
    template = Path(__file__).resolve().parents[1] / "assets" / "dashboard.html"
    payload = json.dumps(data, ensure_ascii=False, default=str, allow_nan=False).replace("<", "\\u003c")
    return template.read_text(encoding="utf8").replace("__REPORT__", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title", default="企业经营分析驾驶舱")
    parser.add_argument("--logo")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html":
        parser.error("输出文件须为 .html")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    args.output.write_text(render(report, args.title, args.logo), encoding="utf8")
