"""Turn the raw downloads into one tidy quarterly panel: one row per state per quarter."""
from __future__ import annotations

import io
import pathlib

import numpy as np
import pandas as pd

RAW = pathlib.Path(__file__).parent / "data" / "raw"

STATES = {  # ABS region code -> (short name, RPPI capital city code)
    "1": ("NSW", "1GSYD"),
    "2": ("VIC", "2GMEL"),
    "3": ("QLD", "3GBRI"),
    "4": ("SA", "4GADE"),
    "5": ("WA", "5GPER"),
    "6": ("TAS", "6GHOB"),
    "7": ("NT", "7GDAR"),
    "8": ("ACT", "8ACTE"),
}
NAME_TO_SHORT = {
    "New South Wales": "NSW", "Victoria": "VIC", "Queensland": "QLD", "South Australia": "SA",
    "Western Australia": "WA", "Tasmania": "TAS", "Northern Territory": "NT",
    "Australian Capital Territory": "ACT", "Australia": "AUS",
}


def _abs(name: str) -> pd.DataFrame:
    d = pd.read_csv(RAW / name, dtype=str)
    d["value"] = pd.to_numeric(d["OBS_VALUE"], errors="coerce")
    return d


def _q(s: pd.Series) -> pd.PeriodIndex:
    return pd.PeriodIndex(s.str.replace("-Q", "Q"), freq="Q")


def _rba(name: str) -> pd.DataFrame:
    lines = (RAW / name).read_text(encoding="latin-1").splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("Series ID"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:])))
    df = df.rename(columns={"Series ID": "date"})
    df["date"] = pd.to_datetime(df["date"], dayfirst=True, format="mixed")
    return df.set_index("date").apply(pd.to_numeric, errors="coerce")


def prices() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Mean dwelling price by state (ABS, 2011-Q3 onward), back-cast before 2011 with the capital-city RPPI.

    Returns (price wide frame, dwelling stock value wide frame, meta)."""
    d = _abs("abs_dwelling_mean_price.csv")
    d["q"] = _q(d["TIME_PERIOD"])
    d["st"] = d["Region"].map(NAME_TO_SHORT)
    mean = d[d["MEASURE"] == "5"].pivot_table(index="q", columns="st", values="value")  # $000
    stock = d[d["MEASURE"] == "1"].pivot_table(index="q", columns="st", values="value")  # $m
    status = d[d["MEASURE"] == "5"].groupby("q")["OBS_STATUS"].agg(lambda s: ",".join(sorted(set(s.dropna()))))

    r = _abs("abs_rppi.csv")
    r = r[(r["MEASURE"] == "1") & (r["PROPERTY_TYPE"] == "3")]
    r["q"] = _q(r["TIME_PERIOD"])
    rppi = r.pivot_table(index="q", columns="REGION", values="value")

    out = mean.copy()
    full_idx = pd.period_range(rppi.index.min(), mean.index.max(), freq="Q")
    out = out.reindex(full_idx)
    splice = mean.index.min()
    for code, (st, city) in STATES.items():
        if city in rppi and splice in rppi.index:
            ratio = rppi[city] / rppi.loc[splice, city]
            back = ratio * mean.loc[splice, st]
            out.loc[out.index < splice, st] = back[back.index < splice]
    # national: back-cast with the 8-capital weighted average
    ratio = rppi["100"] / rppi.loc[splice, "100"]
    out.loc[out.index < splice, "AUS"] = (ratio * mean.loc[splice, "AUS"])[ratio.index < splice]
    meta = {
        "splice_quarter": str(splice),
        "last_price_quarter": str(mean.index.max()),
        "last_price_status": status.get(mean.index.max(), ""),
    }
    return out, stock, meta


def unemployment() -> pd.DataFrame:
    d = _abs("abs_unemployment.csv")
    d["m"] = pd.PeriodIndex(d["TIME_PERIOD"], freq="M")
    d["st"] = d["Region"].map(NAME_TO_SHORT)
    return d.pivot_table(index="m", columns="st", values="value")


def lending() -> pd.DataFrame:
    d = _abs("abs_lending.csv")
    d["q"] = _q(d["TIME_PERIOD"])
    d["st"] = d["Region"].map(NAME_TO_SHORT)
    return d.pivot_table(index="q", columns="st", values="value", aggfunc="sum")  # owner-occ + investor


def population() -> pd.DataFrame:
    d = _abs("abs_population.csv")
    d["q"] = _q(d["TIME_PERIOD"])
    d["st"] = d["Region"].map(NAME_TO_SHORT)
    return d.pivot_table(index="q", columns="st", values="value")


def rents() -> pd.Series:
    d = _abs("abs_rents.csv")
    d["q"] = _q(d["TIME_PERIOD"])
    return d.groupby("q")["value"].mean()


def rates() -> pd.DataFrame:
    """Monthly cash rate and discounted variable owner-occupier mortgage rate (back-filled pre-2004 with cash + spread)."""
    f1 = _rba("rba_f1_1.csv")["FIRMMCRT"].dropna()
    f5 = _rba("rba_f5.csv")["FILRHLBVD"].dropna()
    cash = f1.resample("ME").last().ffill()
    mort = f5.resample("ME").last()
    df = pd.DataFrame({"cash": cash, "mortgage": mort})
    first = df["mortgage"].first_valid_index()
    spread = (df["mortgage"] - df["cash"]).loc[first:].iloc[:12].mean()
    df.loc[:first, "mortgage"] = df.loc[:first, "mortgage"].fillna(df["cash"] + spread)
    df["mortgage"] = df["mortgage"].ffill()
    df.index = df.index.to_period("M")
    return df


def credit() -> pd.Series:
    return _rba("rba_d1.csv")["DGFACH12"].dropna().resample("ME").last().to_period("M")


def to_quarter(m: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Quarter-end value of a monthly series."""
    q = m.copy()
    q.index = q.index.asfreq("Q")
    return q.groupby(level=0).last()


def build() -> dict:
    price, stock, meta = prices()
    un_m = unemployment()
    rt_m = rates()
    cr_m = credit()
    lend = lending()
    pop = population()
    rent = rents()

    un_q = to_quarter(un_m)
    rt_q = to_quarter(rt_m)

    return {
        "price": price, "stock": stock, "unemp_m": un_m, "unemp_q": un_q, "rates_m": rt_m, "rates_q": rt_q,
        "credit_m": cr_m, "lending": lend, "pop": pop, "rent": rent, "meta": meta,
    }


if __name__ == "__main__":
    b = build()
    print(b["meta"])
    print(b["price"].tail(6).round(1))
    print(np.log(b["price"]).diff(4).tail(4).round(3))
