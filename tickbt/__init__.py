"""tickbt —— 用 tick 数据做回测的小工具。

用法::

    from tickbt import load_ticks, run_backtest
    ticks = load_ticks("data/sample_tick.parquet")
    res = run_backtest(ticks, {
        "bar_minutes": 5,
        "point_value": 1,
        "fee": 0,
        "entry_long": "close > ma(5) and ma(5) > ma(20)",
        "entry_short": "close < ma(5) and ma(5) < ma(20)",
        "exit_long": "close < ma(20)",
        "exit_short": "close > ma(20)",
    })
    print(res["summary"])
"""
from .data import load_ticks, normalize_ticks
from .bars import build_bars
from .engine import run_backtest
from .report import build_report
from .indicators import INDICATORS, compute_indicator

__version__ = "0.1.0"
__all__ = [
    "load_ticks",
    "normalize_ticks",
    "build_bars",
    "run_backtest",
    "build_report",
    "INDICATORS",
    "compute_indicator",
    "__version__",
]
