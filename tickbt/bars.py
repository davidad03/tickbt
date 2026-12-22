"""从 tick 合成 K 线。

口径（和实盘 KLineGenerator 一致）：
- K 线的 datetime 标签 = 这根 K 的【结束时刻】；
- tick 归到 ceil(tick 时间 / 周期) 的那根；正好落在整点的 tick 算【新一根】。
- open = 第一笔 last, high = max(last), low = min(last), close = 最后一笔 last。
- volume = 该根内累计成交量（last(volume) - first(volume)），没有 volume 列则为 0。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def bar_end_time(times: pd.Series, minutes: int) -> pd.Series:
    """每笔 tick 属于哪一根（返回该根的结束时刻标签）。整点 tick 归新一根。"""
    minutes = int(minutes)
    end = times.dt.ceil("%dmin" % minutes)
    return end.where(end != times, end + pd.Timedelta(minutes=minutes))


def build_bars(ticks: pd.DataFrame, minutes: int = 5):
    """返回 (bars, codes)。

    bars : DataFrame，index 是结束时刻(datetime)，列 open/high/low/close/volume/ticks
    codes: 每笔 tick 属于第几根（0..len(bars)-1），用来做 tick 级回测。
    """
    minutes = int(minutes)
    end = bar_end_time(ticks["datetime"], minutes)
    codes, uniq = pd.factorize(end, sort=True)

    g = ticks.groupby(codes, sort=True)
    first = g["last"].first().to_numpy(dtype=float)
    lastv = g["last"].last().to_numpy(dtype=float)
    hi = g["last"].max().to_numpy(dtype=float)
    lo = g["last"].min().to_numpy(dtype=float)
    vol_first = g["volume"].first().to_numpy(dtype=float)
    vol_last = g["volume"].last().to_numpy(dtype=float)

    bars = pd.DataFrame(
        {
            "open": first,
            "high": hi,
            "low": lo,
            "close": lastv,
            "volume": vol_last - vol_first,
            "ticks": g.size().to_numpy(dtype=int),
        },
        index=pd.DatetimeIndex(uniq, name="datetime"),
    )
    return bars, np.asarray(codes)
