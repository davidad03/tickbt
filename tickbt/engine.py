"""tick 级回测引擎（规则表达式版）。

一笔交易的生命周期：
1. 每根 K 收盘后，用【已收盘的 K 线】算指标、判条件；
2. 条件成立 → 下一根 K 的第一笔 tick 按对手价成交（多=卖一，空=买一）；
3. 持仓期间每笔 tick 检查：stop_loss / take_profit / trail 移动止损 / max_bars 时间止损；
4. exit_long / exit_short 条件成立 → 下一笔 tick 按对手价平；
5. flat_times 里列出的时刻（如 "11:28"）→ 立刻按对手价强平，并撤销待进场信号。

一次只持一笔（不加仓、不反手）。
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .bars import build_bars
from .indicators import REGISTRY, compute_indicator

_CALL_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)")


# ───────────────────────── 条件表达式 ─────────────────────────
def _split_top(expr: str, sep: str):
    """按顶层（括号外）的 sep 切分。"""
    out, buf = [], []
    depth = 0
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and expr.startswith(sep, i):
            out.append("".join(buf))
            buf = []
            i += len(sep)
            continue
        buf.append(ch)
        i += 1
    out.append("".join(buf))
    return out


def _env(bars: pd.DataFrame):
    idx = bars.index
    return {
        "open": bars["open"],
        "high": bars["high"],
        "low": bars["low"],
        "close": bars["close"],
        "volume": bars["volume"],
        "minute": pd.Series(idx.hour * 60 + idx.minute, index=idx),
        "hour": pd.Series(idx.hour, index=idx),
        "weekday": pd.Series(idx.dayofweek, index=idx),
    }


def _eval_bool(expr, bars, cache, env):
    """把 'a and b or c' 这样的条件算成 bool Series（只用已收盘的 K）。"""
    if expr is None:
        return None
    expr = str(expr).strip()
    if not expr:
        return None

    for sep in (" or ", " | "):
        parts = _split_top(expr, sep)
        if len(parts) > 1:
            r = _eval_bool(parts[0], bars, cache, env)
            for p in parts[1:]:
                r = r | _eval_bool(p, bars, cache, env)
            return r

    for sep in (" and ", " & "):
        parts = _split_top(expr, sep)
        if len(parts) > 1:
            r = _eval_bool(parts[0], bars, cache, env)
            for p in parts[1:]:
                r = r & _eval_bool(p, bars, cache, env)
            return r

    if expr.startswith("not "):
        return ~_eval_bool(expr[4:], bars, cache, env)

    def _repl(m):
        name = m.group(1).lower()
        if name not in REGISTRY:
            raise ValueError(
                "不认识的条件函数 %r（可用: %s）"
                % (m.group(1), ", ".join(sorted(REGISTRY)))
            )
        args = [a.strip() for a in m.group(2).split(",") if a.strip()]
        key = "__ind_%d" % len(cache)
        cache[key] = compute_indicator(name, bars, args)
        return key

    code = _CALL_RE.sub(_repl, expr)
    try:
        r = eval(code, {"__builtins__": {}}, {**env, **cache})  # noqa: S307
    except Exception as exc:  # noqa: BLE001
        raise ValueError("条件表达式算不出来: %r (%s)" % (expr, exc)) from exc

    if isinstance(r, (bool, np.bool_)):
        return pd.Series(bool(r), index=bars.index)
    if not isinstance(r, pd.Series):
        r = pd.Series(r, index=bars.index)
    return r.fillna(False).astype(bool)


# ───────────────────────── 回测 ─────────────────────────
def run_backtest(ticks: pd.DataFrame, config: dict | None = None, **overrides):
    cfg = dict(config or {})
    cfg.update(overrides)

    minutes = int(cfg.get("bar_minutes", 5))
    pv = float(cfg.get("point_value", 1.0))
    fee = float(cfg.get("fee", 0.0))

    if cfg.get("start"):
        ticks = ticks[ticks["datetime"] >= pd.Timestamp(cfg["start"])]
    if cfg.get("end"):
        ticks = ticks[ticks["datetime"] <= pd.Timestamp(cfg["end"])]
    ticks = ticks.reset_index(drop=True)

    bars, codes = build_bars(ticks, minutes)
    n = len(bars)
    if n == 0:
        raise ValueError("没有数据 / 一根 K 都没合成")

    env = _env(bars)
    cache: dict = {}
    sig = {}
    for key in ("entry_long", "entry_short", "exit_long", "exit_short"):
        sig[key] = _eval_bool(cfg.get(key), bars, cache, env)

    if sig["entry_long"] is None and sig["entry_short"] is None:
        raise ValueError("至少要给 entry_long 或 entry_short 一个进场条件")

    stop_loss = float(cfg.get("stop_loss", 0) or 0)
    take_profit = float(cfg.get("take_profit", 0) or 0)
    trail = float(cfg.get("trail", 0) or 0)
    trail_start = float(cfg.get("trail_start", 0) or 0)
    max_bars = int(cfg.get("max_bars", 0) or 0)
    flat_set = {str(x).strip() for x in (cfg.get("flat_times") or [])}

    t_arr = ticks["datetime"].to_numpy()
    last = ticks["last"].to_numpy(dtype=float)
    bid = ticks["bid"].to_numpy(dtype=float)
    ask = ticks["ask"].to_numpy(dtype=float)
    hm = (ticks["datetime"].dt.hour * 100 + ticks["datetime"].dt.minute).to_numpy()

    order = np.argsort(codes, kind="stable")
    starts = np.searchsorted(codes[order], np.arange(n))
    ends_ = np.searchsorted(codes[order], np.arange(1, n + 1))

    pos = 0
    epx = 0.0
    peak = 0.0
    e_time = None
    e_bar = -1
    pend = 0
    pend_exit = False
    trades = []

    def _pts(ex, px, d):
        return (ex - px) * d

    for k in range(n):
        for q in range(int(starts[k]), int(ends_[k])):
            j = int(order[q])
            tt = t_arr[j]

            # 时段强平（如 11:28 / 14:58 / 22:58）
            if flat_set and int(hm[j]) in flat_set:
                if pos != 0:
                    ex = bid[j] if pos > 0 else ask[j]
                    trades.append(
                        dict(entry_time=e_time, exit_time=tt, dir=pos,
                             entry_px=epx, exit_px=float(ex),
                             points=_pts(ex, epx, pos),
                             pnl=_pts(ex, epx, pos) * pv - fee,
                             reason="时段强平", bars=k - e_bar)
                    )
                    pos = 0
                pend = 0
                pend_exit = False
                continue

            # 上一根信号 → 这一根的第一笔 tick 成交
            if pos == 0 and pend != 0:
                d = pend
                pend = 0
                epx = float(ask[j] if d > 0 else bid[j])
                pos = d
                peak = float(last[j])
                e_time = tt
                e_bar = k

            if pos != 0 and pend_exit:
                ex = bid[j] if pos > 0 else ask[j]
                trades.append(
                    dict(entry_time=e_time, exit_time=tt, dir=pos,
                         entry_px=epx, exit_px=float(ex),
                         points=_pts(ex, epx, pos),
                         pnl=_pts(ex, epx, pos) * pv - fee,
                         reason="信号平仓", bars=k - e_bar)
                )
                pos = 0
                pend_exit = False

            if pos != 0:
                hit = None
                if pos > 0:
                    if last[j] > peak:
                        peak = float(last[j])
                    if stop_loss > 0 and bid[j] <= epx - stop_loss:
                        hit = "止损"
                    elif take_profit > 0 and bid[j] >= epx + take_profit:
                        hit = "止盈"
                    elif (trail > 0 and (peak - epx) >= trail_start
                          and bid[j] <= peak - trail):
                        hit = "移动止损"
                    elif max_bars > 0 and (k - e_bar) >= max_bars:
                        hit = "时间止损"
                    ex = bid[j]
                else:
                    if last[j] < peak:
                        peak = float(last[j])
                    if stop_loss > 0 and ask[j] >= epx + stop_loss:
                        hit = "止损"
                    elif take_profit > 0 and ask[j] <= epx - take_profit:
                        hit = "止盈"
                    elif (trail > 0 and (epx - peak) >= trail_start
                          and ask[j] >= peak + trail):
                        hit = "移动止损"
                    elif max_bars > 0 and (k - e_bar) >= max_bars:
                        hit = "时间止损"
                    ex = ask[j]

                if hit:
                    trades.append(
                        dict(entry_time=e_time, exit_time=tt, dir=pos,
                             entry_px=epx, exit_px=float(ex),
                             points=_pts(ex, epx, pos),
                             pnl=_pts(ex, epx, pos) * pv - fee,
                             reason=hit, bars=k - e_bar)
                    )
                    pos = 0
                    continue

        # —— 本根 K 收盘，算信号 ——
        if pos == 0 and pend == 0:
            if sig["entry_long"] is not None and bool(sig["entry_long"].iloc[k]):
                pend = 1
            elif sig["entry_short"] is not None and bool(sig["entry_short"].iloc[k]):
                pend = -1
        elif pos > 0 and sig["exit_long"] is not None and bool(sig["exit_long"].iloc[k]):
            pend_exit = True
        elif pos < 0 and sig["exit_short"] is not None and bool(sig["exit_short"].iloc[k]):
            pend_exit = True

    if pos != 0 and n > 0:
        j = int(order[-1])
        ex = bid[j] if pos > 0 else ask[j]
        trades.append(
            dict(entry_time=e_time, exit_time=t_arr[j], dir=pos,
                 entry_px=epx, exit_px=float(ex),
                 points=_pts(ex, epx, pos),
                 pnl=_pts(ex, epx, pos) * pv - fee,
                 reason="收盘平仓", bars=n - 1 - e_bar)
        )

    tdf = pd.DataFrame(trades)
    if len(tdf):
        tdf = tdf[["entry_time", "exit_time", "dir", "entry_px", "exit_px",
                   "points", "pnl", "reason", "bars"]]

    summary = _summarize(tdf)
    return {"trades": tdf, "summary": summary, "bars": bars}


def _summarize(tdf: pd.DataFrame) -> dict:
    if tdf is None or len(tdf) == 0:
        return dict(n_trades=0, win_rate=0.0, total_points=0.0, total_pnl=0.0,
                    avg_points=0.0, max_win=0.0, max_loss=0.0,
                    max_drawdown=0.0, long_trades=0, short_trades=0,
                    long_points=0.0, short_points=0.0)
    pnl = tdf["pnl"].astype(float)
    pts = tdf["points"].astype(float)
    eq = np.concatenate([[0.0], pnl.cumsum().to_numpy()])
    dd = float((np.maximum.accumulate(eq) - eq).max()) if len(eq) else 0.0
    d = tdf["dir"]
    return dict(
        n_trades=int(len(tdf)),
        win_rate=float((pnl > 0).mean()),
        total_points=float(pts.sum()),
        total_pnl=float(pnl.sum()),
        avg_points=float(pts.mean()),
        max_win=float(pts.max()),
        max_loss=float(pts.min()),
        max_drawdown=dd,
        long_trades=int((d > 0).sum()),
        short_trades=int((d < 0).sum()),
        long_points=float(pts[d > 0].sum()),
        short_points=float(pts[d < 0].sum()),
    )
