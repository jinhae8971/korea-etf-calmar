# -*- coding: utf-8 -*-
"""Last extended-hours price vs. the regular close, for the narrative's after_hours line.

python3 afterhours.py [SYM ...]      (default: QQQ SPY SOXX DRAM NVDA MU)
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import brief as B  # noqa: E402

for sym in sys.argv[1:] or ["QQQ", "SPY", "SOXX", "DRAM", "NVDA", "MU"]:
    try:
        df, meta = B.yahoo(sym, "5m", "1d", prepost=True, tries=3)
        end = pd.Timestamp(meta["currentTradingPeriod"]["regular"]["end"], unit="s", tz="UTC").tz_convert(B.ET)
        close = float(meta["regularMarketPrice"])
        ext = df[df.index >= end]["close"]
        tail = (f"ext {ext.iloc[-1]:10.2f} ({(ext.iloc[-1] / close - 1) * 100:+.2f}%) @ {ext.index[-1]:%m-%d %H:%M} ET"
                if len(ext) else "ext n/a")
        print(f"{sym:6s} close {close:10.2f}  {tail}")
    except Exception as e:  # noqa: BLE001
        print(f"{sym:6s} failed: {e}")
