"""Render an offline dashboard from a reviewed analyze.py report."""
import argparse
import base64
import json
from decimal import Decimal
from pathlib import Path


def prepare_detail(detail, data, *, count_rows):
    fields = detail["fields"]
    key, group, value = detail["key"], data["dimension"], detail["value"]
    period = detail.get("period") if data["mode"] == "variance" else None
    required = [key, group, value] + ([period] if data["mode"] == "variance" else [])
    if (not isinstance(fields, list) or not all(isinstance(f, str) and f.strip() for f in fields)
            or len(set(fields)) != len(fields) or not set(required) <= set(fields)
            or value in (group, key, period)):
        raise ValueError("核对获准列、唯一键、维度、数值及期间字段")
    rows = detail["rows"]
    if detail.get("complete") is not True or detail.get("total_rows") != len(rows):
        raise ValueError("明细完整性未确认或记录数不符")
    periods = data.get("periods", [None])
    measures = ["base", "current"] if period else ["value"]
    expected = {(r["label"], month): Decimal(str(r[f])) for r in data["rows"]
                for month, f in zip(periods, measures) if r[f] is not None}
    seen, totals, records = set(), {}, []
    for row in rows:
        if any(not isinstance(row.get(f), (str, int, Decimal)) or isinstance(row[f], bool)
               or not str(row[f]).strip() for f in required):
            raise ValueError("关键字段缺失或类型错误")
        identifier = str(row[key])
        if identifier in seen:
            raise ValueError("明细唯一键重复")
        seen.add(identifier)
        bucket = (str(row[group]), str(row[period]) if period else None)
        amount = Decimal(str(row[value]))
        if not amount.is_finite() or bucket not in expected:
            raise ValueError("明细数值无效或超出报表范围")
        if count_rows and amount != 1:
            raise ValueError("逐行计数时每条明细的计数必须为 1")
        totals[bucket] = totals.get(bucket, 0) + amount
        if any(isinstance(row.get(f), (list, dict)) for f in fields):
            raise ValueError("交付列仅允许标量")
        records.append([str(row[f]) if row.get(f) is not None else "" for f in fields])
    if totals != expected:
        raise ValueError("明细与报告分组金额或期间不一致")
    return dict(fields=fields, records=records, value=value, period=period)


def render(report, title, logo=None, detail=None, config=None):
    mode = report["mode"]
    if mode not in {"trend", "rank", "stats", "variance"}:
        raise ValueError("未知分析模式")
    if not title.strip() or len(title) > 22:
        raise ValueError("请提供 1–22 字的看板标题")
    fields = {
        "trend": ("value",),
        "rank": ("value",),
        "stats": ("value",),
        "variance": ("delta", "base", "current")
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
            if v is not None:
                number = Decimal(str(v))
                if not number.is_finite() or abs(number) > 9007199254740991:
                    raise ValueError("数值不适合浏览器展示，请核对单位或使用精确表格")
            item[f] = v
        rows.append(item)
    if len({r["label"] for r in rows}) != len(rows):
        raise ValueError("分组标签须唯一")
    data["additive"] = report.get("additive", mode == "variance" or "total" in report or
                                  any("cumulative" in r for r in report["rows"]))
    if mode == "variance" and any(Decimal(str(r["current"])) - Decimal(str(r["base"]))
                                  != Decimal(str(r["delta"])) for r in rows):
        raise ValueError("两期差额不一致")
    data["rows"] = rows
    config = config or {}
    defaults = {"trend": ["line", "change", "rank", "table"],
                "rank": ["bar", "donut", "rank", "table"],
                "variance": ["change", "rank", "table"], "stats": ["bar", "rank", "table"]}
    if "panels" not in config and not config.get("wide"):
        if len(rows) <= 1:
            defaults[mode] = ["table"]
        elif mode == "rank" and (len(rows) > 8 or not data["additive"]):
            defaults[mode] = ["rank", "table"]
        elif mode == "trend":
            from analyze import month_id

            months = {month_id(r["label"]) for r in rows if r["value"] is not None}
            if not any(m - 1 in months for m in months):
                defaults[mode] = ["line", "table"]
    panels = config.get("panels", defaults[mode])
    theme = config.get("theme", "dark")
    if (theme not in ("dark", "light") or not isinstance(panels, list) or not panels
            or not set(panels) <= {"line", "bar", "donut", "change", "table", "rank", "structure"}
            or ("change" in panels and mode not in ("variance", "trend"))):
        raise ValueError("核对主题、图表类型与分析模式")
    wide = config.get("wide", [])
    if not isinstance(wide, list) or not set(wide) <= set(panels):
        raise ValueError("通栏组件必须已列在 panels 中")
    layout = config.get("layout", "auto")
    if layout == "auto":
        layout = "overview"
        if not wide and "panels" not in config and len(rows) > 1:
            layout = {"trend": "trend", "rank": "rank"}.get(mode, "overview")
    if (layout not in ("overview", "trend", "rank")
            or (layout == "trend" and (mode != "trend" or "line" not in panels))
            or (layout == "rank" and "rank" not in panels)
            or (wide and layout != "overview")):
        raise ValueError("核对布局及其主图，通栏配置仅用于综合布局")
    data.update(theme=theme, panels=panels, wide=wide, layout=layout)
    allowed = {data["dimension"]}
    if detail is not None:
        if data["additive"] is not True:
            raise ValueError("明细再汇总需要可加指标")
        if not report.get("scope_hash") or detail.get("scope_hash") != report["scope_hash"]:
            raise ValueError("报告与明细须有相同的已核验查询范围")
        if detail.get("unit") != report["unit"]:
            raise ValueError("明细单位与报告不匹配")
        if "fields" in config:
            subset = config["fields"]
            if not isinstance(subset, list) or any(f not in detail["fields"] for f in subset):
                raise ValueError("配置不得扩大明细可交付字段")
            detail = dict(detail, fields=subset)
        info = data["detail"] = prepare_detail(detail, data, count_rows=report["measure"] == "*")
        allowed.update(set(info["fields"]) - {info["value"], info["period"]})
    filters = config.get("filters", [data["dimension"]])
    if not isinstance(filters, list) or not set(filters) <= allowed:
        raise ValueError("筛选字段须来自已交付维度")
    data["filters"] = list(dict.fromkeys([data["dimension"], *filters]))
    if "structure" in panels:
        if detail is None or mode == "variance" or config.get("structure") not in allowed:
            raise ValueError("构成图需要同一期间口径的明细维度")
        data["structure"] = config["structure"]
        if data["structure"] not in data["filters"]:
            data["filters"].append(data["structure"])

    # Use exact integer minor units for browser aggregation.
    values = [Decimal(str(r[f])) for r in rows for f in
              (["base", "current"] if mode == "variance" else ["value"]) if r[f] is not None]
    if detail is not None:
        index = info["fields"].index(info["value"])
        values.extend(Decimal(r[index]) for r in info["records"])
    digits = max([0] + [-v.as_tuple().exponent for v in values])
    if digits > 15 or sum(map(abs, values)) * 10**digits > 2**53 - 1:
        raise ValueError("请调整展示单位或精度后再生成看板")
    data["digits"] = digits
    for r in rows:
        for f in (["base", "current"] if mode == "variance" else ["value"]):
            if r[f] is not None:
                r[f] = int(Decimal(str(r[f])) * 10**digits)
    if detail is not None:
        for r in info["records"]:
            r[index] = int(Decimal(r[index]) * 10**digits)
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
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--detail", type=Path)
    inputs.add_argument("--response", type=Path, help="受控明细响应，首个位置参数改为分析任务")
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html":
        parser.error("输出文件须为 .html")
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal) if path else None

    config = read(args.config) or {}
    if args.response:
        from analyze import analyze, load_task, month_bounds, month_id, period_label

        task = load_task(args.report, args.response)
        keys = task.get("source_key")
        if (task.get("source_agg") != "detail" or not isinstance(keys, list) or len(keys) != 1
                or not isinstance(keys[0], str) or not keys[0].strip()
                or task.get("mode") not in {"trend", "rank", "stats", "variance"}
                or "analyses" in task or not config.get("fields")):
            parser.error("请指定单个明细分析任务、业务唯一键及获准展示的 fields")
        report = analyze(task)
        result = task["result"]
        fields = config["fields"]
        if (not isinstance(fields, list)
                or any(not isinstance(f, str) or not f.strip() for f in fields)
                or len(set(fields)) != len(fields)):
            parser.error("fields 须为无重复的非空字段名数组")
        if any(result["columns"].count(f) != 1 for f in fields):
            parser.error("展示字段须在原始明细中存在且唯一")
        records = result["rows"]
        period = task["dimension"] if report["mode"] == "trend" else task.get("period_field")
        if report["mode"] in {"trend", "rank", "stats"} and "report_range" in task:
            _, _, first, last = month_bounds(task)
            records = [row for row in records
                       if first <= month_id(period_label(row[period], task)) <= last]
        elif report["mode"] == "variance" and period:
            pair = task.get("compare_months", task["range"])
            records = [row for row in records if period_label(row[period], task) in pair]
        # Preserve the authorized day column for drill-down while using months for chart joins.
        if (report["mode"] in {"trend", "variance"} and period in fields
                and any(period_label(row[period], task) != row[period] for row in records)):
            month_field = period + "（年月）"
            if month_field in result["columns"]:
                parser.error("派生年月列与原始列重名")
            records = [{**row, month_field: period_label(row[period], task)} for row in records]
            fields = [*fields, month_field]
            if report["mode"] == "trend":
                report["dimension"] = month_field
            else:
                period = month_field
        measure = task["measure"]
        if measure == "*":
            measure = "记录数"
            if measure in result["columns"] or measure in fields:
                parser.error("记录数与原始列重名")
            records = [dict(row, 记录数=1) for row in records]
            fields = [*fields, measure]
        # Direct rendering takes both views from the same verified response.
        report.setdefault("scope_hash", task["result_sha256"])
        config["fields"] = fields
        detail = dict(complete=True, total_rows=len(records), fields=fields,
                      scope_hash=report["scope_hash"], unit=report["unit"],
                      key=keys[0], value=measure, rows=records,
                      period=period if report["mode"] == "variance" else None)
    else:
        report, detail = read(args.report), read(args.detail)
    args.output.write_text(render(report, args.title, args.logo, detail, config), encoding="utf8")
