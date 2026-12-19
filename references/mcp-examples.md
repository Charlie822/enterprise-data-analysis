# DataEase MCP 调用示例

以下使用演示数据集，假设每份合同一行，合同编号唯一，金额单位为元。替换成当前授权环境的真实 ID 和字段。先核对工具声明，旧版未声明的参数不要发送。

## 目录和结构

字典足以回答时直接引用。找不到目标数据集时才用 `list_datasets`，只选 type 为 dataset 的节点。

```json
{"keyword":"合同"}
```

字段映射不足或用户要求实时核对时调用 `describe_dataset`。只查结构显式传 sample=0，省略时默认返回最多 3 行样例。仅在需要且有权查看时追加 include_values，每个字段最多返回 50 个候选。

```json
{"dataset_id":"DEMO_CONTRACT","sample":0}
```

## query_dataset · 明细第 3 页

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "columns":["合同编号","含税金额"],
  "filters":[{"field":"单位","op":"eq","value":"甲单位"}],
  "order_by":[{"field":"合同编号","direction":"asc"}],
  "page":3,
  "page_size":20
}
```

明细分页直接请求 DataEase 目标页。使用已选列展示名排序，按投影顺序安排多列排序键，末项建议为唯一键。后续页保持过滤、列、排序和页大小一致。跨请求没有快照保证，数据变动时重新查询。

## aggregate_dataset · 按单位统计记录数

已有同口径完整明细且获准计算时，直接在文件内分组。否则只问分布用一次聚合，省略 order_by，核对分组完整性。

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "group_by":["单位"],
  "metrics":[{"field":"*","agg":"count"}]
}
```

## aggregate_dataset · 按单位汇总含税金额并取前十名

简单问数直接聚合。仅查总额时省略 group_by、排序及排名限制，保留实际筛选。

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "group_by":["单位"],
  "metrics":[{"field":"含税金额","agg":"sum"}],
  "order_by":[{"field":"含税金额(sum)","direction":"desc"},{"field":"单位","direction":"asc"}],
  "limit":10
}
```

按金额降序，同额按单位升序，最多 10 行。若需要含全部并列或计算占比，应取得完整分组和相应分母。同一字段不能重复聚合或同时用于分组和度量。

## aggregate_dataset · 分组翻页

以下示例使用配套 MCP 声明的星号计数列“记录数”。仅按当前工具声明或已核实的同一聚合结果列排序，不猜别名、不专门试查列名。

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "group_by":["单位"],
  "metrics":[{"field":"*","agg":"count"}],
  "order_by":[{"field":"记录数","direction":"desc"},{"field":"单位","direction":"asc"}],
  "page":2,
  "page_size":20
}
```

## aggregate_dataset · 按月统计签约金额

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "metrics":[{"field":"含税金额","agg":"sum"}],
  "time_bucket":{"field":"签订日期","grain":"month","start":"2026-01-01","end":"2027-01-01"}
}
```

day、month、quarter、year 均要求起止对齐周期首日，含起不含止。一次 MCP 请求最多 12 期，每期独立调用 DataEase 聚合，返回 period_start。月度趋势使用该列时，分析任务 dimension 填 period_start，time_bucket 沿用已核实原请求，business_timezone 填已核实业务时区。仅将月初日期在内存转为年月，range 与 report_range 保持 YYYY-MM，原始文件不改动。缺期不补零，历史状态另需对应快照。简单月度趋势优先按可信年月维度分组。综合分析优先复用完整明细。

## 返回值和边界

- 普通查询不分页时 limit 范围 1–5000，明细默认 500 行，聚合默认 1000 组。非分页明细至少提供 filters 或 limit。单独指定 limit 不保证排名。高精度十进制文本按 Decimal 计算。
- 分页同时传 order_by、page 和 page_size，页码从 1 起，不能同时传 limit。明细窗口最多 5000 行。聚合分页和非分页排序由 MCP 对最多 5000 个候选计算，超限先缩小范围。
- total_rows 是本次返回行数。分页时 total_pages 是窗口页数，has_more 表示窗口内还有下一页。明细 total_capped=true 时 matched_rows 未知，window_rows 仅为可浏览行数。has_more=false 不能单独证明全量。
- 仅在 ok=true、排序和范围正确、truncated_by_size=false 时按请求交付指定页或 Top N。truncated=true 表示不能当全量。普通明细内联结果可能按字符预算裁剪，单页过大时减小页大小从第一页重新查。

## WeKnora 会话沙箱

仅在已授权且代理工具声明 weknora_sandbox_file 时使用以下参数。直接连接 MCP 时不要发送该参数，也不要手填代理内部参数 scg_batch。文件投递使用单个完整、非空的 UTF-8 JSON 响应。新版 WeKnora 与 DE MCP 均支持批量投递时，明细文件最大 32 MiB，无排序明细显式设置 limit，未知规模先用 5000，按部署声明最高可至 100000。排序候选、聚合分组上限为 5000，聚合文件最大 1 MiB。文件投递与调用方分页互斥。

未知规模先用 5000。以下示例已核实部署支持 100000 行且需超过 5000 行。查询上限按任务范围选择，取数时保留全部必要过滤和列。分析用的排序在完整数据投递后由脚本完成。

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "columns":["合同编号","含税金额"],
  "filters":[{"field":"单位","op":"eq","value":"甲单位"},{"field":"签订日期","op":"between","value":["2026-11-01","2026-11-30"]}],
  "limit":100000,
  "weknora_sandbox_file":true
}
```

用户明确要求“按单位汇总含税金额”且只需统计时，可使用以下 aggregate_dataset 参数。

```json
{
  "dataset_id":"DEMO_CONTRACT",
  "group_by":["单位"],
  "metrics":[{"field":"含税金额","agg":"sum"}],
  "limit":5000,
  "weknora_sandbox_file":true
}
```

核对 delivery=sandbox_file、complete=true、row_count、columns 和会话 file_path，按 result_sha256 校验原始文件。失败时不可自动回退到明文。
