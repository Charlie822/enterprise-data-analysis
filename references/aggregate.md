# 统计查询 aggregate_dataset

按[取数规则](../SKILL.md)直接查询简单指标。dataset_id 使用当前环境的字符串 ID。无需试查或为总计添加分组。

先确定一行代表什么。问记录数用 field 为 *、agg 为 count，非空数用相应列 count，业务对象数按稳定唯一键 count_distinct。求和前确认没有重复计量。均值的分母必须与业务定义一致。

**例**　甲单位与华辰商贸 2026 年 11 月签订、月末有效的合同，直接汇总份数和含税金额。

```json
{
  "dataset_id": "DEMO_CONTRACT_202611",
  "metrics": [
    {
      "field": "合同编号",
      "agg": "count_distinct"
    },
    {
      "field": "含税金额",
      "agg": "sum"
    }
  ],
  "filters": [
    {
      "field": "单位",
      "op": "eq",
      "value": "甲单位"
    },
    {
      "field": "客商编码",
      "op": "eq",
      "value": "C001"
    },
    {
      "field": "签订日期",
      "op": "between",
      "value": [
        "2026-11-01",
        "2026-11-30"
      ]
    },
    {
      "field": "月末状态",
      "op": "eq",
      "value": "有效"
    }
  ]
}
```

- 按[过滤规则](filters.md)同时落实业务条件和用户范围。metrics 必须为非空对象数组。agg 仅支持 sum、avg、min、max、count、count_distinct。星号只配 count。同一物理字段只能出现一次，用 key 和名称也不能重复。需要同列多种聚合时分开查询。
- 总计省略 group_by 和 time_bucket，核对返回单行与指标列。分组用非空字段数组。分期优先年月列，缺少时用获准时间分桶，见[调用示例](mcp-examples.md)。跨日去重数不能直接累加。
- 同一数据集、授权、固定条件、快照和统计范围的兼容指标必须合并到同一请求。需要拆分时按[查询规划](query-planning.md)核实缺口。
- limit 只限制分组数。固定前十行可按指标结果列降序加 limit=10。含并列排名或占比需取得完整分组或由获批工具计算名次与分母。统计总额和分组同时要求时，只有互斥、完整且可加的分组才能推得总额。
- 本地返回字段通常为 合同编号(count_distinct)、含税金额(sum)，星号计数为“记录数”。按实际 columns 和 rows 读取。
