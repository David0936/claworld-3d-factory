"""Private quotation and measured machine-time costing.

The module deliberately has no market-price defaults.  A caller supplies a
render report and a private JSON rate sheet; missing values are reported as
gaps instead of being treated as zero.

Python 3.9+, standard library only.  ``build_quote`` is the public entry
point.  The command-line mode reads two JSON files and prints the same
Markdown report without writing either input or a ledger.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ZERO = Decimal("0")
CENT = Decimal("0.01")
ROUNDING = ROUND_HALF_UP


class CostingInputError(ValueError):
    """Raised when the render report or private rate sheet is not usable."""


def _decimal(
    value: Any,
    label: str,
    *,
    minimum: Optional[Decimal] = ZERO,
    maximum: Optional[Decimal] = None,
) -> Optional[Decimal]:
    """Parse a finite non-negative decimal, preserving explicit zero."""

    if value is None:
        return None
    if isinstance(value, bool):
        raise CostingInputError(f"{label} 不能是布尔值")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise CostingInputError(f"{label} 不是合法金额或数值")
    if not number.is_finite():
        raise CostingInputError(f"{label} 不能是 NaN 或无穷大")
    if minimum is not None and number < minimum:
        raise CostingInputError(f"{label} 不能小于 {minimum}")
    if maximum is not None and number > maximum:
        raise CostingInputError(f"{label} 不能大于 {maximum}")
    return number


def _money(value: Decimal) -> Decimal:
    """Round one cost item to cents with an explicit, reproducible rule."""

    try:
        return value.quantize(CENT, rounding=ROUNDING)
    except InvalidOperation:
        raise CostingInputError("金额超出 Decimal 可处理的精度")


def _number(value: Optional[Decimal]) -> str:
    if value is None:
        return "待补"
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _money_text(value: Optional[Decimal], currency: str) -> str:
    if value is None:
        return "待补"
    rounded = _money(value)
    return f"{currency} {rounded:,.2f}"


def _percent_text(value: Optional[Decimal]) -> str:
    if value is None:
        return "未提供"
    return f"{_money(value * Decimal('100')):,.2f}%"


def _label(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CostingInputError(f"{field} 必须是非空文本")
    if "|" in value or "\n" in value or "\r" in value:
        raise CostingInputError(f"{field} 不能包含 Markdown 表格或换行字符")
    return value.strip()


def _integer(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CostingInputError(f"{field} 必须是整数")
    if value < 0:
        raise CostingInputError(f"{field} 不能小于 0")
    return value


def _parse_jobs(stats: Any) -> List[Dict[str, Any]]:
    if not isinstance(stats, Mapping):
        raise CostingInputError("stats 必须是对象")
    jobs = stats.get("jobs")
    if not isinstance(jobs, list):
        raise CostingInputError("stats.jobs 必须是数组")

    parsed: List[Dict[str, Any]] = []
    seen = set()
    for index, raw in enumerate(jobs):
        prefix = f"stats.jobs[{index}]"
        if not isinstance(raw, Mapping):
            raise CostingInputError(f"{prefix} 必须是对象")
        job_id = _label(raw.get("id"), f"{prefix}.id")
        if job_id in seen:
            raise CostingInputError(f"镜头 id 重复：{job_id}")
        seen.add(job_id)
        pool = _label(raw.get("pool"), f"{prefix}.pool")
        frames = _integer(raw.get("frames"), f"{prefix}.frames")
        done = _integer(raw.get("done"), f"{prefix}.done")
        if done > frames:
            raise CostingInputError(f"{prefix}.done 不能大于 frames")
        estimated = _decimal(
            raw.get("estimated_total_seconds"),
            f"{prefix}.estimated_total_seconds",
        )
        measured = _decimal(
            raw.get("measured_seconds"),
            f"{prefix}.measured_seconds",
        )
        if done == 0 and estimated is not None:
            raise CostingInputError(
                f"{prefix}.estimated_total_seconds 在无有效帧时必须为 None"
            )
        if done == 0 and measured is not None:
            raise CostingInputError(
                f"{prefix}.measured_seconds 在无有效帧时必须为 None"
            )
        parsed.append(
            {
                "id": job_id,
                "pool": pool,
                "frames": frames,
                "done": done,
                "estimated": estimated,
                "measured": measured,
            }
        )
    return parsed


def _read_rates(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CostingInputError(f"无法读取费率表：{path}（{exc}）")
    except json.JSONDecodeError as exc:
        raise CostingInputError(f"费率表不是合法 JSON：{path}（{exc.msg}）")
    if not isinstance(value, dict):
        raise CostingInputError("费率表顶层必须是对象")
    return value


def _machine_rates(rates: Mapping[str, Any]) -> Dict[str, Optional[Decimal]]:
    # ``machine_rates`` is the documented key.  The two aliases make an
    # older private sheet less surprising without changing the canonical file.
    raw = rates.get("machine_rates")
    if raw is None and "machine_hourly_costs" in rates:
        raw = rates.get("machine_hourly_costs")
    if raw is None and "pool_rates" in rates:
        raw = rates.get("pool_rates")
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise CostingInputError("machine_rates 必须是对象")
    parsed: Dict[str, Optional[Decimal]] = {}
    for pool, value in raw.items():
        pool_name = _label(pool, "machine_rates 的池名称")
        if isinstance(value, Mapping):
            if "hourly_cost" in value:
                value = value.get("hourly_cost")
            elif "rate" in value:
                value = value.get("rate")
            else:
                raise CostingInputError(
                    f"machine_rates.{pool_name} 对象需包含 hourly_cost"
                )
        parsed[pool_name] = _decimal(value, f"machine_rates.{pool_name}")
    return parsed


RateValues = Tuple[
    str,
    Dict[str, Optional[Decimal]],
    Optional[Decimal],
    Optional[Decimal],
    Optional[Decimal],
    List[Dict[str, Any]],
    str,
    Optional[Decimal],
    Optional[Decimal],
]


def _rates_values(
    rates: Mapping[str, Any],
) -> Tuple[RateValues, Optional[Decimal], Optional[Decimal]]:
    currency = rates.get("currency", "CNY")
    currency = _label(currency, "currency")
    labor_raw = rates.get("labor")
    if labor_raw is None:
        labor_raw = {}
    if not isinstance(labor_raw, Mapping):
        raise CostingInputError("labor 必须是对象")
    hourly_key = "hourly_rate" if "hourly_rate" in labor_raw else "hourly_cost"
    labor_hours = _decimal(labor_raw.get("hours"), "labor.hours")
    labor_rate = _decimal(labor_raw.get(hourly_key), f"labor.{hourly_key}")
    labor_actual = _decimal(labor_raw.get("actual_payment"), "labor.actual_payment")

    expenses_raw = rates.get("expenses", [])
    if expenses_raw is None:
        expenses_raw = []
    if not isinstance(expenses_raw, list):
        raise CostingInputError("expenses 必须是数组")
    expenses: List[Dict[str, Any]] = []
    for index, item in enumerate(expenses_raw):
        prefix = f"expenses[{index}]"
        if not isinstance(item, Mapping):
            raise CostingInputError(f"{prefix} 必须是对象")
        name = _label(item.get("name"), f"{prefix}.name")
        expenses.append(
            {
                "name": name,
                "budget": _decimal(item.get("budget"), f"{prefix}.budget"),
                "actual": _decimal(
                    item.get("actual_payment"), f"{prefix}.actual_payment"
                ),
            }
        )

    platform_fee = _decimal(
        rates.get("platform_fee_rate"),
        "platform_fee_rate",
        maximum=Decimal("0.999999999999999999"),
    )
    margin_key = (
        "target_gross_margin_rate"
        if "target_gross_margin_rate" in rates
        else "target_margin_rate"
    )
    target_margin = _decimal(
        rates.get(margin_key),
        margin_key,
        maximum=Decimal("0.999999999999999999"),
    )
    quote_basis = rates.get("quote_basis", "gross")
    if quote_basis not in ("gross", "net"):
        raise CostingInputError("quote_basis 只能是 gross 或 net")
    negotiated = _decimal(rates.get("negotiated_quote"), "negotiated_quote")
    received = _decimal(rates.get("actual_received"), "actual_received")
    return (
        (
            currency,
            _machine_rates(rates),
            labor_hours,
            labor_rate,
            labor_actual,
            expenses,
            quote_basis,
            platform_fee,
            target_margin,
        ),
        negotiated,
        received,
    )


def _append_gap(gaps: List[str], text: str) -> None:
    if text not in gaps:
        gaps.append(text)


def _sum_money(values: Sequence[Decimal]) -> Decimal:
    return _money(sum(values, ZERO))


def _optional_money(value: Optional[Decimal], currency: str) -> str:
    return _money_text(value, currency) if value is not None else "待补"


def build_quote(order_id: str, stats: dict, rates_path: Path) -> str:
    """Build a Chinese Markdown costing report from explicit inputs only.

    ``rates_path`` is read-only.  The canonical rate-sheet shape is documented
    in ``references/costing.md`` and the blank template in ``templates/rates.json``.
    A missing value is never silently converted to zero; a literal ``0`` is
    preserved as an explicit zero.
    """

    order = _label(order_id, "order_id")
    if not isinstance(rates_path, Path):
        try:
            rates_path = Path(rates_path)
        except TypeError:
            raise CostingInputError("rates_path 必须是 pathlib.Path 或可转换路径")
    jobs = _parse_jobs(stats)
    rates = _read_rates(rates_path)
    (
        (
            currency,
            machine_rates,
            labor_hours,
            labor_rate,
            labor_actual,
            expenses,
            quote_basis,
            platform_fee,
            target_margin,
        ),
        negotiated,
        received,
    ) = _rates_values(rates)

    budget_lines: List[Tuple[str, Decimal]] = []
    actual_lines: List[Tuple[str, Decimal]] = []
    paid_lines: List[Tuple[str, Decimal]] = []
    budget_gaps: List[str] = []
    actual_gaps: List[str] = []
    paid_gaps: List[str] = []
    render_rows: List[Dict[str, Any]] = []

    for job in jobs:
        rate_known = (
            job["pool"] in machine_rates and machine_rates[job["pool"]] is not None
        )
        rate = machine_rates.get(job["pool"])
        budget_value: Optional[Decimal] = None
        actual_value: Optional[Decimal] = None
        if job["done"] == 0:
            status = "无有效帧，未计入机时"
        else:
            status = ""
            if job["estimated"] is None:
                _append_gap(
                    budget_gaps,
                    f"镜头 {job['id']}：缺 estimated_total_seconds，预算机时无法计算",
                )
            elif not rate_known:
                _append_gap(
                    budget_gaps,
                    f"镜头 {job['id']}：缺池 {job['pool']} 的机器小时内部成本，预算机时无法计算",
                )
            else:
                budget_value = _money(job["estimated"] / Decimal("3600") * rate)
                budget_lines.append((f"机器·{job['id']}（预算）", budget_value))

            if job["measured"] is None:
                _append_gap(
                    actual_gaps,
                    f"镜头 {job['id']}：缺 measured_seconds，实测机时无法计算",
                )
            elif not rate_known:
                _append_gap(
                    actual_gaps,
                    f"镜头 {job['id']}：缺池 {job['pool']} 的机器小时内部成本，实测机时无法计算",
                )
            else:
                actual_value = _money(job["measured"] / Decimal("3600") * rate)
                actual_lines.append((f"机器·{job['id']}（实测）", actual_value))

        render_rows.append(
            {
                "id": job["id"],
                "pool": job["pool"],
                "frames": f"{job['done']}/{job['frames']}",
                "estimated": _number(job["estimated"]),
                "measured": _number(job["measured"]),
                "rate": _money_text(rate, currency) + "/h"
                if rate is not None
                else "待补",
                "budget": _optional_money(budget_value, currency),
                "actual": _optional_money(actual_value, currency),
                "status": status,
            }
        )

    if labor_hours is None or labor_rate is None:
        missing = []
        if labor_hours is None:
            missing.append("labor.hours")
        if labor_rate is None:
            missing.append("labor.hourly_rate")
        _append_gap(budget_gaps, "人工预算：缺 " + "、".join(missing))
    else:
        labor_budget = _money(labor_hours * labor_rate)
        budget_lines.append(("人工（预算）", labor_budget))
    if labor_actual is None:
        _append_gap(paid_gaps, "人工实际支付：缺 labor.actual_payment")
        _append_gap(actual_gaps, "人工实际支付：缺 labor.actual_payment")
    else:
        actual_lines.append(("人工（已付）", _money(labor_actual)))
        paid_lines.append(("人工", _money(labor_actual)))

    for item in expenses:
        if item["budget"] is None:
            _append_gap(budget_gaps, f"费用 {item['name']}：缺 budget")
        else:
            value = _money(item["budget"])
            budget_lines.append((f"费用·{item['name']}（预算）", value))
        if item["actual"] is None:
            _append_gap(paid_gaps, f"费用 {item['name']}：缺 actual_payment")
            _append_gap(actual_gaps, f"费用 {item['name']}：缺 actual_payment")
        else:
            value = _money(item["actual"])
            actual_lines.append((f"费用·{item['name']}（已付）", value))
            paid_lines.append((f"费用·{item['name']}", value))

    budget_complete = not budget_gaps
    actual_complete = not actual_gaps
    paid_complete = not paid_gaps
    known_budget = _sum_money([value for _, value in budget_lines])
    known_actual = _sum_money([value for _, value in actual_lines])
    known_paid = _sum_money([value for _, value in paid_lines])
    budget_total = known_budget if budget_complete else None

    quote_gaps: List[str] = []
    if budget_total is None:
        _append_gap(quote_gaps, "拟报价：预算成本项不完整，不能形成底价")
    if target_margin is None:
        _append_gap(quote_gaps, "拟报价：缺 target_gross_margin_rate")
    if quote_basis == "gross" and platform_fee is None:
        _append_gap(quote_gaps, "拟报价：按 gross 报价时缺 platform_fee_rate")

    required_net: Optional[Decimal] = None
    required_quote: Optional[Decimal] = None
    if budget_total is not None and target_margin is not None:
        required_net = _money(budget_total / (Decimal("1") - target_margin))
        if quote_basis == "net":
            required_quote = required_net
        elif platform_fee is not None:
            required_quote = _money(required_net / (Decimal("1") - platform_fee))

    negotiated_net: Optional[Decimal] = None
    negotiated_fee: Optional[Decimal] = None
    if negotiated is not None:
        if quote_basis == "net":
            negotiated_net = _money(negotiated)
            if platform_fee is not None:
                gross_equivalent = _money(negotiated / (Decimal("1") - platform_fee))
                negotiated_fee = _money(gross_equivalent - negotiated)
        elif platform_fee is not None:
            negotiated_fee = _money(negotiated * platform_fee)
            negotiated_net = _money(negotiated - negotiated_fee)
        elif received is not None:
            _append_gap(
                quote_gaps,
                "回款差额：谈定报价按 gross 录入但缺 platform_fee_rate",
            )

    quote_delta: Optional[Decimal] = None
    if required_quote is not None and negotiated is not None:
        quote_delta = _money(negotiated - required_quote)

    expected_receivable: Optional[Decimal] = None
    if received is not None and negotiated_net is not None:
        expected_receivable = _money(negotiated_net - received)

    all_gaps = budget_gaps + actual_gaps + paid_gaps + quote_gaps
    deduped_gaps: List[str] = []
    for gap in all_gaps:
        _append_gap(deduped_gaps, gap)

    basis_text = (
        "gross：谈定/拟定报价是平台扣点前的客户报价，目标毛利率按扣点后的净回款计算"
        if quote_basis == "gross"
        else "net：谈定/拟定报价是平台扣点后的净额；平台扣点不再从该输入额重复扣除"
    )
    lines = [
        f"# {order} 报价与实测成本报告",
        "",
        "> 本报告只使用输入的渲染统计和私有费率表；缺失价格不按零计算。",
        "",
        "## 口径",
        "",
        f"- 金额单位：{currency}；每个成本项先按 0.01 货币单位 `ROUND_HALF_UP` 舍入，再求和。",
        "- 预算成本 = 估算总机秒×池机器小时内部成本 + 人工预算 + 费用预算。",
        "- 实测成本 = 当前成功帧实测机秒×池机器小时内部成本 + 已填人工/费用实际支付；机器项是内部成本折算，不等同于现金支付。",
        "- 实际支付合计只汇总 `actual_payment`；预算、实测和实际支付是并列视图，不把同一项相加。",
        f"- {basis_text}；目标毛利率公式为 `(净回款－预算成本) / 净回款`。",
        f"- 当前平台扣点：{_percent_text(platform_fee)}；目标毛利率：{_percent_text(target_margin)}。",
        "",
        "## 渲染统计与机时成本",
        "",
        "|镜头|池|完成/总帧|估算总机秒|实测机秒|机器小时内部成本|预算机时成本|实测机时成本|备注|",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in render_rows:
        lines.append(
            "|{id}|{pool}|{frames}|{estimated}|{measured}|{rate}|{budget}|{actual}|{status}|".format(
                **row
            )
        )
    if not render_rows:
        lines.append("|（无镜头）|-|-|-|-|-|-|-|未提供 jobs|")

    lines.extend(
        [
            "",
            "## 人工与费用成本项",
            "",
            "|成本项|预算|实际支付|说明|",
            "|---|---:|---:|---|",
            "|人工|{}|{}|{} 小时 × {} / 小时；实际支付独立填写|".format(
                _money_text(
                    _money(labor_hours * labor_rate)
                    if labor_hours is not None and labor_rate is not None
                    else None,
                    currency,
                ),
                _money_text(labor_actual, currency),
                _number(labor_hours),
                _money_text(labor_rate, currency),
            ),
        ]
    )
    for item in expenses:
        lines.append(
            "|费用·{}|{}|{}|预算和实际支付分别录入，不重复相加|".format(
                item["name"],
                _money_text(item["budget"], currency),
                _money_text(item["actual"], currency),
            )
        )

    budget_display = (
        _money_text(budget_total, currency)
        if budget_total is not None
        else f"不可完整计算（已知预算小计 {_money_text(known_budget, currency)}；缺口不按零）"
    )
    actual_display = (
        _money_text(known_actual, currency)
        if actual_complete
        else f"不可完整计算（已知实测/已付小计 {_money_text(known_actual, currency)}）"
    )
    paid_display = (
        _money_text(known_paid, currency)
        if paid_complete
        else f"不可完整计算（已知实际支付 {_money_text(known_paid, currency)}）"
    )
    proposed_display = (
        _money_text(required_quote, currency)
        if required_quote is not None
        else "不可计算（见缺口；不输出零报价）"
    )
    negotiated_display = (
        _money_text(negotiated, currency)
        if negotiated is not None
        else "未提供（可选）"
    )
    delta_display = (
        _money_text(quote_delta, currency)
        if quote_delta is not None
        else "不可比较（需同时有完整拟报价和谈定报价）"
    )
    lines.extend(
        [
            "",
            "## 汇总",
            "",
            "|项目|结果|",
            "|---|---:|",
            f"|预算成本底价（完整预算成本）|{budget_display}|",
            f"|已知预算成本小计|{_money_text(known_budget, currency)}|",
            f"|实测/已付成本（非现金口径）|{actual_display}|",
            f"|实际支付合计（仅 actual_payment）|{paid_display}|",
            f"|拟报价（{quote_basis}）|{proposed_display}|",
            f"|谈定报价（{quote_basis}）|{negotiated_display}|",
            f"|拟报价差额（谈定－拟定）|{delta_display}|",
            f"|拟报价对应净回款|{_money_text(required_net, currency) if required_net is not None else '待补'}|",
            f"|谈定报价对应净回款|{_money_text(negotiated_net, currency) if negotiated_net is not None else '待补'}|",
            f"|实收回款|{_money_text(received, currency) if received is not None else '未提供'}|",
            f"|应收差额（净预期－实收）|{_money_text(expected_receivable, currency) if expected_receivable is not None else '不可计算'}|",
        ]
    )
    lines.extend(["", "## 缺口与限制", ""])
    if deduped_gaps:
        lines.extend(f"- {gap}" for gap in deduped_gaps)
    else:
        lines.append("- 无；当前输入项完整。")
    lines.extend(
        [
            "- 本报告不代表市场价、税务结论或平台最终结算；费率和实际回款须以私有记录及凭证复核。",
            "",
            "## 与 settlement.md 的对接",
            "",
            "- 将本报告中的谈定报价作为订单的合同/销售额输入，将平台扣点作为代扣费用；不要把本报告的预算成本或内部机时成本写成回款。",
            "- `actual_received` 只表示已填的实际回款，用于和谈定报价扣点后的净预期比较；未填时保留待核，不当作 0。",
            "- 私有费率表应留在私有目录；共享盘和结算台账只记录按 settlement.md 核实后的订单、代扣、流水和到账，不复制费率表。",
        ]
    )
    return "\n".join(lines) + "\n"


def _cli(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="从渲染统计和私有费率表生成报价成本 Markdown"
    )
    parser.add_argument("report_json", type=Path, help="渲染统计 JSON 路径")
    parser.add_argument("rates_json", type=Path, help="私有费率表 JSON 路径")
    parser.add_argument("--order", required=True, help="订单号")
    args = parser.parse_args(argv)
    try:
        try:
            stats = json.loads(args.report_json.read_text(encoding="utf-8"))
        except OSError as exc:
            raise CostingInputError(f"无法读取报告 JSON：{args.report_json}（{exc}）")
        except json.JSONDecodeError as exc:
            raise CostingInputError(
                f"报告不是合法 JSON：{args.report_json}（{exc.msg}）"
            )
        print(build_quote(args.order, stats, args.rates_json), end="")
    except CostingInputError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
