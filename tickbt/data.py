"""读 tick 数据（parquet / csv），统一成 datetime,last,bid,ask,volume 五列。"""
from __future__ import annotations

import pandas as pd

_ALIASES = {
    "datetime": ("datetime", "time", "timestamp", "dt", "trade_time"),
    "last": ("last", "price", "last_price", "lastprice", "last_px"),
    "bid": ("bid", "b1", "bid1", "bid_price1", "bidprice1", "bid_px"),
    "ask": ("ask", "a1", "ask1", "ask_price1", "askprice1", "ask_px"),
    "volume": ("volume", "vol", "cum_volume"),
}


def normalize_ticks(df: pd.DataFrame) -> pd.DataFrame:
    """把常见列名的 tick 表规范成 5 列：datetime,last,bid,ask,volume。

    - datetime 接受字符串或 datetime64；
    - bid/ask 没有的话退化成 last；
    - volume 没有的话填 0；
    - 去掉 last<=0 的行，按时间排序、重建索引。
    """
    low = {str(c).strip().lower(): c for c in df.columns}
    found = {}
    for want, alts in _ALIASES.items():
        for a in alts:
            if a in low:
                found[want] = low[a]
                break
        else:
            if want not in ("bid", "ask", "volume"):
                raise KeyError(
                    "tick 数据缺列 %r（现有列：%s）" % (want, list(df.columns))
                )

    out = pd.DataFrame(index=df.index)
    out["datetime"] = pd.to_datetime(df[found["datetime"]])
    out["last"] = pd.to_numeric(df[found["last"]], errors="coerce").astype("float64")
    for c in ("bid", "ask"):
        out[c] = (
            pd.to_numeric(df[found[c]], errors="coerce").astype("float64")
            if c in found
            else out["last"]
        )
    if "volume" in found:
        out["volume"] = pd.to_numeric(df[found["volume"]], errors="coerce").fillna(0).astype("float64")
    else:
        out["volume"] = 0.0

    out = out[out["last"] > 0].copy()
    # 买一/卖一缺值或 0 → 用最新价补
    out["bid"] = out["bid"].where(out["bid"] > 0, out["last"])
    out["ask"] = out["ask"].where(out["ask"] > 0, out["last"])
    out = out.sort_values("datetime").reset_index(drop=True)
    return out


def load_ticks(path, **read_kwargs) -> pd.DataFrame:
    """载入 tick 文件（.parquet / .csv / .txt）。"""
    p = str(path).lower()
    if p.endswith(".parquet") or p.endswith(".pq"):
        raw = pd.read_parquet(path)
    elif p.endswith(".csv") or p.endswith(".txt"):
        raw = pd.read_csv(path, **read_kwargs)
    else:
        raise ValueError("不认识的数据格式: %s (支持 .parquet/.csv)" % path)
    return normalize_ticks(raw)
