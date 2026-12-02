"""Download the raw inputs from the RBA and the ABS.

Every file lands in data/raw/ exactly as the source published it, so each run can be audited.
"""
from __future__ import annotations

import pathlib
import time

import requests

RAW = pathlib.Path(__file__).parent / "data" / "raw"
UA = {"User-Agent": "property-outlook/1.0 (research script)"}
ABS = "https://data.api.abs.gov.au/rest/data/{flow}/{key}?format=csvfilewithlabels"
RBA = "https://www.rba.gov.au/statistics/tables/csv/{table}-data.csv"

# name -> (url, what it is)
SOURCES = {
    # ---- ABS: prices ----
    "abs_dwelling_mean_price.csv": (
        ABS.format(flow="RES_DWELL_ST", key="all"),
        "ABS Total Value of Dwellings: mean dwelling price and stock value by state (quarterly, 2011-)",
    ),
    "abs_rppi.csv": (
        ABS.format(flow="RPPI", key="all"),
        "ABS Residential Property Price Index, capital cities (quarterly, 2002-2021, discontinued)",
    ),
    # ---- ABS: demand drivers ----
    "abs_unemployment.csv": (
        ABS.format(flow="LF", key="M13.3.1599.30..M"),
        "ABS Labour Force: unemployment rate, persons, trend, by state (monthly)",
    ),
    "abs_lending.csv": (
        ABS.format(flow="LEND_HOUSING", key="FIN_VAL.NEWCOMMITS.DV8368.TOTDWELL.TOT.DV5167+DV5168.20..Q"),
        "ABS Lending Indicators: value of new owner-occupier and investor dwelling loans, seasonally adjusted, by state",
    ),
    "abs_population.csv": (
        ABS.format(flow="ERP_Q", key="1.3.TOT..Q"),
        "ABS National, State and Territory Population: estimated resident population (quarterly)",
    ),
    "abs_rents.csv": (
        ABS.format(flow="CPI", key="1.30014.10..Q"),
        "ABS CPI: rents index, weighted average of eight capital cities (quarterly)",
    ),
    # ---- RBA ----
    "rba_f1_1.csv": (RBA.format(table="f1.1"), "RBA F1.1: cash rate target"),
    "rba_f5.csv": (RBA.format(table="f5"), "RBA F5: indicator lending rates (discounted variable owner-occupier)"),
    "rba_d1.csv": (RBA.format(table="d1"), "RBA D1: housing credit growth"),
}


def get(url: str) -> bytes:
    last = None
    for attempt in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=180)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:  # network blips: back off and retry
            last = e
            time.sleep(2 ** attempt * 3)
    raise RuntimeError(f"Could not download {url}: {last}")


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name, (url, desc) in SOURCES.items():
        body = get(url)
        if len(body) < 500:
            raise RuntimeError(f"{name}: response too small, source may have changed: {body[:200]!r}")
        (RAW / name).write_bytes(body)
        print(f"  ok  {name:32s} {len(body)/1024:8.0f} KB  {desc}")


if __name__ == "__main__":
    main()
