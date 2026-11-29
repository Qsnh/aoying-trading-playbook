#!/usr/bin/env python3
"""拉熬鹰最新的仓位、成交和推文，回答"他现在拿着什么""他为什么这么做"。

数据源（都不需要登录）：
  - 币安带单号公开接口：账户概况、逐笔成交、平仓记录
  - qwer23.com 的推文镜像接口：他在 X（@thankUcrypto）上的发言。这是第三方镜像，引用时要说明来源
用法：
  python3 aoying_feed.py                    # 账户概况 + 近 7 天的订单 + 窗口内净持仓 + 最近 20 条推文
  python3 aoying_feed.py --days 3 --tweets 40
  python3 aoying_feed.py --history 30       # 再加最近 30 笔平仓记录
  python3 aoying_feed.py --symbol NVDA      # 只看某个品种的订单
"""
import argparse, datetime, json, ssl, subprocess, time, urllib.request
from collections import defaultdict

PORTFOLIO = "5075281354358777856"
BAPI = "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade"
TWEETS = "https://qwer23.com/api/ao-ying/x-posts"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36"
BJ = datetime.timezone(datetime.timedelta(hours=8))

USE_CURL = False  # 第一次遇到证书问题后，后续请求直接走 curl


def http(url, body=None):
    global USE_CURL
    headers = {"User-Agent": UA, "clienttype": "web", "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if not USE_CURL:
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            return json.load(urllib.request.urlopen(req, timeout=20))
        except (ssl.SSLError, urllib.error.URLError) as e:
            if "CERTIFICATE" not in str(e):
                raise
            USE_CURL = True  # 有些网络环境的代理会让 Python 证书校验失败，退回到系统 curl
    cmd = ["curl", "-s", "-m", "20", url] + sum((["-H", f"{k}: {v}"] for k, v in headers.items()), [])
    if data is not None:
        cmd += ["-d", data.decode()]
    return json.loads(subprocess.check_output(cmd))


def bapi(path, body=None):
    # 请求太快会返回 code 11012005（系统繁忙），等几秒重试
    for attempt in range(5):
        d = http(f"{BAPI}/{path}", body)
        if d.get("success"):
            return d["data"]
        time.sleep(2 + 2 * attempt)
    raise RuntimeError(f"币安接口一直失败: {path} {d.get('code')} {d.get('message')}")


def bj(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, BJ).strftime("%m-%d %H:%M")


def fills_since(cutoff_ms):
    """逐页拉成交，直到早于 cutoff。

    一张大单会被拆成几百笔成交，第一页常常只是同一单的零碎成交，所以必须翻页。
    不要对成交去重：同一毫秒、同价同量的成交是真实存在的，去重会把仓位算少。
    """
    rows, page = [], 1
    while True:
        lst = bapi("lead-portfolio/trade-history",
                   {"pageNumber": page, "pageSize": 100, "portfolioId": PORTFOLIO}).get("list") or []
        rows += [r for r in lst if r["time"] >= cutoff_ms]
        if not lst or lst[-1]["time"] < cutoff_ms:
            return rows
        page += 1
        time.sleep(1.2)


ACTION = {("LONG", "BUY"): "开多", ("LONG", "SELL"): "平多", ("SHORT", "SELL"): "开空", ("SHORT", "BUY"): "平空"}


def to_orders(fills):
    """把 2 分钟内同品种同动作的连续成交合成一张"订单"，和带单页面上的显示方式一致。"""
    orders = []
    for f in sorted(fills, key=lambda r: r["time"]):
        act = ACTION.get((f["positionSide"], f["side"]), f["side"])
        last = orders[-1] if orders else None
        if last and last["symbol"] == f["symbol"] and last["action"] == act and f["time"] - last["end"] <= 120e3:
            o = last
        else:
            o = dict(symbol=f["symbol"], action=act, side=f["positionSide"], start=f["time"], qty=0.0, notional=0.0, pnl=0.0, fills=0)
            orders.append(o)
        o["end"] = f["time"]
        o["qty"] += f["qty"]
        o["notional"] += f["quantity"]
        o["pnl"] += f["realizedProfit"]
        o["fills"] += 1
    for o in orders:
        o["avg"] = o["notional"] / o["qty"] if o["qty"] else 0
    return orders


def net_positions(orders):
    """窗口内开仓量减平仓量。为正说明窗口内开的仓还没平完，大概率仍在持有。"""
    pos = defaultdict(lambda: dict(open_qty=0.0, open_notional=0.0, close_qty=0.0))
    for o in orders:
        p = pos[(o["symbol"], o["side"])]
        if o["action"] in ("开多", "开空"):
            p["open_qty"] += o["qty"]
            p["open_notional"] += o["notional"]
        else:
            p["close_qty"] += o["qty"]
    return pos


def tweets(n):
    seen, out, offset = set(), [], 0
    while len(out) < n and offset < 600:
        posts = http(f"{TWEETS}?limit=30&offset={offset}").get("posts") or []
        if not posts:
            break
        for p in posts:
            key = (p.get("postedAt"), (p.get("text") or "")[:40])  # 镜像分页有重叠，按时间+开头去重
            if key not in seen:
                seen.add(key)
                out.append(p)
        offset += 30
        time.sleep(0.5)
    out.sort(key=lambda p: p["postedAt"], reverse=True)
    return out[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=7, help="成交回看天数")
    ap.add_argument("--tweets", type=int, default=20, help="推文条数，0 表示不拉")
    ap.add_argument("--history", type=int, default=0, help="附带最近 N 笔平仓记录")
    ap.add_argument("--symbol", help="只看某个品种，例如 NVDA")
    args = ap.parse_args()

    d = bapi(f"lead-portfolio/detail?portfolioId={PORTFOLIO}")
    equity = float(d["marginBalance"])
    print(f"# 熬鹰带单号（{datetime.datetime.now(BJ):%Y-%m-%d %H:%M} 北京时间）")
    print(f"- 保证金余额 {equity/1e4:.1f} 万U，带单规模 {float(d['aumAmount'])/1e4:.0f} 万U，"
          f"跟单人数 {d['currentCopyCount']}/{d['maxCopyCount']}，跟单者累计盈亏 {float(d['copierPnl'])/1e4:.0f} 万U，状态 {d['status']}")
    print(f"- 简介：{(d.get('description') or '').strip()}")
    print("- 当前持仓不公开，只能从成交记录推算\n")

    cutoff = int((time.time() - args.days * 86400) * 1000)
    fills = fills_since(cutoff)
    if args.symbol:
        fills = [f for f in fills if f["symbol"].upper().startswith(args.symbol.upper())]
    orders = to_orders(fills)
    print(f"## 近 {args.days:g} 天的订单（{len(fills)} 笔成交合成 {len(orders)} 单，新的在上）")
    print("| 时间 | 品种 | 动作 | 数量 | 均价 | 名义(U) | 已实现盈亏(U) |")
    print("|---|---|---|---|---|---|---|")
    for o in reversed(orders):
        print(f"| {bj(o['start'])} | {o['symbol']} | {o['action']} | {o['qty']:,.2f} | {o['avg']:,.4g} | {o['notional']:,.0f} | {o['pnl']:,.0f} |")

    print("\n## 窗口内净持仓（开仓量 − 平仓量）")
    for (sym, side), p in net_positions(orders).items():
        net = p["open_qty"] - p["close_qty"]
        if net > 1e-9:
            avg = p["open_notional"] / p["open_qty"]
            print(f"- {sym} {'多' if side == 'LONG' else '空'}：净 {net:,.2f}，开仓均价约 {avg:,.4g}，"
                  f"名义约 {net*avg/1e4:.1f} 万U，约为保证金的 {net*avg/equity:.2f} 倍 → 大概率仍在持有")
        elif net < -1e-9:
            print(f"- {sym} {'多' if side == 'LONG' else '空'}：窗口内平掉的比开的多，有仓位开在窗口之前，加大 --days 再看")

    if args.history:
        hist, page = [], 1
        while len(hist) < args.history:
            lst = bapi("lead-portfolio/position-history",
                       {"pageNumber": page, "pageSize": 30, "portfolioId": PORTFOLIO, "sort": "OPENING"}).get("list") or []
            if not lst:
                break
            hist += lst
            page += 1
            time.sleep(1.2)
        print(f"\n## 最近 {min(len(hist), args.history)} 笔平仓")
        print("| 开仓 | 平仓 | 品种 | 方向 | 开仓均价 | 平仓均价 | 名义(万U) | 盈亏(万U) | 杠杆 |")
        print("|---|---|---|---|---|---|---|---|---|")
        for x in hist[:args.history]:
            print(f"| {bj(x['opened'])} | {bj(x['closed'])} | {x['symbol']} | {x['side']} | {x['avgCost']:,.4g} | "
                  f"{x['avgClosePrice']:,.4g} | {x['maxOpenInterest']*x['avgCost']/1e4:.1f} | {x['closingPnl']/1e4:.2f} | {x['leverage']}x |")

    if args.tweets:
        print(f"\n## 最近 {args.tweets} 条推文（来源 qwer23.com 镜像，北京时间）")
        for p in tweets(args.tweets):
            t = datetime.datetime.fromisoformat(p["postedAt"].replace("Z", "+00:00")).astimezone(BJ)
            print(f"- {t:%m-%d %H:%M}｜{(p.get('text') or '').strip().replace(chr(10), ' / ')}")


if __name__ == "__main__":
    main()
