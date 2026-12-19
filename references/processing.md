# 从 MCP 返回到沙箱

按[取数规则](../SKILL.md)选择来源。新取数据前先确定交接方式。明细计算使用受控文件，已核验的有限预览可直接展示。异常按[结果核验](validation.md)处理。

**同一份结果可多次分析。** analyze.py 常规统计每项使用一个维度和一个度量。不同任务复用同一个已核验的原始文件和平台摘要，分别写入不同输出文件，按标签和时点对齐。异常检测、分群和预测的输入与输出见[建模规则](modeling.md)。

受控明细使用 `measure="*"` 前，核对已发布的行唯一键是否有获准的 count 或 count_distinct 指标，投递后按凭证 `source_units["*"]` 填单位。缺失时不能自填单位或重复投递相同明细，改用获准的源端计数或说明限制。

例如按月看风险趋势、按等级和类型看占比。若一行就是一条风险记录，同一份文件只需记录编号、年月、风险等级、风险类型。使用 source_key=["记录编号"]、source_agg="detail"、additive=true、measure="*"。按年月运行 trend 并指定 range，再分别按风险等级和风险类型运行 rank。统计期一致时核对两个 total 与趋势合计，不追加 MCP 查询。对象去重数不能用记录数替代。

## 一次读取，批量分析

按[文件管理与交付](../SKILL.md)设置本轮工作目录。命令中的 `"$WEKNORA_SESSION_INPUT_DIR/response.json"` 是示例，实际使用本次投递返回的完整 file_path 并加引号。

多个任务共用同一份受控文件时执行 `python3 "$WEKNORA_SKILL_DIR/scripts/analyze.py" task.json results "$WEKNORA_SESSION_INPUT_DIR/response.json"`。第二个参数是工作目录内尚不存在的中间结果目录。脚本只读、验摘要和解析一次原始文件，各任务分别扫描同一份行数据。所有计算成功后按顺序写出 1.json、2.json 等，可直接交给现有绘图和看板脚本。任一任务校验失败时先核对任务，必要时单独执行可验证部分，不因此重复取数。单项任务仍用原命令输出单文件。

以下兼容示例假定输入已是经核验、获准交接的源端分组结果，适用于可加且完整的分组。综合分析优先复用明细。替换为实际列名、期间、来源和平台摘要。共享字段放在外层，任务分别声明统计方法和展示范围。有 query_receipt 时在共享层补齐同次 request_id、scope_hash，沿用凭证的 title、source 和 grain。明细文件改用真实行唯一键及 detail。混合度量时各任务分别核对 measure、source_agg、单位和可加性。

```json
{
  "result_sha256":"替换为平台摘要", "source":"示例合同月报，2026-11月末",
  "title":"合同月报", "grain":"每月每单位一行",
  "range":["2025-11","2026-11"], "source_key":["年月","单位"],
  "measure":"金额(sum)", "unit":"元", "source_agg":"sum", "additive":true,
  "analyses":[
    {"mode":"trend","dimension":"年月"},
    {"mode":"rank","dimension":"单位","period_field":"年月","report_range":["2026-11","2026-11"]},
    {"mode":"stats","dimension":"单位","period_field":"年月","report_range":["2026-11","2026-11"]},
    {"mode":"variance","dimension":"单位","period_field":"年月","compare_months":["2025-11","2026-11"]}
  ]
}
```

复核本月趋势值与完整排名合计、两期分组净变化与趋势同比差额。只在同口径、同单位且数据齐全时对账。解释时标出主要拉动、抵消和潜在异常，明确统计对象是单位还是单笔。缺月、缺组或不相符时先按[结果核验](validation.md)处理。

## 风险概览示例

以下为批量任务片段。将 analyses 合入同一次投递的任务，按真实字段替换。共享层提供平台摘要、来源等凭证信息，设 source_agg 为 detail、source_key 为经确认的行唯一键数组、measure 为星号、additive 为 true，单位沿用已核实的记录单位。示例假设这些列以及重要、负面两个值均已核实。

```json
{
  "analyses": [
    {"mode":"rank","dimension":"event_type"},
    {"mode":"rank","dimension":"company_name"},
    {"mode":"breakdown","dimensions":["importance","sentiment"]},
    {"mode":"breakdown","dimensions":["company_name"],"where":{"importance":["重要"],"sentiment":["负面"]}},
    {"mode":"breakdown","dimensions":["event_type","event_subtype"],"where":{"importance":["重要"],"sentiment":["负面"]}}
  ]
}
```

breakdown 只对完整明细做记录计数。dimensions 指定分组列，where 在本地按精确值数组筛选，同列任选、跨列同时满足。每个任务分别保留完整来源行数 source_rows、子集条件 where、命中数 total 和各组计数 rows。指定期间时，先核验全文件唯一键和日期，再取 report_range 与 where 的交集。结果保留 period_field 和 report_range，不修改原文件或查询范围摘要。空子集返回空组，缺失分组值单列说明。子集只与同条件结果对账，不能当作全量。此模式供核对和表格使用，不直接交给绘图脚本。案件去重须另用已审业务键及获准计算方式。

## 从同一文件切换分析维度

默认每个 dimension 值只能出现一次。确认输入完整、各行互斥、度量可加后，在分析任务中设置 additive=true，并同时提供以下两项。它们只用于沙箱，不传给 MCP。

- source_key 是原始唯一键。聚合使用完整分组键，明细使用映射卡确认的行唯一键。dimension 是本次汇总的目标列。
- source_agg 依据本次原始请求填写。query_dataset 的逐行数据填 detail，aggregate_dataset 的目标度量按实际 agg 填 sum 或 count。其他聚合不能再求和。来源不明时停止再汇总，不依据显示名称猜测。

|原始文件|任务设置|计算结果|
|---|---|---|
|按年月、类别分组的记录数|source_key 为 `["年月","类别"]`，source_agg 为 count，measure 为 `记录数`，dimension 为 `年月`，mode 为 trend，填写 range|按月合计后计算趋势|
|同一分组文件|保留原始键、来源和度量，dimension 改为 `类别`，mode 改为 rank，含基期时按下节限定期间|按类别合计后计算排名和占比|
|每笔一行的授权明细|source_key 为 `["流水号"]`，source_agg 为 detail，dimension 为 `单位`，measure 为 `金额`，mode 为 rank|按单位合计金额|
|同一明细文件|保留 source_key 和 dimension，measure 改为 `*`，核对计数单位，按需设置 display_name|按单位统计记录行数|

grain 保留原始粒度，展示时另说明汇总粒度。分组和唯一键保留原文，不自动去除首尾空格。脚本检查原始键非空且唯一，键重复时不能补造行号。星号仅统计明细行数。跨组去重、均值、比率、时点余额不能直接求和。脚本校验任务声明与输入结构，无法验证声明的真实性。智能体须把原请求和对应文件一并核对，依据指标卡确认可加范围，授权由服务端执行。

## 不分组的总额与份数

只问总额或份数时直接无分组聚合。已有完整明细或同时需要逐笔分析时可复用文件。任务设 `mode: total`、`source_agg: detail`、`source_key: ["合同编号"]`、`additive: true`，按实际唯一键和原始度量替换。仅对范围完全一致、每个业务对象一行的记录使用。金额任务 measure 为原始金额列，计数任务为星号。省略 dimension，保留标题、单位、来源、粒度及平台摘要。执行下方受控文件命令，读取 total。record_count 是核验后的行数，不替代跨粒度去重。复合需求复用同一文件；已有同范围且可加的统计结果时不重复计算。

## 同一文件含本期和比较期

年月列使用 YYYY-MM。对于已核实业务日期的可加明细（source_agg 为 detail，有真实行唯一键），时间列也可直接使用 YYYY-MM-DD。脚本核验日期后在内存中按月分组。同一天的不同记录按各自唯一键计入，不改原始文件，不另建文件重算摘要。时间戳需先由数据源按业务时区提供业务日期，不能直接截取。趋势、分期排名、统计和差异任务仅在核实原请求按月分桶和业务时区后，允许 period_start 月初日期输入，见[分桶示例](mcp-examples.md)。受控聚合任务的 time_bucket 与凭证原请求保持一致，包括字段、粒度和起止边界。range 覆盖全部取数月份，report_range 指定本项统计月份，均为闭区间。例如取数为 `["2025-11","2026-11"]`，只报告 `["2026-11","2026-11"]`。

- trend 的 dimension 填真实年月或明细日期列。例如更新日期为 2026-11-01 时，直接传 `"dimension":"更新日期"`，range 仍填 `["2026-11","2026-11"]`，不要填日值或虚构年月列。保留比较期计算同比，累计从 report_range 起点开始。
- rank、stats 和 breakdown 默认覆盖全部取数期间。只统计本期时，必须同时传 range、report_range 和 period_field（如 `年月` 或明细的 `更新日期`）。脚本先按年月筛选，再按目标维度汇总。分期结果的 missing 列出展示期内原始文件没有记录的月份，按 where 筛选前的来源核对。先区分无业务记录与缺报，不自动补零。未声明期间筛选的 rank 和 breakdown 保留原始分组值。缺少可信的月份或日期列时无法分离基期，只补本期所需数据。

## 选择数据交接方式

**受控文件优先**。若平台已将本次获准响应原样保存到会话隔离目录，并通过可信通道提供同次请求的 SHA-256，核对请求标识、主体、过滤条件、快照及结果列。将下例中的 result 整段去掉，改填 result_sha256 为平台给出的 64 位小写十六进制摘要。把原始 JSON 响应文件作为第三个路径参数。先校验原始字节再解析，避免模型逐行重写。摘要只验证文件内容一致性，不能证明权限和口径正确。不能让模型或脚本从待验文件自行生成预期摘要。第一阶段由 WeKnora 后端保存 MCP 的 JSON 文本。仅当指定服务的查询工具实际声明布尔参数 weknora_sandbox_file 时，才在该次查询中传 true。经 call_mcp_tool 调用时放入 arguments。工具输出应包含 delivery=sandbox_file、complete=true、正整数 row_count、预期 columns、当前输入目录内的 file_path 及 result_sha256。核对当前调用与会话对应后，仅生成分析任务文件，不复制结果行。不要把原始响应或逐行中间结果打印到工具输出。

摘要不符、文件丢失、会话变化或投递失败时停止分析，禁止使用旧文件、自动改查明文或自行修改摘要。投递的行数与字节上限按[接口能力](mcp-examples.md)和当前部署核实。仅支持单次完整非空响应。超限时优先减少非必要字段，调整业务范围需用户确认。

```sh
python3 "$WEKNORA_SKILL_DIR/scripts/analyze.py" task.json result.json "$WEKNORA_SESSION_INPUT_DIR/response.json"
```

**内联兼容方式**。仅适用于查询前已确认无文件能力、允许内联并可逐项核实的小规模结果。业务明细计算须使用受控文件；受控查询凭证不得改写为内嵌样本。获准转入沙箱时用 write_sandbox_file 写入下例内嵌格式。脚本无法确认转录数值正确，交付前重新比对原始值和关键合计，未能核实的衍生结果不发布。财务对账要求可靠传递或独立对账。过大、敏感、无法核验时保留已验证结果，不向模型索要凭据。

内嵌输入执行 `python3 "$WEKNORA_SKILL_DIR/scripts/analyze.py" task.json result.json`。两种输入方式只选一种，result.json 留在工作目录。分析成功后按用途选择绘图命令。

```sh
# 仅嵌入报告，插图留在工作目录
python3 "$WEKNORA_SKILL_DIR/scripts/visualize.py" result.json 趋势图.png
```

```sh
# 用户要求单独下载图表
python3 "$WEKNORA_SKILL_DIR/scripts/visualize.py" result.json "${WEKNORA_SKILL_OUTPUT_DIR:?}/chart.png"
```

禁止把数据值拼入命令。skill:// 仅供 read_file。统计需 Python 3.10+，绘图另需 matplotlib 3.6+ 和中文字体。非零退出时停止该步骤，不读旧产物。核对首末值、极值、单位及文件可见性。

## task.json 示例

```json
{
  "mode": "trend",
  "title": "甲单位与华辰商贸｜2026 年 10–11 月有效合同金额",
  "dimension": "签订月份",
  "measure": "含税金额(sum)",
  "display_name": "含税金额",
  "unit": "元",
  "source": "合同快照（演示） · 截至 2026-11-30",
  "grain": "每个签订月一行，按 11 月末状态",
  "range": [
    "2026-10",
    "2026-11"
  ],
  "additive": true,
  "result": {
    "ok": true,
    "columns": [
      "签订月份",
      "含税金额(sum)"
    ],
    "rows": [
      {
        "签订月份": "2026-10",
        "含税金额(sum)": 1600000
      },
      {
        "签订月份": "2026-11",
        "含税金额(sum)": 2000000
      }
    ],
    "total_rows": 2,
    "truncated": false,
    "truncated_by_size": false
  }
}
```

total 省略 dimension，明细行数使用 measure="*"，其余维度和度量须精确匹配返回列。unit 使用原单位。grain 记录粒度，source 包含来源与时点。仅跨行可加时设 additive 为 true。统计模式取 breakdown、total、stats、rank、trend 或 [variance](comparison.md)。建模模式取 anomaly、cluster 或 forecast。

结果 rows 中 label 与 value 对应各组，十进制数值可能以字符串保留精度，百分数已乘 100，缺失为 null。保留原值计算，展示再换算。图表如需业务列名可在核对后设置 display_name，不更改输入列。

## 受控结果

受控服务返回 query_receipt。原始响应只读，任务从同次平台描述复制 request_id、scope_hash、result_sha256 和核实的 title、source、grain、原始单位。批量分析时把凭证、title 和 grain 放在共享层，子任务不能另改来源标题和原始粒度。展示换算只在计算后进行，例如元除以 10000 显示万元。补投时与前次 scope_hash 核对，不能用新摘要覆盖已有范围。若有可信的同范围同快照总行数，填写 expected_rows，不用预览窗口推算。汇总后补投时用 total 对账，expected_total 填同范围原单位的已核实合计。凭证缺失、单位或行数不一致时停止。原始文件、分析结果和凭证只供内部复核。
