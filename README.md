# aoying-trading-playbook（熬鹰交易思路）

一个 Claude Code skill。它把币安带单员“熬鹰资本”（X: @thankUcrypto）的交易思路整理成一套分析流程，用来回答这几类问题：

- 现在 BTC/ETH/山寨/美股永续该做多还是做空
- 某个位置能不能开仓，仓位开多大
- 错了怎么认错、要不要翻向
- 复盘自己的某一笔合约单

框架来自两部分：一是他 2026 年 7 月到 11 月在币安的 109 笔平仓记录和逐笔下单记录，二是他本人的推文和语录。核心有五点：
- 情绪和事件驱动
- 趋势确认后再重仓
- 下跌趋势里反弹做空，上涨趋势里回调做多
- 看错立刻翻向
- 用美股 AI 链做 BTC 的领先信号

分析的最后输出一张“交易计划卡”。

## 目录

```
SKILL.md                    # 分析流程、规则、输出模板
references/evidence.md      # 成交统计、关键案例时间线、他的原话
scripts/market_snapshot.py  # 行情快照（OKX 公开接口，免 API Key），支持 --at 复盘
scripts/position_calc.py    # 实际杠杆、爆仓价、加仓/止损后的变化
```

## 安装

```bash
git clone git@github.com:Qsnh/aoying-trading-playbook.git ~/.claude/skills/aoying-trading-playbook
```

安装后，在 Claude Code 里问“现在大饼该空还是多”“用熬鹰的思路看下 NVDA”，就会触发这个 skill。

## 脚本单独使用

两个脚本都只依赖 Python 3 标准库。遇到证书问题时会自动改用系统里的 curl。

```bash
python3 scripts/market_snapshot.py                          # 默认 BTC ETH HYPE + NVDA/MU/SNDK/SKHYNIX
python3 scripts/market_snapshot.py BTC ETH --stocks NVDA,AMD
python3 scripts/market_snapshot.py BTC ETH --at "2026-11-05 03:00"   # 复盘某个北京时间点
python3 scripts/position_calc.py --equity 10000 --side short --entry 160 --notional 2700 --price 160 --stop 172
```

## 免责声明

这是对一个交易员行为的总结，不是回测验证过的策略。样本只有几个月、一百多笔交易。合约交易可能亏光本金，本项目内容仅供学习参考，不构成投资建议。
