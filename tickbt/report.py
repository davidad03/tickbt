"""自动生成回测报告（tearsheet 风格的单文件 HTML，图表用内联 SVG，无第三方绘图依赖）。

用法::

    from tickbt import load_ticks
    from tickbt.report import build_report
    build_report(load_ticks("data/sample_EB_2026-12-17.parquet"),
                 {"bar_minutes": 5, ...}, out="report.html", title="EB 均线突破（M5）")
"""
from __future__ import annotations

import html as _html
import math
import os

import numpy as np
import pandas as pd

GREEN = "#c0392b"   # 中式配色：盈利红
LOSS = "#1f8a4c"
INK = "#1b222c"
GREY = "#777e88"


# ─────────────────────── 统计 ───────────────────────
def _stats(tdf: pd.DataFrame, capital: float = 0.0):
    if tdf is None or len(tdf) == 0:
        return {}
    pnl = tdf["pnl"].astype(float).to_numpy()
    pts = tdf["points"].astype(float).to_numpy()
    eq = np.concatenate([[0.0], np.cumsum(pnl)])
    peak = np.maximum.accumulate(eq)
    dd = eq - peak
    i = int(dd.argmin())
    maxdd = float(-dd[i])
    ex = pd.to_datetime(tdf["exit_time"])
    days = pd.Series(pnl, index=ex.dt.date.to_numpy()).groupby(level=0).sum()
    n_days = len(days)
    daily = days.to_numpy(dtype=float)
    sharpe = sortino = float("nan")
    if n_days > 1 and daily.std(ddof=1) > 0:
        sharpe = float(daily.mean() / daily.std(ddof=1) * math.sqrt(252))
    neg = daily[daily < 0]
    if n_days > 1 and len(neg) > 1 and neg.std(ddof=1) > 0:
        sortino = float(daily.mean() / neg.std(ddof=1) * math.sqrt(252))
    win_sum = float(pnl[pnl > 0].sum())
    loss_sum = float(pnl[pnl < 0].sum())
    pf = win_sum / abs(loss_sum) if loss_sum < 0 else float("inf")
    streak = max_streak = 0
    for p in pnl:
        if p < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
    # 回撤区间（从峰值到恢复）
    episodes = []
    s = 0
    for j in range(1, len(eq)):
        if eq[j] >= peak[j] - 1e-9:
            if s < j and dd[s:j].min() < 0:
                t0 = ex.iloc[max(s - 1, 0)] if s > 0 else ex.iloc[0]
                episodes.append((float(-dd[s:j].min()), str(t0)[:10], str(ex.iloc[j - 1])[:10], j - s))
            s = j
    if s < len(eq) - 1:
        t0 = ex.iloc[max(s - 1, 0)] if s > 0 else ex.iloc[0]
        episodes.append((float(-dd[s:].min()), str(t0)[:10], str(ex.iloc[-1])[:10], len(eq) - s))
    episodes.sort(reverse=True)
    m = ex.dt.to_period("M").astype(str)
    monthly = pd.Series(pnl, index=m).groupby(level=0).agg(["sum", "size"])
    pos_months = int((monthly["sum"] > 0).sum())

    out = dict(
        n_trades=int(len(tdf)), n_days=n_days,
        win_rate=float((pnl > 0).mean()),
        total_points=float(pts.sum()), total_pnl=float(pnl.sum()),
        avg_points=float(pts.mean()), avg_pnl=float(pnl.mean()),
        max_win=float(pts.max()), max_loss=float(pts.min()),
        maxdd=maxdd, maxdd_pct=(maxdd / capital if capital > 0 else float("nan")),
        sharpe=sharpe, sortino=sortino,
        calmar=(float(pnl.sum()) / maxdd if maxdd > 0 else float("nan")),
        profit_factor=pf,
        max_streak=max_streak,
        ann_pnl=(float(pnl.sum()) * 252.0 / n_days if n_days else 0.0),
        avg_hold=float(tdf["bars"].mean()) if "bars" in tdf else float("nan"),
        monthly=monthly, pos_months=pos_months,
        n_months=int(len(monthly)),
        episodes=episodes[:3],
        eq=eq, dd=dd, pnl=pnl,
    )
    return out


# ─────────────────────── 小图 ───────────────────────
def _spark(vals, w=960, h=260, color=GREEN, pad=46, label=""):
    """简单折线 SVG。"""
    vals = np.asarray(vals, dtype=float)
    n = len(vals)
    if n < 2:
        return "<p>（无数据）</p>"
    vmin = float(np.nanmin(vals))
    vmax = float(np.nanmax(vals))
    if vmax == vmin:
        vmax = vmin + 1
    sx = (w - 2 * pad) / (n - 1)
    sy = (h - 2 * pad) / (vmax - vmin)
    pts = [(pad + i * sx, h - pad - (v - vmin) * sy) for i, v in enumerate(vals)]
    poly = " ".join("%.1f,%.1f" % p for p in pts)
    zero_y = h - pad - (0 - vmin) * sy if vmin < 0 < vmax else (h - pad if vmin >= 0 else pad)
    area = "%.1f,%.1f " % pts[0] + poly + " %.1f,%.1f" % (pts[-1][0], zero_y) + " %.1f,%.1f" % (pts[0][0], zero_y)
    return f'''<svg viewBox="0 0 {w} {h}" width="100%" style="height:auto">
  <line x1="{pad}" y1="{zero_y:.1f}" x2="{w-pad}" y2="{zero_y:.1f}" stroke="#bbb" stroke-width="1" stroke-dasharray="4 3"/>
  <polyline points="{area}" fill="rgba(192,57,43,.10)" stroke="none"/>
  <polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2"/>
  <text x="{pad}" y="{pad-14}" font-size="15" fill="{GREY}">{label}  高 {vmax:.0f} / 低 {vmin:.0f}</text>
</svg>'''


def _hist(vals, w=960, h=220, bins=30):
    vals = np.asarray(vals, dtype=float)
    if len(vals) < 2:
        return "<p>（笔数太少）</p>"
    cnt, edges = np.histogram(vals, bins=bins)
    mx = cnt.max() if cnt.max() > 0 else 1
    pad = 36
    bw = (w - 2 * pad) / len(cnt)
    bars = []
    for i, c in enumerate(cnt):
        bh = (h - 2 * pad) * c / mx
        x = pad + i * bw
        y = h - pad - bh
        col = GREEN if (edges[i] + edges[i + 1]) / 2 >= 0 else LOSS
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(bw-1,1):.1f}" height="{bh:.1f}" fill="{col}" opacity=".75"/>')
    return f'''<svg viewBox="0 0 {w} {h}" width="100%" style="height:auto">
  {''.join(bars)}
  <line x1="{pad}" y1="{h-pad}" x2="{w-pad}" y2="{h-pad}" stroke="#999"/>
  <text x="{pad}" y="20" font-size="14" fill="{GREY}">每笔盈亏分布（元） 最小 {vals.min():.0f} / 最大 {vals.max():.0f}</text>
</svg>'''


def _heat(monthly: pd.DataFrame) -> str:
    if monthly is None or len(monthly) == 0:
        return ""
    idx = [str(x) for x in monthly.index]
    m = max(abs(monthly["sum"].min()), abs(monthly["sum"].max()), 1)
    cells = []
    for ix, row in monthly.iterrows():
        v = float(row["sum"])
        alpha = min(abs(v) / m, 1) * 0.55 + 0.05
        bg = f"rgba(192,57,43,{alpha:.2f})" if v >= 0 else f"rgba(31,138,76,{alpha:.2f})"
        cells.append(f'<span class="hm" style="background:{bg}" title="{ix} {v:+.0f}元 {int(row["size"])}笔">{ix[5:7]}月<br><b>{v:+.0f}</b></span>')
    return '<div class="heat">' + "".join(cells) + "</div>"


# ─────────────────────── HTML ───────────────────────
_CSS = """
*{box-sizing:border-box} body{margin:0;background:#f3f1ec;color:#1b222c;
 font-family:"Microsoft YaHei","PingFang SC",Arial,sans-serif;line-height:1.55}
.wrap{max-width:1080px;margin:0 auto;padding:28px 20px 60px}
.card{background:#fff;border-radius:10px;padding:26px 30px;margin:20px 0;
 box-shadow:0 2px 10px rgba(0,0,0,.06)}
h1{font-size:34px;margin:0 0 4px;letter-spacing:2px}
h2{font-size:22px;margin:0 0 4px}
h3{font-size:16px;margin:22px 0 8px;border-left:4px solid #c0392b;padding-left:8px}
.sub{color:#777e88;letter-spacing:4px;font-size:13px}
.meta{color:#555;margin-top:10px}
.authors{color:#999;font-size:12px;margin-top:14px}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0 6px}
.kpi{background:#faf8f4;border:1px solid #eee7da;border-radius:8px;padding:12px 14px}
.kpi .v{font-size:22px;font-weight:700}.kpi .k{font-size:12px;color:#777e88}
.pos{color:#c0392b}.neg{color:#1f8a4c}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 14px}
th,td{border-bottom:1px solid #eee;padding:6px 8px;text-align:right}
th:first-child,td:first-child{text-align:left}
thead th{background:#f7f4ee;color:#555;font-weight:600}
.note{color:#777e88;font-size:12px}
.heat{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
.hm{display:inline-block;width:82px;text-align:center;padding:6px 2px;border-radius:6px;
 font-size:12px;color:#1b222c;line-height:1.3}
ol,ul{padding-left:22px} li{margin:4px 0}
.two{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media(max-width:760px){.kpis{grid-template-columns:repeat(2,1fr)}.two{grid-template-columns:1fr}}
"""


def _f(x, nd=1, suffix=""):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "—"
    return f"{x:+,.{nd}f}{suffix}" if abs(x) >= 1 or nd == 0 else f"{x:.{nd}f}{suffix}"


def _cls(x):
    return "pos" if x > 0 else ("neg" if x < 0 else "")


def build_report(ticks: pd.DataFrame, config: dict, out: str = "report.html",
                 title: str = "策略回测报告") -> str:
    """跑回测并生成单文件 HTML 报告，返回文件路径。"""
    from .engine import run_backtest

    res = run_backtest(ticks, config)
    tdf = res["trades"]
    cfg = dict(config or {})
    capital = float(cfg.get("capital", 0) or 0)
    s = _stats(tdf, capital)
    if not s:
        raise ValueError("没有交易，无法生成报告")

    # 数据区间
    t0 = str(ticks["datetime"].min())[:16]
    t1 = str(ticks["datetime"].max())[:16]
    nticks = len(ticks)

    # —— 月表 ——
    months = s["monthly"].sort_index(ascending=False)
    mrows = "".join(
        f"<tr><td>{ix}</td><td class='{_cls(v['sum'])}'>{v['sum']:+.0f}</td>"
        f"<td>{int(v['size'])}</td></tr>" for ix, v in months.iterrows()
    )

    # —— 年度表 ——
    ex = pd.to_datetime(tdf["exit_time"])
    yr = ex.dt.year
    yrows = ""
    for y in sorted(yr.unique()):
        sub = tdf[yr == y]
        eqy = sub["pnl"].cumsum()
        ddy = float((eqy.cummax() - eqy).max())
        yrows += (f"<tr><td>{y}</td><td class='{_cls(sub['pnl'].sum())}'>{sub['pnl'].sum():+.0f}</td>"
                  f"<td>{ddy:.0f}</td><td>{(sub['pnl'] > 0).mean() * 100:.1f}%</td>"
                  f"<td>{len(sub)}</td><td>{sub['points'].mean():+.1f}</td></tr>")

    # —— 方向 / 原因 ——
    drows = "".join(
        f"<tr><td>{'多' if d > 0 else '空'}</td><td>{len(sub)}</td>"
        f"<td class='{_cls(sub['points'].sum())}'>{sub['points'].sum():+.0f}</td>"
        f"<td class='{_cls(sub['pnl'].sum())}'>{sub['pnl'].sum():+.0f}</td>"
        f"<td>{(sub['pnl'] > 0).mean() * 100:.1f}%</td><td>{sub['points'].mean():+.1f}</td></tr>"
        for d, sub in tdf.groupby(tdf["dir"].astype(int)) if len(sub) > 1 or True
    )
    rrows = "".join(
        f"<tr><td>{k}</td><td>{len(sub)}</td><td class='{_cls(sub['points'].sum())}'>{sub['points'].sum():+.0f}</td>"
        f"<td class='{_cls(sub['pnl'].sum())}'>{sub['pnl'].sum():+.0f}</td></tr>"
        for k, sub in tdf.groupby("reason")
    )

    # —— 回撤区间 ——
    ep_html = ""
    for depth, a, b, n in s["episodes"]:
        ep_html += f"<li>−{depth:.0f} 元：{a} ~ {b}（{n} 笔）</li>"

    # —— KPI 卡片 ——
    kpis = [
        ("净利润", f"{s['total_pnl']:+,.0f} 元", _cls(s["total_pnl"])),
        ("总点数", f"{s['total_points']:+,.0f}", _cls(s["total_points"])),
        ("交易笔数", f"{s['n_trades']}", ""),
        ("胜率", f"{s['win_rate'] * 100:.1f}%", ""),
        ("最大回撤", f"−{s['maxdd']:.0f} 元", "neg"),
        ("盈亏比(盈利因子)", ("∞" if math.isinf(s["profit_factor"]) else f"{s['profit_factor']:.2f}"), ""),
        ("夏普比率", _f(s["sharpe"], 2), ""),
        ("卡玛比率", _f(s["calmar"], 2), ""),
        ("年化净利", f"{s['ann_pnl']:+,.0f} 元", _cls(s["ann_pnl"])),
        ("日均笔数", f"{s['n_trades'] / max(s['n_days'], 1):.1f}", ""),
        ("最长连亏", f"{s['max_streak']} 笔", ""),
        ("正月", f"{s['pos_months']}/{s['n_months']}", ""),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="v {c}">{v}</div><div class="k">{k}</div></div>' for k, v, c in kpis)

    def esc(x):
        return _html.escape(str(x))

    cond = lambda k: esc(cfg.get(k) or "—")
    stop = ", ".join(x for x in (
        f"止损 {cfg.get('stop_loss')}" if cfg.get("stop_loss") else "",
        f"止盈 {cfg.get('take_profit')}" if cfg.get("take_profit") else "",
        f"移动止损 {cfg.get('trail')}" if cfg.get("trail") else "",
        f"时间止损 {cfg.get('max_bars')} 根" if cfg.get("max_bars") else "",
    ) if x) or "无"
    flats = ", ".join(cfg.get("flat_times") or []) or "无"

    eq_svg = _spark(s["eq"], label="累计净利（元）")
    dd_svg = _spark(s["dd"], label="回撤（元）", color=LOSS)
    hist_svg = _hist(s["pnl"])
    heat = _heat(s["monthly"])

    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{esc(title)} · 回测报告</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{_CSS}</style></head><body><div class="wrap">

<div class="card">
<div class="sub">TICK 级 · 盘口成交模拟 · 单品种</div>
<h1>策略回测报告</h1>
<h2>{esc(title)}</h2>
<div class="meta">{t0} ~ {t1}　|　{s['n_days']} 个交易日　|　{s['n_trades']} 笔　|　{nticks:,} 笔 tick</div>
<div class="authors">tickbt 自动生成</div>
</div>

<div class="card">
<h3>一、方法与数据口径</h3>
<table><tbody>
<tr><td>数据源</td><td>tick 逐笔快照（合成 {cfg.get('bar_minutes', 5)} 分钟 K）</td></tr>
<tr><td>做多条件</td><td>{cond('entry_long')}</td></tr>
<tr><td>做空条件</td><td>{cond('entry_short')}</td></tr>
<tr><td>平多条件</td><td>{cond('exit_long')}</td></tr>
<tr><td>平空条件</td><td>{cond('exit_short')}</td></tr>
<tr><td>止损 / 止盈</td><td>{esc(stop)}</td></tr>
<tr><td>时段强平</td><td>{esc(flats)}</td></tr>
<tr><td>手续费 / 点值</td><td>{cfg.get('fee', 0)} 元/笔来回　|　{cfg.get('point_value', 1)} 元/点</td></tr>
<tr><td>成交口径</td><td>信号用已收盘 K；下一根 K 第一笔 tick 按对手价成交（多=卖一，空=买一）；止损逐 tick 检查，按对手价平</td></tr>
<tr><td>仓位</td><td>一次一笔，不加仓、不反手；盈亏已扣手续费</td></tr>
</tbody></table>
</div>

<div class="card">
<h3>二、关键绩效指标</h3>
<div class="kpis">{kpi_html}</div>
<p class="note">夏普 = 日均收益/日收益标准差×√252；卡玛 = 总净利/最大回撤；盈利因子 = 总盈利/总亏损（元）。</p>
<h3>分月净盈亏（元）</h3>
<table><thead><tr><th>月份</th><th>净盈亏(元)</th><th>笔数</th></tr></thead><tbody>{mrows}</tbody></table>
</div>

<div class="card">
<h3>三、累计净值与回撤</h3>
{eq_svg}
{dd_svg}
<h3>分年明细</h3>
<table><thead><tr><th>年份</th><th>净利(元)</th><th>年内回撤(元)</th><th>胜率</th><th>笔数</th><th>每笔(点)</th></tr></thead>
<tbody>{yrows}</tbody></table>
</div>

<div class="card">
<h3>四、月度收益与回撤区间</h3>
{heat}
<h3>最大的回撤区间</h3>
<ol>{ep_html or '<li>无</li>'}</ol>
</div>

<div class="card">
<h3>五、收益分布与分方向 / 分出场统计</h3>
{hist_svg}
<div class="two">
<div><table><thead><tr><th>方向</th><th>笔数</th><th>点数</th><th>净盈亏(元)</th><th>胜率</th><th>每笔(点)</th></tr></thead>
<tbody>{drows}</tbody></table></div>
<div><table><thead><tr><th>出场原因</th><th>笔数</th><th>点数</th><th>净盈亏(元)</th></tr></thead>
<tbody>{rrows}</tbody></table></div>
</div>
</div>

<div class="card">
<h3>六、结论与风险</h3>
<p>本区间共 {s['n_trades']} 笔，胜率 {s['win_rate'] * 100:.1f}%，合计 {s['total_points']:+.0f} 点 / {s['total_pnl']:+.0f} 元
（已扣手续费），最大回撤 −{s['maxdd']:.0f} 元，正月 {s['pos_months']}/{s['n_months']}，最长连亏 {s['max_streak']} 笔。</p>
<p class="note">风险提示：回测基于历史 tick 数据与理想化的盘口成交假设（按对手价立即成交），
不含滑点、拒单、断线等执行风险；样本内结果不代表未来收益，不构成投资建议。</p>
</div>

</div></body></html>"""

    out = os.path.abspath(out)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out
