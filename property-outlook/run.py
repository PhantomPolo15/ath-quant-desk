"""One command for the monthly refresh: download -> model -> dashboard.

    python run.py            # full refresh
    python run.py --offline  # re-run the model on the data already in data/raw/
"""
from __future__ import annotations

import json
import pathlib
import sys

import fetch
import model
import report

OUT = pathlib.Path(__file__).parent / "output"


def main() -> None:
    if "--offline" not in sys.argv:
        print("1/3 Downloading RBA and ABS data")
        fetch.main()
    print("2/3 Fitting, back-testing and forecasting")
    r = model.run()
    OUT.mkdir(exist_ok=True)
    (OUT / "forecast.json").write_text(json.dumps(r, indent=1))
    # a flat CSV for spreadsheets / Notion
    rows = ["state,horizon_months,target_quarter,median_change,low_10,high_90,p_fall,p_fall_5pct,p_rise_5pct"]
    for m, h in r["horizons"].items():
        for s, d in h["states"].items():
            rows.append(f"{s},{m},{h['target_quarter']},{d['median']:.4f},{d['low']:.4f},{d['high']:.4f},"
                        f"{d['p_fall']:.3f},{d['p_fall_5']:.3f},{d['p_rise_5']:.3f}")
    (OUT / "forecast.csv").write_text("\n".join(rows) + "\n")
    print("3/3 Building dashboard")
    report.main()
    nat = r["horizons"][12]["states"]["AUS"]
    print(f"Done. National 12m middle estimate {nat['median']*100:+.1f}% "
          f"(80% range {nat['low']*100:+.1f}% to {nat['high']*100:+.1f}%), chance of a fall {nat['p_fall']*100:.0f}%.")


if __name__ == "__main__":
    main()
