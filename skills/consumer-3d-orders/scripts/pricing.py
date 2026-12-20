"""One-currency margin simulator for an individual remote commission."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

CENT = Decimal("0.01")
ZERO = Decimal("0")


def number(x, name, *, fraction=False, amount=False):
    if x is None:
        return None
    if (
        isinstance(x, bool)
        or not isinstance(x, (int, float, str))
        or not re.fullmatch(r"\d{1,12}(?:\.\d{1,8})?", str(x))
    ):
        raise ValueError(f"{name} 应为非负十进制数，未知写 null")
    try:
        d = Decimal(str(x))
    except InvalidOperation:
        raise ValueError(name) from None
    if fraction and d >= 1:
        raise ValueError(f"{name} 用小于 1 的小数表示")
    if amount and d != money(d):
        raise ValueError(f"{name} 金额最多两位小数")
    return d


def money(v):
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def show(v):
    return None if v is None else f"{money(v):.2f}"


def assess(p):
    if not isinstance(p, dict):
        raise ValueError("pricing 应为对象")
    ccy = p["currency"]
    if not isinstance(ccy, str) or not re.fullmatch(r"[A-Z]{3}", ccy):
        raise ValueError("币种请填写三字母代码；本工具按两位小数报价")
    fields = {
        "hours": "建模工时",
        "revision_hours": "沟通改稿工时",
        "hourly": "内部时薪",
        "direct": "其他成本",
        "rate": "平台比例",
        "minimum": "最低佣金",
        "fixed": "固定扣费",
        "target_margin": "目标毛利率",
        "cap": "佣金封顶",
        "budget": "预算上限或拟报价",
        "payout": "分摊提现及换汇费",
    }
    vals = {
        k: number(
            p.get(k),
            k,
            fraction=k in ("rate", "target_margin"),
            amount=k not in ("hours", "revision_hours", "rate", "target_margin"),
        )
        for k in fields
    }
    gaps = [
        v for k, v in fields.items() if vals[k] is None and k not in ("budget", "cap")
    ]
    if "cap" not in p:
        gaps.append("封顶规则")
    if (
        vals["cap"] is not None
        and vals["minimum"] is not None
        and vals["cap"] < vals["minimum"]
    ):
        raise ValueError("佣金封顶不能低于最低扣费")
    result = dict(
        currency=ccy,
        gaps=gaps,
        budget=show(vals["budget"]),
        hours=None,
        cost=None,
        minimum_quote=None,
        platform_commission=None,
        after_commission=None,
        fee=None,
        net=None,
        profit=None,
        net_hourly_after_direct=None,
        max_whole_minutes=None,
        margin_pct=None,
        meets_target=None,
    )
    if p.get("fee_checked") is not True:
        gaps.append("接单页费率待核")
    if vals["hours"] is not None and vals["revision_hours"] is not None:
        hours = vals["hours"] + vals["revision_hours"]
        result["hours"] = str(hours)
        if vals["hourly"] is not None and vals["direct"] is not None:
            cost = money(hours * vals["hourly"] + vals["direct"])
            result["cost"] = show(cost)
    if any(vals[k] is None for k in ("rate", "minimum")) or "cap" not in p:
        return result

    def percentage(price):
        fee = max(vals["minimum"], money(price * vals["rate"]))
        if vals["cap"] is not None:
            fee = min(fee, vals["cap"])
        return fee

    if vals["budget"] is not None:
        fee = percentage(vals["budget"])
        result.update(
            platform_commission=show(fee), after_commission=show(vals["budget"] - fee)
        )
    if vals["fixed"] is None or vals["payout"] is None:
        return result

    def commission(price):
        return money(percentage(price) + vals["fixed"] + vals["payout"])

    def net(price):
        return price - commission(price)

    if vals["budget"] is not None:
        price = vals["budget"]
        result.update(fee=show(commission(price)), net=show(net(price)))
        if (
            vals["hourly"]
            and vals["direct"] is not None
            and vals["target_margin"] is not None
        ):
            # Conservative time budget before rounding the labour cost to cents.
            with localcontext() as ctx:
                ctx.prec = 48
                room = net(price) * (1 - vals["target_margin"]) - vals["direct"]
                result["max_whole_minutes"] = int(max(ZERO, room) * 60 / vals["hourly"])
        if result["cost"] is not None:
            profit = net(price) - cost
            result.update(
                profit=show(profit),
                margin_pct=show(100 * profit / net(price)) if net(price) > 0 else None,
                net_hourly_after_direct=show((net(price) - vals["direct"]) / hours)
                if hours
                else None,
            )
    if result["cost"] is None or vals["target_margin"] is None:
        return result
    if cost <= 0:
        gaps.append("总成本为零，复核人工和直接成本")
        return result

    def sufficient(price):
        return net(price) * (1 - vals["target_margin"]) >= cost

    # Find the first cent satisfying both nonlinear commission bounds.
    lo, hi = 0, 1
    with localcontext() as ctx:
        ctx.prec = 48
        while not sufficient(hi * CENT):
            hi *= 2
            if hi > 10**20:
                raise ValueError("报价量级异常，复核费率和成本")
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if sufficient(mid * CENT):
                hi = mid
            else:
                lo = mid
    result["minimum_quote"] = show(hi * CENT)
    if vals["budget"] is not None:
        result["meets_target"] = sufficient(vals["budget"])
    return result
