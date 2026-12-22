"""最小冒烟测试：python tests/test_smoke.py 或 pytest"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tickbt import load_ticks, build_bars, run_backtest  # noqa: E402

SAMPLE = os.path.join(ROOT, "data", "sample_EB_2026-12-17.parquet")


def test_load_and_bars():
    t = load_ticks(SAMPLE)
    assert len(t) > 10000
    bars, codes = build_bars(t, 5)
    assert len(bars) > 50
    assert len(codes) == len(t)
    # 收盘价锚在 [low, high] 里
    assert ((bars["close"] >= bars["low"]) & (bars["close"] <= bars["high"])).all()


def test_backtest_runs():
    t = load_ticks(SAMPLE)
    cfg = {
        "bar_minutes": 5, "point_value": 5, "fee": 2,
        "entry_long": "close > ma(5) and ma(5) > ma(20)",
        "entry_short": "close < ma(5) and ma(5) < ma(20)",
        "exit_long": "close < ma(20)",
        "exit_short": "close > ma(20)",
        "stop_loss": 40, "trail": 30,
        "flat_times": ["11:28", "14:58", "22:58"],
    }
    res = run_backtest(t, cfg)
    s = res["summary"]
    assert s["n_trades"] > 0
    assert res["trades"]["entry_time"].notna().all()


if __name__ == "__main__":
    test_load_and_bars()
    test_backtest_runs()
    print("smoke tests OK")
