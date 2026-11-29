# aoying-trading-playbook（熬鹰交易思路）

一个 Claude Code skill。它把币安带单员“熬鹰资本”（X: @thankUcrypto）的交易思路整理成一套分析流程，用来回答这几类问题：

- 现在 BTC/ETH/山寨/美股永续该做多还是做空
- 英伟达、美光、海力士、闪迪出了消息，财报、听证、特朗普表态，这些事件怎么交易
- 某个位置能不能开仓，仓位开多大
- 错了怎么认错、要不要翻向
- 熬鹰现在拿着什么仓位、他为什么开这单
- 复盘自己的某一笔合约单

框架来自三部分：
- 他在币安带单号上的 107 笔平仓记录和逐笔成交（2026-07-31 至 11-28）
- 他本人的推文和语录
- 他 11/29 的自述总结，已逐条和交割单核对

核心有六点：
- 情绪和事件驱动
- 美股事件链：盯住存储链、英伟达和黄仁勋、特朗普表态这几条会连续出消息的线，按节点交易，哪里反应最大做哪里
- 趋势确认后再重仓
- 下跌趋势里反弹做空，上涨趋势里回调做多
- 看错立刻翻向
- 用美股 AI 链做 BTC 的领先信号

分析的最后输出一张“交易计划卡”。

## 目录

```
SKILL.md                    # 分流、美股事件链、分析流程、规则、输出模板
references/evidence.md      # 成交统计、关键案例时间线、自述核对、他的原话
scripts/market_snapshot.py  # 行情快照（OKX 公开接口，免 API Key），支持 --at 复盘
scripts/position_calc.py    # 实际杠杆、爆仓价、加仓/止损后的变化
scripts/aoying_feed.py      # 他的带单号概况、按订单合并的成交、推算持仓、最新推文
```

## 安装

```bash
git clone git@github.com:Qsnh/aoying-trading-playbook.git ~/.claude/skills/aoying-trading-playbook
```

安装后，在 Claude Code 里问“现在大饼该空还是多”“用熬鹰的思路看下 NVDA”，就会触发这个 skill。

## 脚本单独使用

所有脚本都只依赖 Python 3 标准库。遇到证书问题时会自动改用系统里的 curl。

```bash
python3 scripts/market_snapshot.py                          # 默认 BTC ETH HYPE + NVDA/MU/SNDK/SKHYNIX
python3 scripts/market_snapshot.py BTC ETH --stocks NVDA,AMD
python3 scripts/market_snapshot.py BTC ETH --at "2026-11-05 03:00"   # 复盘某个北京时间点
python3 scripts/position_calc.py --equity 10000 --side short --entry 160 --notional 2700 --price 160 --stop 172
python3 scripts/aoying_feed.py --days 7 --tweets 20                # 他最近的订单、推算持仓、推文
```

## 免责声明

这是对一个交易员行为的总结，不是回测验证过的策略。样本只有几个月、一百多笔交易。合约交易可能亏光本金，本项目内容仅供学习参考，不构成投资建议。
