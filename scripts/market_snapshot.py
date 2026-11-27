#!/usr/bin/env python3
"""用熬鹰的框架给行情拍一张快照：趋势阶段、进场位置、情绪拥挤度、美股 AI 链联动。

数据源：OKX 公开接口，无需 API Key。加密币和美股永续（NVDA/MU/SNDK/SKHYNIX…）都从这里取。
用法：
  python3 market_snapshot.py                 # 默认 BTC ETH HYPE + AI 链
  python3 market_snapshot.py BTC ETH SOL     # 自定义加密币
  python3 market_snapshot.py --stocks NVDA,MU,AMD --json
  python3 market_snapshot.py BTC ETH --at "2026-11-05 03:00"   # 复盘：看某个北京时间点的状态
"""
import argparse, json, ssl, subprocess, sys, time, urllib.request

BASE = "https://www.okx.com/api/v5"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131 Safari/537.36"


USE_CURL = False  # 第一次遇到证书问题后，后续请求直接走 curl，省掉每次失败重试的时间


def fetch(path, base=BASE):
    global USE_CURL
    url = base + path
    if USE_CURL:
        return json.loads(subprocess.check_output(["curl", "-s", "--retry", "3", "--retry-all-errors", "-A", UA, url]))
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return json.load(urllib.request.urlopen(req, timeout=20))
        except (ssl.SSLError, urllib.error.URLError) as e:
            # 有些网络环境的代理会让 Python 证书校验失败，退回到系统 curl
            if "CERTIFICATE" in str(e):
                USE_CURL = True
                out = subprocess.check_output(["curl", "-s", "--retry", "3", "--retry-all-errors", "-A", UA, url])
                return json.loads(out)
            time.sleep(1 + attempt)
    raise RuntimeError(f"请求失败: {url}")


AT_MS = None  # 复盘模式：只用这个时间点之前的 K 线


def _parse(data):
    return [dict(t=int(r[0]), o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4]), done=r[8] == "1") for r in data]


def candles(inst, bar, limit=300):
    if AT_MS is None:
        d = fetch(f"/market/candles?instId={inst}&bar={bar}&limit={limit}")
        if d.get("code") != "0" or not d["data"]:
            return None
        return _parse(d["data"])[::-1]  # OKX 返回新→旧，这里转成旧→新
    # 历史接口每页最多 100 根，用 after 往前翻页
    rows, after = [], AT_MS
    while len(rows) < limit:
        d = fetch(f"/market/history-candles?instId={inst}&bar={bar}&after={after}&limit=100")
        if d.get("code") != "0" or not d["data"]:
            break
        page = _parse(d["data"])
        rows += page
        after = page[-1]["t"]
        if len(page) < 100:
            break
    if not rows:
        return None
    rows = rows[::-1]
    # 复盘时间点所在的那根 K 线还没走完，标成未完成
    span = {"1H": 3600e3, "4H": 4 * 3600e3, "1Dutc": 86400e3}[bar]
    for r in rows:
        r["done"] = r["t"] + span <= AT_MS
    return rows


def ma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else None


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[-n - 1:-1], closes[-n:]):
        gains += max(b - a, 0)
        losses += max(a - b, 0)
    return 100.0 if losses == 0 else 100 - 100 / (1 + gains / losses)


def pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def analyze(inst):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:
        f1, f4, fh = ex.submit(candles, inst, "1Dutc"), ex.submit(candles, inst, "4H"), ex.submit(candles, inst, "1H", 200)
        d1, h4, h1 = f1.result(), f4.result(), fh.result()
    if not d1 or not h1:
        return {"inst": inst, "error": "无数据（品种不存在或接口受限）"}
    px = h1[-1]["c"]
    dc = [r["c"] for r in d1 if r["done"]]
    m20, m50, m120 = ma(dc, 20), ma(dc, 50), ma(dc, 120)
    m20_prev = ma(dc[:-5], 20)
    slope = pct(m20, m20_prev)
    if m50 and slope is not None:
        regime = "下跌趋势" if px < m50 and slope < 0 else "上涨趋势" if px > m50 and slope > 0 else "震荡/转换期"
    else:
        regime = "数据不足"
    w = h1[-168:]
    hi7, lo7 = max(r["h"] for r in w), min(r["l"] for r in w)
    pos7 = (px - lo7) / (hi7 - lo7) * 100 if hi7 > lo7 else 50
    d30 = d1[-31:-1]
    lo30, hi30 = min(r["l"] for r in d30), max(r["h"] for r in d30)
    # 拆股、合约面值调整会让均线失真（例如 SNDK 在 2026-11 出现过约 15 倍的跳变）
    jumps = [i for i in range(1, len(dc)) if dc[i] / dc[i - 1] > 2 or dc[i] / dc[i - 1] < 0.5]
    c1 = [r["c"] for r in h1]
    c4 = [r["c"] for r in h4] if h4 else []
    return {
        "inst": inst, "price": px,
        "ma20": m20, "ma50": m50, "ma120": m120, "high7d": hi7, "low7d": lo7,
        "regime": regime,
        "vs_ma20_pct": pct(px, m20), "vs_ma50_pct": pct(px, m50), "vs_ma120_pct": pct(px, m120),
        "ma20_slope_5d_pct": slope,
        "range7d_pos_pct": pos7,
        "chg_4h_pct": pct(px, c1[-5]), "chg_24h_pct": pct(px, c1[-25]), "chg_72h_pct": pct(px, c1[-73]) if len(c1) > 73 else None,
        "rsi_4h": rsi(c4), "rsi_1d": rsi(dc),
        "low30d": lo30, "high30d": hi30,
        "broke_30d_low": px < lo30, "broke_30d_high": px > hi30,
        "price_jump_warning": bool(jumps),
    }


def entry_hint(a):
    """把数据翻译成熬鹰框架里的“进场位置”标签。只是提示，不是信号。"""
    if "error" in a:
        return ""
    if a.get("price_jump_warning"):
        return "⚠️ 日线有疑似拆股/面值调整的跳变，均线和30日高低点失真，请手动看图"
    r, pos, c24, c4, rs = a["regime"], a["range7d_pos_pct"], a["chg_24h_pct"] or 0, a["chg_4h_pct"] or 0, a["rsi_4h"] or 50
    if r == "下跌趋势":
        if pos >= 60 or c24 >= 2 or c4 >= 2 or rs >= 65:
            return "下跌趋势中的反弹：空单的好位置"
        if pos <= 20 and rs <= 25:
            return "下跌趋势中的极端超跌：只适合小仓快进快出抢反弹，别追空"
        if pos <= 30:
            return "已经跌在低位：追空风险大，等反弹"
        return "中间位置：没有优势，等待"
    if r == "上涨趋势":
        if pos <= 40 or c24 <= -2 or rs <= 35:
            return "上涨趋势中的回调：多单的好位置"
        if pos >= 85 and rs >= 75:
            return "上涨趋势中的过热：别追多，也别重仓摸顶"
        return "中间位置：没有优势，等待"
    return "趋势未确认：只能轻仓试，错了就走"


def sentiment(ccy):
    out = {}
    try:
        fr = fetch(f"/public/funding-rate?instId={ccy}-USDT-SWAP")["data"][0]
        out["funding_rate_pct"] = float(fr["fundingRate"]) * 100
    except Exception:
        pass
    try:
        ls = fetch(f"/rubik/stat/contracts/long-short-account-ratio?ccy={ccy}&period=1D")["data"]
        out["long_short_ratio_now"] = float(ls[0][1])
        out["long_short_ratio_7d_avg"] = sum(float(x[1]) for x in ls[:7]) / min(7, len(ls))
    except Exception:
        pass
    try:
        oi = fetch(f"/rubik/stat/contracts/open-interest-volume?ccy={ccy}&period=1D")["data"]
        out["oi_chg_3d_pct"] = pct(float(oi[0][1]), float(oi[3][1]))
    except Exception:
        pass
    return out


def fear_greed():
    if AT_MS is not None:
        return None
    try:
        d = fetch("/fng/?limit=8", base="https://api.alternative.me")["data"]
        return {"now": int(d[0]["value"]), "label": d[0]["value_classification"], "7d_ago": int(d[-1]["value"])}
    except Exception:
        return None


def us_holiday(bj):
    """美股主要假期（按美东日期粗算，不含耶稣受难日）。感恩节次日只开半天，也算流动性薄。"""
    import datetime as dt
    et = (bj - dt.timedelta(hours=13)).date()  # 北京时间减 13 小时 ≈ 美东时间
    y = et.year

    def nth(month, weekday, n):  # 第 n 个星期几；n=-1 表示最后一个
        if n > 0:
            d = dt.date(y, month, 1)
            d += dt.timedelta((weekday - d.weekday()) % 7)
            return d + dt.timedelta(weeks=n - 1)
        d = dt.date(y, month + 1, 1) - dt.timedelta(1)
        return d - dt.timedelta((d.weekday() - weekday) % 7)
    thanks = nth(11, 3, 4)
    days = {dt.date(y, 1, 1), nth(1, 0, 3), nth(2, 0, 3), nth(5, 0, -1), dt.date(y, 6, 19), dt.date(y, 7, 4),
            nth(9, 0, 1), thanks, thanks + dt.timedelta(1), dt.date(y, 12, 24), dt.date(y, 12, 25)}
    return et in days


def fmt(v, nd=1, suffix=""):
    return "-" if v is None else f"{v:.{nd}f}{suffix}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("coins", nargs="*", default=["BTC", "ETH", "HYPE"])
    ap.add_argument("--stocks", default="NVDA,MU,SNDK,SKHYNIX", help="美股永续，逗号分隔；传空字符串跳过")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--at", help='复盘时间点（北京时间），如 "2026-11-05 03:00"')
    args = ap.parse_args()
    global AT_MS
    if args.at:
        import datetime as dt
        AT_MS = int((dt.datetime.strptime(args.at, "%Y-%m-%d %H:%M") - dt.timedelta(hours=8))
                    .replace(tzinfo=dt.timezone.utc).timestamp() * 1000)

    coins = [c.upper() for c in args.coins]
    stocks = [s.strip().upper() for s in args.stocks.split(",") if s.strip()]
    from concurrent.futures import ThreadPoolExecutor
    insts = [f"{c}-USDT-SWAP" for c in coins] + [f"{s}-USDT-SWAP" for s in stocks]
    with ThreadPoolExecutor(3) as ex:  # OKX 公共接口限频约 20 次/2 秒，别开太多线程
        rows = list(ex.map(analyze, insts))
    for r in rows:
        r["entry_hint"] = entry_hint(r)
    if "ETH" in coins and "BTC" in coins:
        eb = analyze("ETH-BTC")  # 现货 ETH/BTC 汇率
        eb["entry_hint"] = "汇率走强=ETH 比 BTC 强（反弹时更适合做多 ETH）；走弱=ETH 更弱（下跌时更适合空 ETH）"
        rows.append(eb)
    # 资金费率/多空比接口只给最近数据，复盘模式下跳过
    senti = {} if AT_MS else {c: sentiment(c) for c in coins if c in ("BTC", "ETH")}
    fg = fear_greed()
    ai = [r for r in rows if r["inst"].split("-")[0] in stocks and "error" not in r and not r.get("price_jump_warning")]
    ai_broken = [r["inst"].split("-")[0] for r in ai if r["broke_30d_low"]]
    ai_weak = [r["inst"].split("-")[0] for r in ai if r["regime"] == "下跌趋势"]
    ai_bounce = [r["inst"].split("-")[0] for r in ai if (r["chg_24h_pct"] or 0) >= 3]
    import datetime as dt
    now_ms = AT_MS or int(time.time() * 1000)
    bj = dt.datetime.fromtimestamp(now_ms / 1000, dt.timezone.utc) + dt.timedelta(hours=8)
    us_closed = bj.weekday() >= 5 or (bj.weekday() == 0 and bj.hour < 21) or us_holiday(bj)  # 粗略判断

    result = {"snapshot_time_beijing": bj.strftime("%Y-%m-%d %H:%M"), "replay": bool(AT_MS), "assets": rows,
              "sentiment": senti, "fear_greed": fg,
              "ai_chain": {"broke_30d_low": ai_broken, "in_downtrend": ai_weak, "bounce_24h_ge3pct": ai_bounce,
                           "valid": len(ai), "us_market_likely_closed": us_closed}}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    tag = "复盘快照" if AT_MS else "行情快照"
    print(f"# {tag}（北京时间 {result['snapshot_time_beijing']}，数据源 OKX）\n")
    print("| 品种 | 价格 | 趋势阶段 | 距MA20 | 距MA50 | MA20斜率5d | 7日区间位置 | 4h | 24h | 72h | RSI4h | RSI日 | 破30日低/高 | 进场位置提示 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "error" in r:
            print(f"| {r['inst']} | {r['error']} |" + " |" * 12)
            continue
        brk = "破低" if r["broke_30d_low"] else "破高" if r["broke_30d_high"] else "-"
        print(f"| {r['inst'].replace('-USDT-SWAP','')} | {r['price']:g} | {r['regime']} | {fmt(r['vs_ma20_pct'],1,'%')} | {fmt(r['vs_ma50_pct'],1,'%')} | "
              f"{fmt(r['ma20_slope_5d_pct'],1,'%')} | {fmt(r['range7d_pos_pct'],0,'%')} | {fmt(r['chg_4h_pct'],1,'%')} | {fmt(r['chg_24h_pct'],1,'%')} | "
              f"{fmt(r['chg_72h_pct'],1,'%')} | {fmt(r['rsi_4h'],0)} | {fmt(r['rsi_1d'],0)} | {brk} | {r['entry_hint']} |")
    print("\n## 关键价位")
    for r in rows:
        if "error" in r:
            continue
        g = lambda k: "-" if r.get(k) is None else f"{r[k]:.6g}"
        print(f"- {r['inst'].replace('-USDT-SWAP','')}: MA20 {g('ma20')}，MA50 {g('ma50')}，MA120 {g('ma120')}；"
              f"7日高/低 {g('high7d')} / {g('low7d')}；30日高/低 {g('high30d')} / {g('low30d')}")
    print("\n## 合约情绪（OKX）")
    if fg:
        print(f"- 恐慌贪婪指数：{fg['now']}（{fg['label']}），7天前 {fg['7d_ago']}")
    if AT_MS:
        print("- 复盘模式：资金费率、多空比、恐慌贪婪指数只有实时数据，已跳过")
    for c, s in senti.items():
        print(f"- {c}: 资金费率 {fmt(s.get('funding_rate_pct'),4,'%')}，多空人数比 {fmt(s.get('long_short_ratio_now'),2)}"
              f"（7日均 {fmt(s.get('long_short_ratio_7d_avg'),2)}），持仓量3日变化 {fmt(s.get('oi_chg_3d_pct'),1,'%')}")
    print("\n## 美股 AI 链（领先信号）")
    print(f"- 跌破30日低点：{', '.join(ai_broken) or '无'}；处于下跌趋势：{', '.join(ai_weak) or '无'}；"
          f"24h 反弹≥3%：{', '.join(ai_bounce) or '无'}（有效 {len(ai)} 只，数据失真的已剔除）")
    if us_closed:
        print("- ⚠️ 当前大概率是美股休市或半天交易时段（周末/假期），股票永续成交稀薄、正股复盘时可能跳空，领先信号参考价值下降")
    print("\n说明：趋势阶段 = 价格相对50日均线 + 20日均线5天斜率；7日区间位置 0%=7日最低，100%=7日最高。"
          "这些只是位置和状态的描述，事件和情绪要另外查。")


if __name__ == "__main__":
    main()
