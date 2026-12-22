"""常见技术指标（只用 pandas/numpy）。

在条件表达式里直接写名字+数字即可，例如::

    "close > ma(5) and ma(5) > ma(20)"
    "kdj_j(9,2,2) < 20 and macd_hist(12,26,9) > 0"
    "boll_up(20,2) > close and rsi(14) < 70"
    "atr(14) > 15 and adx(14) > 25"

每个函数都接收 (bars, *args)，bars 是 build_bars 返回的 DataFrame。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

Frame = pd.DataFrame


def _ma(b: Frame, n) -> pd.Series:
    return b["close"].rolling(int(n)).mean()


def _ema(b: Frame, n) -> pd.Series:
    return b["close"].ewm(span=int(n), adjust=False).mean()


def _wma(b: Frame, n) -> pd.Series:
    n = int(n)
    w = np.arange(1, n + 1, dtype=float)
    return b["close"].rolling(n).apply(lambda x: np.dot(x, w) / w.sum(), raw=True)


def _std(b: Frame, n) -> pd.Series:
    return b["close"].rolling(int(n)).std(ddof=0)


def _hhv(b: Frame, n) -> pd.Series:
    return b["high"].rolling(int(n)).max()


def _llv(b: Frame, n) -> pd.Series:
    return b["low"].rolling(int(n)).min()


def _rsi(b: Frame, n=14) -> pd.Series:
    n = int(n)
    d = b["close"].diff()
    up = d.clip(lower=0)
    dn = (-d).clip(lower=0)
    au = up.ewm(alpha=1.0 / n, adjust=False).mean()
    ad = dn.ewm(alpha=1.0 / n, adjust=False).mean()
    rs = au / ad.replace(0, np.nan)
    return 100.0 - 100.0 / (1.0 + rs)


def _kdj_parts(b: Frame, n=9, m1=3, m2=3):
    n, m1, m2 = int(n), float(m1), float(m2)
    low_n = b["low"].rolling(n).min()
    high_n = b["high"].rolling(n).max()
    rng = (high_n - low_n).replace(0, np.nan)
    rsv = (b["close"] - low_n) / rng * 100.0
    k = rsv.ewm(alpha=1.0 / m1, adjust=False).mean()
    d = k.ewm(alpha=1.0 / m2, adjust=False).mean()
    j = 3.0 * k - 2.0 * d
    return k, d, j


def _kdj_k(b: Frame, n=9, m1=3, m2=3):
    return _kdj_parts(b, n, m1, m2)[0]


def _kdj_d(b: Frame, n=9, m1=3, m2=3):
    return _kdj_parts(b, n, m1, m2)[1]


def _kdj_j(b: Frame, n=9, m1=3, m2=3):
    return _kdj_parts(b, n, m1, m2)[2]


def _macd_parts(b: Frame, fast=12, slow=26, sig=9):
    ef = b["close"].ewm(span=int(fast), adjust=False).mean()
    es = b["close"].ewm(span=int(slow), adjust=False).mean()
    dif = ef - es
    dea = dif.ewm(span=int(sig), adjust=False).mean()
    hist = (dif - dea) * 2.0
    return dif, dea, hist


def _macd_dif(b: Frame, fast=12, slow=26, sig=9):
    return _macd_parts(b, fast, slow, sig)[0]


def _macd_dea(b: Frame, fast=12, slow=26, sig=9):
    return _macd_parts(b, fast, slow, sig)[1]


def _macd_hist(b: Frame, fast=12, slow=26, sig=9):
    return _macd_parts(b, fast, slow, sig)[2]


def _boll_parts(b: Frame, n=20, k=2.0):
    n = int(n)
    mid = b["close"].rolling(n).mean()
    sd = b["close"].rolling(n).std(ddof=0)
    return mid, mid + float(k) * sd, mid - float(k) * sd


def _boll_mid(b: Frame, n=20, k=2.0):
    return _boll_parts(b, n, k)[0]


def _boll_up(b: Frame, n=20, k=2.0):
    return _boll_parts(b, n, k)[1]


def _boll_low(b: Frame, n=20, k=2.0):
    return _boll_parts(b, n, k)[2]


def _tr(b: Frame) -> pd.Series:
    pc = b["close"].shift(1)
    return pd.concat(
        [b["high"] - b["low"], (b["high"] - pc).abs(), (b["low"] - pc).abs()],
        axis=1,
    ).max(axis=1)


def _atr(b: Frame, n=14) -> pd.Series:
    return _tr(b).ewm(alpha=1.0 / int(n), adjust=False).mean()


def _dmi_parts(b: Frame, n=14):
    n = int(n)
    up = b["high"].diff()
    dn = -b["low"].diff()
    plus = up.where((up > dn) & (up > 0), 0.0)
    minus = dn.where((dn > up) & (dn > 0), 0.0)
    atr = _atr(b, n).replace(0, np.nan)
    pdi = 100.0 * plus.ewm(alpha=1.0 / n, adjust=False).mean() / atr
    mdi = 100.0 * minus.ewm(alpha=1.0 / n, adjust=False).mean() / atr
    den = (pdi + mdi).replace(0, np.nan)
    dx = 100.0 * (pdi - mdi).abs() / den
    adx = dx.ewm(alpha=1.0 / n, adjust=False).mean()
    return pdi, mdi, adx


def _adx(b: Frame, n=14):
    return _dmi_parts(b, n)[2]


def _pdi(b: Frame, n=14):
    return _dmi_parts(b, n)[0]


def _mdi(b: Frame, n=14):
    return _dmi_parts(b, n)[1]


def _cci(b: Frame, n=14):
    n = int(n)
    tp = (b["high"] + b["low"] + b["close"]) / 3.0
    m = tp.rolling(n).mean()
    md = tp.rolling(n).apply(lambda x: np.mean(np.abs(x - x.mean())), raw=True)
    return (tp - m) / (0.015 * md.replace(0, np.nan))


def _wr(b: Frame, n=14):
    n = int(n)
    hh = b["high"].rolling(n).max()
    ll = b["low"].rolling(n).min()
    return -100.0 * (hh - b["close"]) / (hh - ll).replace(0, np.nan)


def _roc(b: Frame, n=12):
    return (b["close"] / b["close"].shift(int(n)) - 1.0) * 100.0


def _obv(b: Frame):
    return (np.sign(b["close"].diff()).fillna(0.0) * b["volume"]).cumsum()


def _trix(b: Frame, n=12):
    n = int(n)
    e1 = b["close"].ewm(span=n, adjust=False).mean()
    e2 = e1.ewm(span=n, adjust=False).mean()
    e3 = e2.ewm(span=n, adjust=False).mean()
    return e3.pct_change() * 100.0


def _bias(b: Frame, n=6):
    m = b["close"].rolling(int(n)).mean()
    return (b["close"] - m) / m * 100.0


# name -> (function, 用法说明)
REGISTRY = {
    "ma": (_ma, "ma(n)"),
    "sma": (_ma, "ma(n)"),
    "ema": (_ema, "ema(n)"),
    "wma": (_wma, "wma(n)"),
    "std": (_std, "std(n)"),
    "hhv": (_hhv, "hhv(n)"),
    "llv": (_llv, "llv(n)"),
    "rsi": (_rsi, "rsi(n)"),
    "kdj_k": (_kdj_k, "kdj_k(n,m1,m2)"),
    "kdj_d": (_kdj_d, "kdj_d(n,m1,m2)"),
    "kdj_j": (_kdj_j, "kdj_j(n,m1,m2)"),
    "macd_dif": (_macd_dif, "macd_dif(fast,slow,signal)"),
    "macd_dea": (_macd_dea, "macd_dea(fast,slow,signal)"),
    "macd_hist": (_macd_hist, "macd_hist(fast,slow,signal)"),
    "boll_mid": (_boll_mid, "boll_mid(n,k)"),
    "boll_up": (_boll_up, "boll_up(n,k)"),
    "boll_low": (_boll_low, "boll_low(n,k)"),
    "atr": (_atr, "atr(n)"),
    "adx": (_adx, "adx(n)"),
    "pdi": (_pdi, "pdi(n)"),
    "mdi": (_mdi, "mdi(n)"),
    "cci": (_cci, "cci(n)"),
    "wr": (_wr, "wr(n)"),
    "roc": (_roc, "roc(n)"),
    "obv": (_obv, "obv()"),
    "trix": (_trix, "trix(n)"),
    "bias": (_bias, "bias(n)"),
}

INDICATORS = REGISTRY


def compute_indicator(name, bars, args=()):
    """按名字算指标，返回和 bars.index 对齐的 Series。"""
    key = str(name).strip().lower()
    entry = REGISTRY.get(key)
    if entry is None:
        raise ValueError(
            "不认识的指标 %r。可用指标: %s"
            % (name, ", ".join(sorted(REGISTRY)))
        )
    fn = entry[0]
    try:
        return fn(bars, *args)
    except TypeError as exc:  # 参数个数对不上
        raise ValueError("指标 %s 参数不对: %s（用法 %s）" % (name, exc, REGISTRY[key][1])) from exc


def describe() -> str:
    """指标清单（给 CLI 打印用）。"""
    lines = ["可用指标（在条件里写指标名 + 括号数字）:", ""]
    for name in sorted(REGISTRY):
        lines.append("  %-10s %s" % (name, REGISTRY[name][1]))
    lines += ["", "K线字段: open high low close volume",
              "时间字段: minute (当天第几分钟) hour weekday"]
    return "\n".join(lines)
