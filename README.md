# tickbt — tick 数据回测小工具

用 **tick 数据** 做回测的 Python 小工具：条件直接写成一行表达式，指标后面填数字就行。

```text
close > ma(5) and ma(5) > ma(20) and kdj_j(9,2,2) < 80
```

内置 20+ 常见指标，自己随便组合，不用写代码。

---

## 安装

```bash
pip install -r requirements.txt      # pandas numpy pyarrow(读 parquet 用)
pip install -e .
```

Python >= 3.9。

## 数据格式

一个 `parquet` 或 `csv` 文件，一行一笔 tick，至少有：

| 列 | 说明 |
|---|---|
| `datetime` | 时间，`2026-12-16 21:00:00.212` |
| `last` | 最新价 |
| `bid`, `ask` | 买一 / 卖一（可选，缺了用 `last` 代替） |
| `volume` | 当日累计成交量（可选，缺了当 0） |

上面是标准列名，下面这些别名也认：
`price / last_price`、`a1 / ask1 / ask_price1`、`b1 / bid1 / bid_price1`、`vol`。
`last <= 0` 的行会被丢掉。

`data/sample_tick.parquet` 是 2 天的合成 tick 样例（随机游走生成的模拟行情，不是真实数据；
57600 笔，2026-01-05 09:00 ~ 2026-01-06 15:00，列：datetime,last,a1,b1,volume）。
生成脚本：`python tools/gen_sample.py data/sample_tick.parquet`。

## 快速开始

```bash
# 看支持哪些指标
python -m tickbt indicators

# 跑一个双均线示例
python -m tickbt run --data data/sample_tick.parquet --config examples/ma_cross.json
```

输出：

```
笔数      : 8
胜率      : 12.5%
总点数    : -1672.0
净盈亏    : -1672.00
...
逐笔: trades.csv
```

`trades.csv` 每笔一行：`entry_time, exit_time, dir, entry_px, exit_px, points, pnl, reason, bars`。

## 自动回测报告

```bash
python -m tickbt report --data data/sample_tick.parquet --config examples/ma_cross.json --out report.html --title "双均线示例"
```

生成一份单文件 HTML（图表是内联 SVG，不联网、不依赖绘图库），包含：

1. 方法与数据口径（条件、止损、手续费、成交口径）
2. 关键绩效指标（净利、点数、笔数、胜率、最大回撤、盈利因子、夏普、卡玛、年化、最长连亏、正月…）+ 分月盈亏表
3. 累计净值与回撤曲线 + 分年明细
4. 月度收益热力图 + 最大回撤区间
5. 每笔盈亏分布直方图 + 分方向 / 分出场原因统计
6. 结论与风险提示

配置里可以加 `"capital": 20000` 给个本金（用于最大回撤%口径）。

## 条件怎么写

`entry_long` / `entry_short` / `exit_long` / `exit_short` 各写一个条件字符串，用
`and` / `or` / `not` 连起来，也可以用 `>` `<` `>=` `<=` `==`。

可以直接用的 K 线字段（都是**已收盘**的 K）：

```
open   high   low   close   volume   minute(当天第几分钟)   hour   weekday(0=周一)
```

指标就是「名字(数字)」，例如：

| 写法 | 含义 |
|---|---|
| `ma(5)` | 5 周期均线 |
| `ema(12)` | 12 周期 EMA |
| `rsi(14)` | RSI |
| `kdj_k(9,2,2)` / `kdj_d(...)` / `kdj_j(...)` | KDJ |
| `macd_dif(12,26,9)` / `macd_dea(...)` / `macd_hist(...)` | MACD（hist = 2×(DIF−DEA)） |
| `boll_mid(20,2)` / `boll_up(...)` / `boll_low(...)` | 布林带 |
| `atr(14)` / `adx(14)` / `pdi(14)` / `mdi(14)` | ATR / ADX / DI |
| `cci(14)` / `wr(14)` / `roc(12)` / `trix(12)` / `bias(6)` | 其它常见指标 |
| `obv()` / `hhv(20)` / `llv(20)` / `std(20)` / `wma(10)` / `sma(5)` | OBV / 区间最高最低 / 标准差 / 加权均线 |

例子：

```json
{
  "bar_minutes": 5,
  "point_value": 1,
  "fee": 0,
  "entry_long": "close > ma(5) and ma(5) > ma(20)",
  "entry_short": "close < ma(5) and ma(5) < ma(20)",
  "exit_long": "close < ma(20)",
  "exit_short": "close > ma(20)"
}
```

## 配置项

| 字段 | 默认 | 说明 |
|---|---|---|
| `bar_minutes` | 5 | K 线周期（分钟） |
| `point_value` | 1 | 一点多少钱（按该品种的合约乘数 / 最小变动价位） |
| `fee` | 0 | 每笔来回手续费（元） |
| `entry_long` | — | 做多条件（不写=不做多） |
| `entry_short` | — | 做空条件（不写=不做空） |
| `exit_long` / `exit_short` | — | 条件成立 → 下一笔 tick 平仓 |
| `stop_loss` | 0 | 固定止损，点数（0=关） |
| `take_profit` | 0 | 固定止盈，点数（0=关） |
| `trail` | 0 | 移动止损，点数（从持仓最高/最低回撤这么多就平） |
| `trail_start` | 0 | 移动止损启动门槛：浮盈 ≥ 这么多点才开始 |
| `max_bars` | 0 | 持仓超过 N 根 K 就平（时间止损，0=关） |
| `flat_times` | [] | 到这些时刻（如 `"14:55"`）立刻强平，且撤掉待进信号 |
| `start` / `end` | — | 只回测该时间段，如 `"2026-12-01"` |

## 回测口径

- **K 线**：标签 = 结束时刻；`ceil(tick 时间/周期)` 归到那一根，整点 tick 归新一根；`open=第一笔last, high=max(last), low=min(last), close=最后一笔last`。
- **信号**：只用已收盘 K 算 → **不会偷看未来**。
- **成交**：信号出现后，下一根 K 的**第一笔 tick** 按对手价成交（做多=卖一，做空=买一）。
- **止损/止盈/移动止损**：持仓期间**每笔 tick** 检查，触发就按当时对手价平。
- 一次只做一笔，不加仓、不反手。`fee` 按每笔来回扣一次；没有额外滑点（买卖已用盘口价）。
- 没有任何仓位的强制平仓（除 `flat_times` / 信号 / 止损外），最后一笔会在数据末尾平掉。

## 目录

```
tickbt/            包（data.py bars.py indicators.py engine.py cli.py report.py）
examples/          3 个示例条件：ma_cross.json  kdj_macd.json  boll_rsi.json
data/              2 天合成 tick 样例
tools/             合成样例生成脚本 gen_sample.py
tests/             smoke test:  python tests/test_smoke.py
```

## 免责声明

仅供研究与学习，回测不代表未来收益，不构成投资建议。
