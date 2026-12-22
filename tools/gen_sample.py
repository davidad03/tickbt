"""生成合成的 tick 样例数据（不是真实行情）。

用法： python tools/gen_sample.py data/sample_tick.parquet

固定随机种子，价格是带趋势的随机游走；日期、价格、成交量全部是编的。
列：datetime, last, a1(卖一), b1(买一), volume(当日累计成交量)
"""
import sys

import numpy as np
import pandas as pd


def make(out="data/sample_tick.parquet", seed=20260105):
    rng = np.random.default_rng(seed)
    days = ["2026-01-05", "2026-01-06"]
    sess = [("09:00", "11:30"), ("13:30", "15:00")]
    rows = []
    price = 5000.0
    for d in days:
        vol = 0
        for a, b in sess:
            t = pd.Timestamp(d + " " + a)
            end = pd.Timestamp(d + " " + b)
            k = 0
            while t < end:
                # 平滑变化的方向 + 噪声 → 会走出几段趋势和震荡
                mu = 0.55 * np.sin(k / 1800.0) + 0.25 * np.sin(k / 420.0)
                price = max(1, round(price + mu + 0.001 * (5200 - price) + rng.normal(0, 1.1)))
                vol += int(rng.integers(0, 4))
                rows.append((t, price, price + 1, price - 1, vol))
                t += pd.Timedelta(milliseconds=500)
                k += 1
    df = pd.DataFrame(rows, columns=["datetime", "last", "a1", "b1", "volume"])
    df.to_parquet(out, index=False)
    print("wrote", out, len(df), "rows", df["datetime"].min(), "~", df["datetime"].max())
    return df


if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "data/sample_tick.parquet")
