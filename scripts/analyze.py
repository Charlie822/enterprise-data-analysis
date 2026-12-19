"""Analyze one or more measures from a complete, authorized result. Python 3.10+."""
import hashlib
import json
import math
import statistics
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def percent(numerator, denominator):
    return None if not denominator else round(100 * numerator / denominator, 4)


def month_id(label):
    if not isinstance(label, str) or len(label) != 7:
        raise ValueError("年月格式应为 YYYY-MM")
    try:
        month = date.fromisoformat(label + "-01")
    except ValueError:
        raise ValueError("年月格式应为 YYYY-MM") from None
    return month.year * 12 + month.month - 1


def month_bounds(task):
    if "range" not in task:
        raise ValueError("请提供完整取数区间 range")
    start, end = map(month_id, task["range"])
    first, last = map(month_id, task.get("report_range", task["range"]))
    if not start <= first <= last <= end:
        raise ValueError("展示期间必须在取数区间内")
    return start, end, first, last


def period_label(value, task):
    if task.get("period_field", task.get("dimension")) == "period_start":
        bucket = task.get("time_bucket", {})
        if not isinstance(bucket, dict) or bucket.get("grain") != "month" or not task.get("business_timezone"):
            raise ValueError("分桶趋势需要原请求月粒度和已核实的业务时区")
        if not isinstance(value, str) or len(value) != 10 or not value.endswith("-01"):
            raise ValueError("分桶趋势仅接受月初日期")
        return value[:7]
    if task.get("source_agg") == "detail" and isinstance(value, str) and len(value) != 7:
        try:
            day = date.fromisoformat(value)
        except ValueError:
            day = None
        if day is None or day.isoformat() != value:
            raise ValueError("明细时间列须为有效的 YYYY-MM 或 YYYY-MM-DD，时间戳须先按业务时区核实")
        return value[:7]
    return value


def checked_month(value, task, start, end):
    label = period_label(value, task)
    month = month_id(label)
    if not start <= month <= end:
        raise ValueError("时间范围与数据不一致")
    return label, month


def period_coverage(task, first, last, observed):
    missing = [f"{i // 12:04}-{i % 12 + 1:02}" for i in range(first, last + 1) if i not in observed]
    return dict(period_field=task["period_field"], report_range=task["report_range"], missing=missing)


def trend(values, task):
    start, end, first, last = month_bounds(task)
    series = {month_id(k): v for k, v in values.items()}
    if min(series) < start or max(series) > end:
        raise ValueError("时间范围与数据不一致")
    out, running = [], Decimal(0)
    for i in range(first, last + 1):
        value = series.get(i)
        row = {"label": f"{i // 12:04}-{i % 12 + 1:02}", "value": value}
        for name, lag in (("mom", 1), ("yoy", 12)):
            base = series.get(i - lag)
            diff = None if value is None or base is None else value - base
            row[name + "_delta"] = diff
            row[name + "_pct"] = percent(diff, base) if diff is not None and base > 0 else None
            if base is not None and base <= 0:
                row[name + "_note"] = "零基期" if base == 0 else "负基期"
        window = [series.get(j) for j in range(i - 2, i + 1)]
        row["ma3"] = None if None in window else statistics.mean(window)
        if task["additive"]:
            running = None if running is None or value is None else running + value
            row["cumulative"] = running
        out.append(row)
    return out


def variance(values, task):
    start, end = task["range"]
    base = {k: v for (month, k), v in values.items() if month == start}
    current = {k: v for (month, k), v in values.items() if month == end}
    if not base or base.keys() != current.keys():
        raise ValueError("两期分组缺失或不一致，不能自动补零")

    def change(before, after):
        delta = after - before
        return dict(base=before, current=after, delta=delta,
                    change_pct=percent(delta, before) if before > 0 else None)

    rows = [dict(label=k, **change(base[k], current[k])) for k in base]
    rows.sort(key=lambda row: (-abs(row["delta"]), row["label"]))
    result = change(sum(base.values()), sum(current.values()))
    up = sum(row["delta"] for row in rows if row["delta"] > 0)
    down = sum(row["delta"] for row in rows if row["delta"] < 0)
    if up + down != result["delta"]:
        raise ValueError("分组变动与净变化不符")
    if "control_totals" in task:
        controls = [Decimal(str(v)) for v in task["control_totals"]]
        if controls != [result["base"], result["current"]]:
            raise ValueError("分组汇总与独立总数不符，核对范围和遗漏组")
    return dict(result, periods=[start, end], rows=rows, increase=up, decrease=down,
                control_checked="control_totals" in task)


def verify_receipt(task):
    data = task["result"]
    if "expected_rows" in task and task["expected_rows"] != data["total_rows"]:
        raise ValueError("同范围核实的记录数与响应不符")
    receipt = data.get("query_receipt")
    if receipt is None:
        if "request_id" in task or "scope_hash" in task:
            raise ValueError("缺少查询凭证")
        return {}
    if not task.get("result_sha256"):
        raise ValueError("受控任务必须使用平台文件")
    for key in ("scope_hash", "request_id", "title", "source", "grain"):
        if not receipt.get(key) or task.get(key) != receipt[key]:
            raise ValueError("任务与查询凭证不匹配 " + key)
    measure = task["measure"]
    if measure == "*" and "*" not in receipt["source_units"]:
        raise ValueError("查询凭证缺少逐行计数单位，不能使用星号计数")
    if receipt["source_units"].get(measure) != task["unit"]:
        raise ValueError("原始度量或单位不匹配，换算仅用于展示")
    detail = receipt["operation"] == "detail"
    keys = task.get("source_key", [task.get("dimension")])
    if keys != receipt["source_key"] or detail != (task.get("source_agg") == "detail"):
        raise ValueError("原始键或数据来源不匹配")
    if not detail:
        if task.get("time_bucket") != receipt["request"].get("time_bucket"):
            raise ValueError("时间分桶与查询凭证不匹配")
        aggs = {("记录数" if m["field"] == "*" else m["field"]+"("+m["agg"]+")"):m["agg"]
                for m in receipt["request"]["metrics"]}
        agg = aggs.get(measure)
        if not agg or task.get("source_agg", agg) != agg or (task["additive"] and agg not in ("sum", "count")):
            raise ValueError("来源聚合不符或指标不可加")
        if task["dimension"] not in keys:
            raise ValueError("分组维度未获核实")
    provenance = {k: receipt[k] for k in ("scope_hash", "request_id", "dataset_id", "rule_version",
                                           "mapping_version", "snapshot_id", "metric_codes")}
    if "organization_scope" in receipt:
        provenance["organization_scope"] = receipt["organization_scope"]
    return provenance


def unique_rows(data, keys):
    columns = set(data["columns"])
    seen = set()
    for row in data["rows"]:
        if not isinstance(row, dict) or not columns <= row.keys():
            raise ValueError("响应行缺少声明列")
        key = tuple(str(row[k]) for k in keys)
        if any(row[k] is None or not str(row[k]).strip() for k in keys):
            raise ValueError("原始键为空")
        if key in seen:
            raise ValueError("原始键重复，请核对粒度")
        seen.add(key)
        yield row


def breakdown(task, provenance):
    """Count complete detail rows by exact field combinations after local selection."""
    data = task["result"]
    keys, groups, where = task.get("source_key"), task.get("dimensions"), task.get("where", {})
    if (task.get("source_agg") != "detail" or task.get("measure") != "*" or task.get("additive") is not True
            or not isinstance(keys, list) or not keys or not isinstance(groups, list) or not groups
            or not isinstance(where, dict) or not isinstance(data["columns"], list)
            or any(k in task for k in ("dimension", "expected_total", "compare_months"))):
        raise ValueError("交叉计数须使用完整明细、唯一键和分组字段")
    if (any(not isinstance(f, str) or not f or data["columns"].count(f) != 1 for f in keys + groups + list(where))
            or len(set(keys)) != len(keys) or len(set(groups)) != len(groups)):
        raise ValueError("明细键、筛选列或分组列缺失或重复")
    for values in where.values():
        if not isinstance(values, list) or not values or any(
                v is None or isinstance(v, (dict, list, bool)) or not str(v).strip() for v in values):
            raise ValueError("本地筛选须使用非空的精确值数组")
    period = task.get("period_field")
    if "period_field" in task or "report_range" in task:
        if not period or data["columns"].count(period) != 1 or "report_range" not in task:
            raise ValueError("分期交叉计数需同时指定有效的 period_field 和 report_range")
        start, end, first, last = month_bounds(task)
        observed = set()
    counts = {}
    for row in unique_rows(data, keys):
        if period:
            _, month = checked_month(row[period], task, start, end)
            if not first <= month <= last:
                continue
            observed.add(month)
        if any(row[f] not in values for f, values in where.items()):
            continue
        group = tuple(row[f] for f in groups)
        counts[group] = counts.get(group, 0) + 1
    result = {k: task[k] for k in ("mode", "title", "unit", "source", "grain", "measure", "dimensions")}
    result.update(provenance)
    if period:
        result.update(period_coverage(task, first, last, observed))
    return dict(result, where=where, source_rows=data["total_rows"], total=sum(counts.values()),
                rows=[{"group": dict(zip(groups, group)), "value": count}
                      for group, count in sorted(counts.items(), key=lambda item: -item[1])])


def forecast(history, horizon):
    rows = history.pop("rows")
    if history.pop("missing") or type(horizon) is not int or horizon < 1 or len(rows) < max(6, 2*horizon+1):
        raise ValueError("预测须连续至少六个月，预测月数为正整数且小于历史长度的一半")
    values = [r["value"] for r in rows]

    def linear(series):
        n = len(series)
        center = Decimal(n - 1) / 2
        mean = statistics.mean(series)
        slope = sum((i - center) * (v - mean) for i, v in enumerate(series)) / sum(
            (i - center)**2 for i in range(n))
        return [mean + slope * (n + i - center) for i in range(horizon)]

    train, actual = values[:-horizon], values[-horizon:]
    linear_mae = statistics.mean(abs(a - b) for a, b in zip(actual, linear(train)))
    naive_mae = statistics.mean(abs(a - train[-1]) for a in actual)
    use_linear = linear_mae < naive_mae
    estimates = linear(values) if use_linear else [values[-1]] * horizon
    last = month_id(rows[-1]["label"])
    if last + horizon >= 10000 * 12:
        raise ValueError("预测年月超出有效范围")
    return dict(history, mode="forecast", method="linear" if use_linear else "last_value",
                history_range=[rows[0]["label"], rows[-1]["label"]],
                backtest=dict(start=rows[-horizon]["label"], end=rows[-1]["label"],
                              linear_mae=linear_mae, naive_mae=naive_mae),
                rows=[{"label": f"{i // 12:04}-{i % 12 + 1:02}", "forecast": value}
                      for i, value in enumerate(estimates, last + 1)])


def model_objects(task):
    data, x, features = task["result"], task["dimension"], task.get("features")
    if (task.get("source_key") != [x] or not isinstance(x, str) or not x.strip()
            or task.get("source_agg") not in (None, "detail")
            or not isinstance(features, dict) or not features or x in features
            or any(not f.strip() or not isinstance(u, str) or not u.strip() for f, u in features.items())
            or not isinstance(data["columns"], list) or any(data["columns"].count(f) != 1 for f in [x, *features])
            or any(k in task for k in ("where", "dimensions", "period_field", "report_range", "compare_months"))):
        raise ValueError("建模需要每对象一行的完整数据、唯一标识列和数值特征及单位")
    for field, unit in features.items():
        provenance = verify_receipt(dict(task, measure=field, unit=unit, additive=False))
    objects = {}
    for row in data["rows"]:
        label = str(row[x])
        if row[x] is None or not label.strip() or label in objects:
            raise ValueError("对象标识为空或重复，请核对粒度")
        vector = [float(str(row[f])) for f in features]
        if not all(map(math.isfinite, vector)):
            raise ValueError("特征须为有限数值")
        objects[label] = vector
    labels = sorted(objects)
    vectors = [objects[label] for label in labels]
    distinct = len(set(map(tuple, vectors)))
    n, k = len(labels), task.get("k")
    if n < 3 or distinct < 2:
        raise ValueError("至少需要三个对象和两种不同的特征组合")
    if "k" in task and (task["mode"] != "cluster" or type(k) is not int or not 2 <= k < n or k > distinct):
        raise ValueError("聚类数须至少为 2、小于对象数且不超过不同特征组合数")
    try:
        from sklearn.cluster import KMeans
        from sklearn.ensemble import IsolationForest
        from sklearn.metrics import silhouette_score
        from sklearn.preprocessing import StandardScaler
    except ImportError:
        raise ValueError("异常检测和聚类需要在运行环境中安装 scikit-learn") from None
    result = {key: task[key] for key in ("mode", "title", "source", "grain", "dimension", "features")}
    result.update(provenance, count=n)
    matrix = StandardScaler().fit_transform(vectors)
    if task["mode"] == "anomaly":
        model = IsolationForest(random_state=0, contamination="auto").fit(matrix)
        scores = -model.score_samples(matrix)
        rows = [dict(label=label, score=float(s), outlier=bool(s > -model.offset_))
                for label, s in zip(labels, scores)]
        return dict(result, method="IsolationForest", threshold=float(-model.offset_),
                    rows=sorted(rows, key=lambda r: -r["score"]))

    best = None
    for size in ([k] if k else range(2, min(6, n-1, distinct)+1)):
        groups = KMeans(n_clusters=size, n_init=10, random_state=0).fit_predict(matrix)
        if len(set(groups)) != size:
            raise ValueError("无法形成指定数量的分群，请核对特征和组数")
        # Compute distances in chunks. Sampling can omit an entire small group.
        score = float(silhouette_score(matrix, groups, working_memory=64))
        if best is None or score > best[0]:
            best = score, groups
    score, groups = best
    profiles = []
    for i in range(max(groups)+1):
        members = [v for v, group in zip(vectors, groups) if group == i]
        profiles.append(dict(cluster=i+1, count=len(members),
                             means=dict(zip(features, map(statistics.mean, zip(*members))))))
    return dict(result, method="KMeans", k=len(profiles), silhouette=score, groups=profiles,
                rows=[dict(label=label, cluster=int(g)+1) for label, g in zip(labels, groups)])


def analyze(task):
    data = task["result"]
    if data.get("ok") is not True or any(data.get(k) is not False for k in
                                       ("truncated", "truncated_by_size")):
        raise ValueError("查询失败、结果截断或完整性未知")
    if data.get("total_capped") or data.get("has_more") or data.get("page") or data.get("total_pages"):
        raise ValueError("分页或受限窗口不能当作完整结果")
    if (not isinstance(data["rows"], list) or not data["rows"]
            or type(data["total_rows"]) is not int or len(data["rows"]) != data["total_rows"]):
        raise ValueError("空结果或传入行数不符")
    if task["mode"] in ("anomaly", "cluster"):
        return model_objects(task)
    if task["mode"] == "forecast":
        if "report_range" in task:
            raise ValueError("预测须使用完整历史区间，不支持 report_range")
        return forecast(analyze(dict(task, mode="trend")), task["horizon"])
    provenance = verify_receipt(task)
    if task["mode"] == "breakdown":
        return breakdown(task, provenance)
    if "where" in task or "dimensions" in task:
        raise ValueError("本地多选和交叉维度仅适用于 breakdown")
    # A total uses one verified business key per row, without an artificial group.
    if task["mode"] == "total":
        keys = task.get("source_key")
        if (task.get("source_agg") != "detail" or task.get("additive") is not True
                or not isinstance(keys, list) or not keys
                or any(k in task for k in ("period_field", "report_range", "compare_months"))):
            raise ValueError("总计须使用同范围完整业务明细及唯一键")
        task = dict(task, dimension=keys[0])
    x, y = task["dimension"], task["measure"]
    if type(task["additive"]) is not bool or task["mode"] not in ("trend", "rank", "stats", "variance", "total"):
        raise ValueError("检查可加性和分析模式")
    # Default to one row per output label. Regroup only with a declared source grain.
    keys = task.get("source_key", [x])
    if "source_key" in task or "source_agg" in task:
        if "source_key" not in task or task.get("source_agg") not in ("detail", "sum", "count"):
            raise ValueError("再汇总须提供原始键及明确的度量来源 detail、sum 或 count")
        if not task["additive"]:
            raise ValueError("再汇总仅支持可加指标")
    if (not isinstance(keys, list) or not keys or any(not isinstance(k, str) or not k for k in keys)
            or len(set(keys)) != len(keys) or y in keys):
        raise ValueError("请核对原始唯一键")
    count_rows = y == "*"
    if count_rows and task.get("source_agg") != "detail":
        raise ValueError("仅明细可使用星号计数，聚合结果请使用实际度量列")
    required = keys + [x] + ([] if count_rows else [y])
    period = task.get("period_field")
    if "compare_months" in task and task["mode"] != "variance":
        raise ValueError("compare_months 仅用于两期差异")
    if task["mode"] == "trend":
        if period is not None and period != x:
            raise ValueError("趋势的时间列必须与分组列一致")
    elif task["mode"] == "variance":
        if (not period or period in (x, y) or "report_range" in task
                or (task.get("source_agg") != "detail" and not {x, period}.issubset(keys))):
            raise ValueError("差异分解需要含年月和目标维度的完整可加数据")
        required.append(period)
        start, end, _, _ = month_bounds(task)
        pair = task.get("compare_months", task["range"])
        base, current = map(month_id, pair)
        if not start <= base < current <= end:
            raise ValueError("比较月份须在取数区间内且基期早于本期")
    elif "report_range" in task or "period_field" in task:
        if not period or "report_range" not in task or period == y:
            raise ValueError("分期排名和统计需同时指定年月列 period_field 和 report_range")
        start, end, first, last = month_bounds(task)
        observed = set()
        required.append(period)
    if (not isinstance(data["columns"], list) or x == y
            or any(data["columns"].count(k) != 1 for k in required)):
        raise ValueError("原始键、分组与度量列必须存在且唯一")
    values = {}
    for row in unique_rows(data, keys):
        if row[x] is None or not str(row[x]).strip():
            raise ValueError("分组为空")
        # Trend needs the baseline. Other modes must filter before regrouping.
        if period and task["mode"] != "trend":
            label_month, month = checked_month(row[period], task, start, end)
            if task["mode"] == "variance":
                if label_month not in pair:
                    if "compare_months" not in task:
                        raise ValueError("多月文件须明确指定比较月份")
                    continue
            elif first <= month <= last:
                observed.add(month)
            else:
                continue
        label = None if task["mode"] == "total" else str(row[x])
        if task["mode"] == "trend":
            label = period_label(label, task)
        elif task["mode"] == "variance":
            label = (label_month, label)
        raw = 1 if count_rows else row[y]
        if raw is None or isinstance(raw, bool):
            raise ValueError("度量为空或类型不符")
        value = Decimal(str(raw))
        if not value.is_finite():
            raise ValueError("存在无效数值")
        values[label] = values[label] + value if label in values else value
    if not values:
        raise ValueError("展示区间没有数据")
    numbers = list(values.values())
    result = {k: task[k] for k in ("mode", "title", "unit", "source", "grain", "measure", "dimension")}
    result.update(provenance)
    if task["mode"] == "total":
        del result["dimension"]
        if "expected_total" in task and values[None] != Decimal(str(task["expected_total"])):
            raise ValueError("明细与同范围汇总不一致")
        return dict(result, total=values[None], record_count=data["total_rows"])
    if task.get("display_name"):
        result["display_name"] = task["display_name"]
    if task["mode"] == "variance":
        result.update(variance(values, dict(task, range=pair)))
        return result
    if task["mode"] == "trend":
        result["rows"] = trend(values, task)
        if all(row["value"] is None for row in result["rows"]):
            raise ValueError("展示区间没有数据")
        result["missing"] = [r["label"] for r in result["rows"] if r["value"] is None]
        return result
    if period:
        result.update(period_coverage(task, first, last, observed))
    total = sum(numbers)
    if task["additive"]:
        result["total"] = total
    if task["mode"] == "rank":
        rows, running = [], 0
        shares = task["additive"] and total > 0 and min(numbers) >= 0
        for i, (label, value) in enumerate(sorted(values.items(), key=lambda p: -p[1]), 1):
            if not rows or value != rows[-1]["value"]:
                rank = i
            row = {"label": label, "value": value, "rank": rank}
            running += value
            if shares:
                row.update(share_pct=percent(value, total), cumulative_pct=percent(running, total))
            rows.append(row)
        result["rows"] = rows
        return result
    result.update(count=len(numbers), mean=statistics.mean(numbers),
                  median=statistics.median(numbers), minimum=min(numbers), maximum=max(numbers))
    bounds = None
    if len(numbers) >= 4:
        q1, _, q3 = statistics.quantiles(numbers, n=4, method="inclusive")
        margin = (q3 - q1) * Decimal("1.5")
        bounds = (q1 - margin, q3 + margin)
        result.update(q1=q1, q3=q3)
    result["rows"] = [{"label": k, "value": v,
                       "outlier": None if bounds is None else not bounds[0] <= v <= bounds[1]}
                      for k, v in values.items()]
    return result


def load_task(task_path, result_path=None):
    """Read either a standalone example or the original bytes of a verified response."""
    task = json.loads(Path(task_path).read_text(encoding="utf-8-sig"), parse_float=Decimal)
    if result_path is None:
        if "analyses" in task:
            raise ValueError("批量分析需要原始响应文件和平台摘要")
        if task.get("source_agg") == "detail":
            raise ValueError("明细分组必须使用受控原始响应文件和平台摘要")
        if "result_sha256" in task or "result" not in task:
            raise ValueError("缺少原始响应文件")
        return task
    if "result" in task:
        raise ValueError("不得混用内嵌数据和响应文件")
    raw = Path(result_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != task.get("result_sha256"):
        raise ValueError("原始响应摘要缺失或不匹配")
    task["result"] = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    return task


def run(task, output):
    jobs = task.get("analyses", [task])
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("分析任务列表不能为空")
    reports = []
    for job in jobs:
        if not isinstance(job, dict) or ("analyses" in task and
                {"result", "result_sha256", "analyses", "source_key", "source", "range", "request_id", "scope_hash", "expected_rows"} & job.keys()):
            raise ValueError("子任务不能替换共享数据、来源、原始键或取数区间")
        report = analyze({**task, **job})
        reports.append(json.dumps(report, default=str, ensure_ascii=False, indent=2))
    if "analyses" in task:
        output.mkdir()
        for i, report in enumerate(reports, 1):
            (output / f"{i}.json").write_text(report, encoding="utf-8")
    else:
        output.write_text(reports[0], encoding="utf-8")


if __name__ == "__main__":
    try:
        if len(sys.argv) not in (3, 4):
            raise ValueError("用法 analyze.py task.json result.json [response.json]")
        task = load_task(sys.argv[1], sys.argv[3] if len(sys.argv) == 4 else None)
        run(task, Path(sys.argv[2]))
    except (InvalidOperation, ValueError, KeyError, TypeError, IndexError, OSError, AttributeError) as error:
        sys.exit(f"无法分析，请核对输入和数值：{error}")
