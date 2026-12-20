# 私有报价与实测工时核算

`scripts/costing.py` 是一个 Python 3.9+ 标准库模块。它只读渲染统计 JSON 和私有费率 JSON，返回中文 Markdown；不会写账本、共享盘或任何输入文件。

## 调用

```python
from pathlib import Path
from costing import build_quote

markdown = build_quote("订单号", stats, Path("/private/rates.json"))
```

也可以直接运行：

```sh
python3 scripts/costing.py 报告.json 私人费率表.json --order 订单号
```

标准输出就是报告。输入文件错误或金额非法时返回非零状态，不会生成部分报告。

## 渲染统计输入

`stats` 顶层必须有 `jobs` 数组；每项是唯一镜头：

```json
{
  "jobs": [
    {
      "id": "shot-a",
      "pool": "local",
      "frames": 96,
      "done": 4,
      "estimated_total_seconds": 48.2,
      "measured_seconds": 2.1
    }
  ]
}
```

`estimated_total_seconds` 是包含已完成帧和余量的总机器秒，作为预算机时；`measured_seconds` 只表示当前成功帧的实测机器秒，作为实测机时。无有效帧时两者都应为 `null`，程序也会拒绝不一致的输入。缺少可用的估算或实测值会列入缺口，不会按 0 计费。

## 私有费率表

`templates/rates.json` 是不含用户数据的空模板。建议复制到个人私有目录后填写：

```json
{
  "currency": "CNY",
  "machine_rates": {"local": "机器每小时内部成本"},
  "labor": {
    "hours": "人工预算小时数",
    "hourly_rate": "人工时薪",
    "actual_payment": "人工实际支付"
  },
  "expenses": [
    {"name": "外包或分摊名称", "budget": "预算", "actual_payment": "实际支付"}
  ],
  "platform_fee_rate": "平台扣点小数，例如 0.05",
  "target_gross_margin_rate": "目标毛利率小数，例如 0.30",
  "quote_basis": "gross 或 net",
  "negotiated_quote": "可选谈定报价",
  "actual_received": "可选实际回款"
}
```

上面示例中的文字值只是字段说明；实际文件必须填写数字、`null` 或空数组。费率使用 0 到小于 1 的小数；金额、小时数和机秒均不得为负。`0` 是明确的零值，`null` 或缺少值是未知，不能混用。

机器池费率的标准键是 `machine_rates`，值是每机器小时内部成本。模块也接受旧私有表中的 `machine_hourly_costs` 或 `pool_rates` 别名，但新表应使用标准键。人工预算为 `hours × hourly_rate`。预算与 `actual_payment` 分开记录；同一成本项的预算和实际支付不会相加。机器实测成本也单独列为内部成本折算，不会冒充现金支付。

## 报价和回款口径

预算成本完整时，它就是研究用成本底价；人工、费用或有机时但缺池单价时，底价会显示为“不可完整计算”，同时列出已知小计和缺口。程序绝不因为缺价输出零报价。

目标毛利率明确按净回款计算：

```text
毛利率 = (平台扣点后的净回款 - 预算成本) / 平台扣点后的净回款
```

默认 `quote_basis: "gross"`，拟定/谈定报价是扣平台费前的客户报价；拟定毛报价 = 预算成本 ÷ (1 - 目标毛利率) ÷ (1 - 平台扣点)。平台扣点缺失时不能形成毛报价。若 `quote_basis: "net"`，输入和输出的拟定/谈定报价都是扣点后的净额，平台扣点不会再次从该金额扣除；有扣点时报告可附带毛额等价，不把它当作净回款。

`actual_received` 是实际到账，不是报价，也不是预算。只有同时有谈定报价和所需扣点时，报告才计算“应收差额（净预期－实收）”；没有回款输入就保留为未提供，不当作 0。拟报价差额为“谈定－拟定”，且只在相同 `quote_basis` 下计算。

金额用 `Decimal` 计算；每个成本项和最终报价按 `ROUND_HALF_UP` 舍入到 0.01 后显示。报告包含缺口、成本项、预算底价、拟报价、谈定报价差额、净回款和实际回款。

## 与结算台账的边界

按 `references/settlement.md` 复核后，将谈定报价作为订单合同/销售额，将平台扣点作为代扣费用，将真实到账登记为流水。不要把预算、机器内部成本或实测成本写成回款，也不要把同一笔平台净到账再次当作直接到账。私有费率表只放在私有目录；不复制到共享项目或结算台账。
