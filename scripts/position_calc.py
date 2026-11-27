#!/usr/bin/env python3
"""合约仓位计算：实际杠杆、浮盈亏占本金比例、估算爆仓价、加仓或止损后的变化。

页面上设置的“15x”不代表风险，真正的风险看“名义仓位 ÷ 本金”和爆仓价离现价有多远。
爆仓价按 USDT 本位线性合约估算，维持保证金率默认 0.5%，忽略手续费和资金费，误差在一两个百分点以内。

用法：
  # 全仓：本金 5000U，1690 空了 30000U 名义，现价 1733
  python3 position_calc.py --equity 5000 --side short --entry 1690 --notional 30000 --price 1733
  # 看加仓 10000U 后的变化，和 1760 止损的结果
  python3 position_calc.py --equity 5000 --side short --entry 1690 --notional 30000 --price 1733 --add 10000 --stop 1760
  # 逐仓：只拿 1000U 保证金开仓
  python3 position_calc.py --equity 5000 --margin 1000 --side long --entry 60000 --notional 5000 --price 59000
"""
import argparse


def liq_price(side, entry, qty, collateral, mmr):
    # 亏损吃掉 (抵押 - 维持保证金) 时爆仓
    if side == "long":
        return (entry * qty - collateral) / (qty * (1 - mmr))
    return (entry * qty + collateral) / (qty * (1 + mmr))


def report(title, side, entry, qty, price, equity, collateral, mmr):
    notional_now = qty * price
    pnl = (price - entry) * qty if side == "long" else (entry - price) * qty
    liq = liq_price(side, entry, qty, collateral, mmr)
    dist = (liq / price - 1) * 100 if side == "short" else (1 - liq / price) * 100
    lev = notional_now / (equity + pnl) if equity + pnl > 0 else float("inf")
    print(f"## {title}")
    print(f"- 持仓：{'多' if side == 'long' else '空'} {qty:.6g} 张(币)，均价 {entry:.6g}，名义 {notional_now:,.0f}U")
    print(f"- 浮盈亏：{pnl:+,.0f}U，占本金 {pnl / equity * 100:+.1f}%（价格变动 {((price / entry - 1) * 100):+.2f}%）")
    print(f"- 实际杠杆（名义 ÷ 当前权益）：{lev:.1f}x")
    print(f"- 估算爆仓价：{liq:.6g}，离现价 {dist:.1f}%" + ("  ⚠️ 不到 10%，属于赌博区间" if dist < 10 else ""))
    flags = []
    if lev > 5:
        flags.append("实际杠杆超过 5 倍（熬鹰公开规则：BTC/ETH 不超过 5x）")
    if pnl < 0 and -pnl / equity >= 0.2:
        flags.append("亏损已超过本金 20%，按他的说法这已经是在扛单，应强制处理")
    for f in flags:
        print(f"- ⚠️ {f}")
    print()
    return pnl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity", type=float, required=True, help="账户本金（全仓时就是全部权益）")
    ap.add_argument("--margin", type=float, help="逐仓保证金；不填按全仓处理")
    ap.add_argument("--side", choices=["long", "short"], required=True)
    ap.add_argument("--entry", type=float, required=True)
    ap.add_argument("--notional", type=float, required=True, help="开仓名义价值 USDT")
    ap.add_argument("--price", type=float, required=True, help="现价")
    ap.add_argument("--add", type=float, help="假设在现价加仓的名义 USDT")
    ap.add_argument("--stop", type=float, help="止损价，计算止损后的亏损")
    ap.add_argument("--mmr", type=float, default=0.005, help="维持保证金率，默认 0.5%")
    a = ap.parse_args()

    collateral = a.margin if a.margin else a.equity
    qty = a.notional / a.entry
    report("当前仓位", a.side, a.entry, qty, a.price, a.equity, collateral, a.mmr)

    if a.add:
        q2 = a.add / a.price
        new_entry = (a.entry * qty + a.price * q2) / (qty + q2)
        report(f"在 {a.price:g} 加仓 {a.add:,.0f}U 之后", a.side, new_entry, qty + q2, a.price, a.equity, collateral, a.mmr)
        print("提醒：给亏损单加仓摊成本，会同时抬高杠杆、拉近爆仓价，不符合“错了先认错”的原则。\n")

    if a.stop:
        loss = (a.stop - a.entry) * qty if a.side == "long" else (a.entry - a.stop) * qty
        print(f"## 在 {a.stop:g} 止损")
        print(f"- 结果：{loss:+,.0f}U，占本金 {loss / a.equity * 100:+.1f}%")


if __name__ == "__main__":
    main()
