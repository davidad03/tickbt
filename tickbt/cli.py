"""tickbt 命令行：python -m tickbt run --data ... --config ..."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .data import load_ticks
from .engine import run_backtest
from .indicators import describe


def _fmt_summary(s: dict) -> str:
    return "\n".join([
        "笔数      : %d" % s["n_trades"],
        "胜率      : %.1f%%" % (s["win_rate"] * 100.0),
        "总点数    : %+.1f" % s["total_points"],
        "净盈亏    : %+.2f" % s["total_pnl"],
        "每笔点数  : %+.2f" % s["avg_points"],
        "最大单笔  : %+.1f / %+.1f" % (s["max_win"], s["max_loss"]),
        "最大回撤  : %.2f" % s["max_drawdown"],
        "多单      : %d 笔 %+.1f 点" % (s["long_trades"], s["long_points"]),
        "空单      : %d 笔 %+.1f 点" % (s["short_trades"], s["short_points"]),
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tickbt", description="tick 数据回测小工具")
    sub = ap.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="跑一次回测")
    r.add_argument("--data", required=True, help="tick 数据（parquet/csv）")
    r.add_argument("--config", required=True, help="策略条件 JSON")
    r.add_argument("--out", default="trades.csv", help="逐笔输出 CSV（默认 trades.csv）")

    rp = sub.add_parser("report", help="跑回测并生成 HTML 报告")
    rp.add_argument("--data", required=True, help="tick 数据（parquet/csv）")
    rp.add_argument("--config", required=True, help="策略条件 JSON")
    rp.add_argument("--out", default="report.html", help="输出 HTML 报告文件")
    rp.add_argument("--title", default="策略回测报告", help="报告标题")

    sub.add_parser("indicators", help="列出支持的全部指标")

    a = ap.parse_args(argv)
    if a.cmd == "indicators":
        print(describe())
        return 0
    if a.cmd not in ("run", "report"):
        ap.print_help()
        return 0

    with open(a.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    ticks = load_ticks(a.data)

    if a.cmd == "report":
        from .report import build_report
        p = build_report(ticks, cfg, out=a.out, title=a.title)
        print("报告已生成: %s (%d 行)" % (p, sum(1 for _ in open(p, "r", encoding="utf-8"))))
        return 0

    res = run_backtest(ticks, cfg)
    tdf = res["trades"]
    tdf.to_csv(a.out, index=False, encoding="utf-8-sig")
    print("数据: %s  %d 笔 tick" % (a.data, len(ticks)))
    print(_fmt_summary(res["summary"]))
    print("逐笔: %s (%d 行)" % (os.path.abspath(a.out), len(tdf)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
