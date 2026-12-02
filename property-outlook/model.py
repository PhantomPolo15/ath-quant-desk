"""Forecast dwelling price changes by state for the next 3, 6, 12 and 24 months.

Method (plain version in README.md):
  * Panel of 8 states x quarters (2003 onward). Target = log change in the state's dwelling price h quarters ahead.
  * One "direct" ridge regression per horizon h = 1..9 quarters, pooled across states with a separate intercept for
    each state. Inputs are standardised.
  * Honest test: an expanding-window back-test. At every quarter since 2010 the model is re-fitted only on data it
    would have had at the time, then scored against what actually happened, alongside two simple benchmarks.
  * Ranges and probabilities come from the back-test's own forecast errors, not from textbook formulas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import build

STATES = ["NSW", "VIC", "QLD", "SA", "WA", "TAS", "NT", "ACT"]
HORIZONS_M = [3, 6, 12, 24]
MAX_H = 9
RIDGE_LAMBDA = 1000.0        # shrinkage on standardised inputs: a modest tilt away from trend (see README, back-test)
SIGN_CONSTRAINTS = True      # an input may only push prices the way economics says it should
ANCHOR_TO_DRIFT = True       # model = each state's long-run trend growth + an adjustment for today's conditions
BACKTEST_START = pd.Period("2010Q1", freq="Q")
POP_LAG = 2                  # ERP is published ~6 months after the quarter: only use what was known

FEATURES = {
    "mom_1q": "Price change last quarter",
    "mom_1y": "Price change last 12 months",
    "gap_5y": "Price vs its 5-year average",
    "d_mortgage_1y": "Change in mortgage rate, 12 months",
    "d_unemp_6m": "Change in unemployment rate, 6 months",
    "lending_1y": "Growth in new home lending, 12 months",
    "pop_1y": "Population growth, 12 months",
    "rents_1y": "Rent growth (capital cities), 12 months",
}

# expected direction of each input's effect on future prices (+1 up, -1 down)
SIGNS = {"mom_1q": 1, "mom_1y": 1, "gap_5y": -1, "d_mortgage_1y": -1, "d_unemp_6m": -1,
         "lending_1y": 1, "pop_1y": 1, "rents_1y": 1}


# --------------------------------------------------------------------------------------------- features
def features(b: dict, live: bool = False) -> pd.DataFrame:
    """Long frame indexed by (quarter, state) with the model inputs.

    live=True overwrites the last price quarter's rate and unemployment inputs with the newest monthly readings
    (used only for the forecast row, never for training)."""
    lp = np.log(b["price"][STATES])
    rows = {}
    rows["mom_1q"] = lp.diff(1)
    rows["mom_1y"] = lp.diff(4)
    rows["gap_5y"] = lp - lp.rolling(20, min_periods=12).mean()

    mort = b["rates_q"]["mortgage"].reindex(lp.index)
    rows["d_mortgage_1y"] = pd.DataFrame({s: mort.diff(4) for s in STATES})

    un = b["unemp_q"][STATES].reindex(lp.index)
    rows["d_unemp_6m"] = un.diff(2)

    lend = np.log(b["lending"][STATES]).reindex(lp.index)
    rows["lending_1y"] = lend.diff(4)

    pop = np.log(b["pop"][STATES]).diff(4).shift(POP_LAG)
    rows["pop_1y"] = pop.reindex(lp.index).ffill(limit=4)

    rent = np.log(b["rent"]).diff(4).reindex(lp.index)
    rows["rents_1y"] = pd.DataFrame({s: rent for s in STATES}).ffill(limit=2)

    if live:
        last = lp.index.max()
        rm, um = b["rates_m"], b["unemp_m"]
        rows["d_mortgage_1y"].loc[last] = rm["mortgage"].iloc[-1] - rm["mortgage"].iloc[-13]
        for s in STATES:
            rows["d_unemp_6m"].loc[last, s] = um[s].dropna().iloc[-1] - um[s].dropna().iloc[-7]

    long = pd.concat({k: v.stack(future_stack=True) for k, v in rows.items()}, axis=1)
    long.index.names = ["q", "state"]
    return long


def targets(b: dict) -> pd.DataFrame:
    lp = np.log(b["price"][STATES])
    t = {h: (lp.shift(-h) - lp) for h in range(1, MAX_H + 1)}
    # each state's average quarterly growth using only history up to that quarter (the "anchor")
    t["drift"] = lp.diff().expanding(min_periods=8).mean()
    long = pd.concat({h: v.stack(future_stack=True) for h, v in t.items()}, axis=1)
    long.index.names = ["q", "state"]
    return long


# --------------------------------------------------------------------------------------------- ridge
class Ridge:
    """Ridge regression on standardised inputs with an unpenalised intercept per state."""

    def fit(self, X: pd.DataFrame, y: pd.Series, lam: float | None = None) -> "Ridge":
        lam = RIDGE_LAMBDA if lam is None else lam
        self.mu, self.sd = X.mean(), X.std().replace(0, 1)
        Z = ((X - self.mu) / self.sd).to_numpy()
        st = X.index.get_level_values("state")
        D = np.column_stack([(st == s).astype(float) for s in STATES])
        A = np.hstack([Z, D])
        lam_state = lam if ANCHOR_TO_DRIFT else 1e-6
        yv = y.to_numpy()
        # economic sign constraints: drop any input whose fitted sign contradicts the expected direction, refit
        sign = np.array([SIGNS[c] for c in X.columns], dtype=float)
        active = np.ones(Z.shape[1], dtype=bool)
        while True:
            Aa = np.hstack([Z[:, active], D])
            pa = np.diag([lam] * int(active.sum()) + [lam_state] * D.shape[1])
            ba = np.linalg.solve(Aa.T @ Aa + pa, Aa.T @ yv)
            full = np.zeros(Z.shape[1])
            full[active] = ba[: int(active.sum())]
            wrong = active & (full * sign < 0)
            if not SIGN_CONSTRAINTS or not wrong.any():
                break
            worst = np.argmin(np.where(wrong, full * sign, np.inf))
            active[worst] = False
        beta = np.concatenate([full, ba[int(active.sum()):]])
        self.coef = pd.Series(beta[: Z.shape[1]], index=X.columns)
        self.alpha = pd.Series(beta[Z.shape[1]:], index=STATES)
        return self

    def z(self, X: pd.DataFrame) -> pd.DataFrame:
        return (X - self.mu) / self.sd

    def predict(self, X: pd.DataFrame) -> pd.Series:
        st = X.index.get_level_values("state")
        return self.z(X) @ self.coef + self.alpha.reindex(st).to_numpy()


def _train(F: pd.DataFrame, Y: pd.DataFrame, h: int, upto: pd.Period) -> Ridge | None:
    """Fit horizon h using only rows whose outcome was known by quarter `upto`."""
    q = F.index.get_level_values("q")
    ok = (q + h <= upto)
    data = pd.concat([F[ok], Y.loc[ok, [h, "drift"]]], axis=1).dropna()
    if len(data) < 120:
        return None
    y = data[h] - (h * data["drift"] if ANCHOR_TO_DRIFT else 0.0)
    m = Ridge().fit(data[list(FEATURES)], y)
    m.h = h
    return m


def predict(m: Ridge, X: pd.DataFrame, Y: pd.DataFrame) -> pd.Series:
    """Forecast log change: the model's adjustment plus (if anchored) the state's long-run trend growth."""
    p = m.predict(X)
    if ANCHOR_TO_DRIFT:
        p = p + m.h * Y["drift"].reindex(X.index).to_numpy()
    return p


# --------------------------------------------------------------------------------------------- back-test
def backtest(F: pd.DataFrame, Y: pd.DataFrame, b: dict) -> pd.DataFrame:
    """Expanding window. Returns per (origin, state, h): model forecast, actual and benchmark forecasts."""
    lp = np.log(b["price"][STATES])
    quarters = sorted(set(F.index.get_level_values("q")))
    last = max(quarters)
    out = []
    for T in [q for q in quarters if BACKTEST_START <= q < last]:
        XT = F.xs(T, level="q", drop_level=False).dropna()
        if XT.empty:
            continue
        drift = Y["drift"].xs(T, level="q")  # each state's average quarterly growth to date
        for h in range(1, MAX_H + 1):
            m = _train(F, Y, h, T)
            if m is None:
                continue
            pred = predict(m, XT, Y)
            for (q, s), p in pred.items():
                out.append({"origin": T, "state": s, "h": h, "pred": p, "drift": drift[s] * h,
                            "actual": Y.loc[(q, s), h] if (q, s) in Y.index else np.nan})
    return pd.DataFrame(out)


def composite(bt: pd.DataFrame, g: int, k: int) -> pd.DataFrame:
    """Change from quarter origin+g ('now') to origin+g+k, built from the direct forecasts."""
    wide = bt.pivot_table(index=["origin", "state"], columns="h", values=["pred", "actual", "drift"])
    def leg(col, hh):
        return wide[(col, hh)] if hh > 0 else 0.0
    res = pd.DataFrame({
        "pred": leg("pred", g + k) - leg("pred", g),
        "actual": leg("actual", g + k) - leg("actual", g),
        "drift": leg("drift", g + k) - leg("drift", g),
    })
    res["naive"] = 0.0
    return res.dropna()


def score(c: pd.DataFrame) -> dict:
    e = c["actual"] - c["pred"]
    def rmse(x):
        return float(np.sqrt(np.mean(np.square(x))))
    big_fall = c["actual"] < np.log(0.95)
    return {
        "n": int(len(c)),
        "rmse_model": rmse(e),
        "rmse_drift": rmse(c["actual"] - c["drift"]),
        "rmse_no_change": rmse(c["actual"]),
        "mae_model": float(np.mean(np.abs(e))),
        "direction_hit": float(np.mean(np.sign(c["pred"]) == np.sign(c["actual"]))),
        "falls_seen": int((c["actual"] < 0).sum()),
        "falls_called": float(np.mean(c.loc[c["actual"] < 0, "pred"] < 0)) if (c["actual"] < 0).any() else None,
        "big_falls_seen": int(big_fall.sum()),
    }


# --------------------------------------------------------------------------------------------- forecast
def run() -> dict:
    b = build.build()
    F = features(b)
    Y = targets(b)
    Flive = features(b, live=True)

    last = b["price"].index.max()
    today = pd.Timestamp.today().to_period("Q")
    g = max(int((today - last).n), 0)  # quarters between the last ABS price reading and today

    bt = backtest(F, Y, b)

    X_now = Flive.xs(last, level="q", drop_level=False)
    models = {h: _train(F, Y, h, last) for h in range(1, MAX_H + 1)}
    pred = {h: predict(models[h], X_now, Y).droplevel("q") for h in models}
    pred[0] = pd.Series(0.0, index=STATES)

    # dwelling stock weights for the national roll-up
    stock = b["stock"].loc[last, STATES]
    w = stock / stock.sum()
    vol = np.log(b["price"][STATES]).diff().loc["2003":].std()
    rel_vol = vol / vol.mean()

    horizons = {}
    for months in HORIZONS_M:
        k = months // 3
        c = composite(bt, g, k)
        # errors scaled by state volatility so a calm state does not inherit Darwin's swings
        st = c.index.get_level_values("state")
        scaled_err = (c["actual"] - c["pred"]) / rel_vol.reindex(st).to_numpy()
        # centre the errors on zero: the back-test period's own luck (e.g. the 2020-21 boom) should widen the
        # range, not shift every forecast up or down. The middle estimate is therefore the model's own forecast.
        scaled_err = scaled_err - np.median(scaled_err)
        # calibration only from errors since 2010; 80% interval coverage is checked in the report
        q10, q90 = np.quantile(scaled_err, [0.10, 0.90])
        cover = np.mean((c["actual"] >= c["pred"] + q10 * rel_vol.reindex(st).to_numpy()) &
                        (c["actual"] <= c["pred"] + q90 * rel_vol.reindex(st).to_numpy()))
        sc = score(c)
        sc["coverage_80"] = float(cover)

        per_state = {}
        for s in STATES:
            mu = pred[g + k][s] - pred[g][s]
            draws = mu + scaled_err.to_numpy() * rel_vol[s]
            per_state[s] = {
                "median": float(np.expm1(np.median(draws))),
                "point": float(np.expm1(mu)),
                "low": float(np.expm1(np.quantile(draws, 0.10))),
                "high": float(np.expm1(np.quantile(draws, 0.90))),
                "p_fall": float(np.mean(draws < 0)),
                "p_fall_5": float(np.mean(draws < np.log(0.95))),
                "p_rise_5": float(np.mean(draws > np.log(1.05))),
            }
        # national: stock-weighted state forecasts (ranges from the national back-test errors)
        nat_mu = float((pd.Series({s: pred[g + k][s] - pred[g][s] for s in STATES}) * w).sum())
        nat_c = c.copy()
        nat_c["w"] = w.reindex(st).to_numpy()
        nat = nat_c.groupby(level="origin").apply(
            lambda d: pd.Series({"pred": (d["pred"] * d["w"]).sum() / d["w"].sum(),
                                 "actual": (d["actual"] * d["w"]).sum() / d["w"].sum()}))
        nat_err = (nat["actual"] - nat["pred"]).to_numpy()
        nat_err = nat_err - np.median(nat_err)
        nd = nat_mu + nat_err
        per_state["AUS"] = {
            "median": float(np.expm1(np.median(nd))), "point": float(np.expm1(nat_mu)),
            "low": float(np.expm1(np.quantile(nd, 0.10))), "high": float(np.expm1(np.quantile(nd, 0.90))),
            "p_fall": float(np.mean(nd < 0)), "p_fall_5": float(np.mean(nd < np.log(0.95))),
            "p_rise_5": float(np.mean(nd > np.log(1.05))),
        }
        horizons[months] = {"target_quarter": str(today + k), "states": per_state, "backtest": sc}

    # what is driving the 12-month call: contribution of each input (in % points of price change)
    k12 = 4
    drivers = {}
    for s in STATES:
        m1, m0 = models[g + k12], models[g] if g > 0 else None
        z = m1.z(X_now.xs(s, level="state")).iloc[0]
        contrib = z * m1.coef
        if m0 is not None:
            contrib = contrib - m0.z(X_now.xs(s, level="state")).iloc[0] * m0.coef
        drivers[s] = {k: float(v * 100) for k, v in contrib.items()}

    # nowcast (where prices probably are today, vs the last ABS reading)
    nowcast = {s: float(np.expm1(pred[g][s])) for s in STATES} if g > 0 else {s: 0.0 for s in STATES}

    # a compact history + fan for charts
    hist = b["price"][STATES + ["AUS"]].loc["2014Q1":]
    fan = {}
    for s in STATES + ["AUS"]:
        base = float(b["price"].loc[last, s]) * (1 + (nowcast.get(s) if s != "AUS" else
                                                        float((pd.Series(nowcast) * w).sum())))
        pts = [{"q": str(today), "mid": base, "low": base, "high": base}]
        for months in HORIZONS_M:
            r = horizons[months]["states"][s]
            pts.append({"q": horizons[months]["target_quarter"], "mid": base * (1 + r["median"]),
                        "low": base * (1 + r["low"]), "high": base * (1 + r["high"])})
        fan[s] = pts

    snap = Flive.xs(last, level="q")[list(FEATURES)]
    snapshot = {s: {k: float(snap.loc[s, k]) for k in FEATURES} for s in STATES}
    snapshot_extra = {
        "cash_rate": float(b["rates_m"]["cash"].iloc[-1]),
        "cash_rate_month": str(b["rates_m"].index[-1]),
        "mortgage_rate": float(b["rates_m"]["mortgage"].iloc[-1]),
        "housing_credit_12m": float(b["credit_m"].iloc[-1]),
        "credit_month": str(b["credit_m"].index[-1]),
        "unemp_latest": {s: float(b["unemp_m"][s].dropna().iloc[-1]) for s in STATES + ["AUS"]},
        "unemp_month": str(b["unemp_m"].index[-1]),
        "lending_quarter": str(b["lending"].dropna(how="all").index[-1]),
        "pop_quarter": str(b["pop"].dropna(how="all").index[-1]),
    }

    return {
        "generated": pd.Timestamp.now(tz="Australia/Perth").strftime("%Y-%m-%d %H:%M AWST"),
        "meta": {**b["meta"], "current_quarter": str(today), "nowcast_gap_quarters": g,
                 "ridge_lambda": RIDGE_LAMBDA, "backtest_start": str(BACKTEST_START),
                 "training_rows": int(pd.concat([F, Y[1]], axis=1).dropna().shape[0])},
        "features": FEATURES,
        "coefficients_12m": {k: float(v) for k, v in models[g + k12].coef.items()},
        "horizons": horizons,
        "drivers_12m": drivers,
        "nowcast": nowcast,
        "price_latest": {s: float(b["price"].loc[last, s]) for s in STATES + ["AUS"]},
        "price_change_1y": {s: float(b["price"][s].pct_change(4).iloc[-1]) for s in STATES + ["AUS"]},
        "snapshot": snapshot,
        "snapshot_extra": snapshot_extra,
        "history": {s: [{"q": str(q), "v": float(v)} for q, v in hist[s].items()] for s in hist},
        "fan": fan,
    }


if __name__ == "__main__":
    import json
    r = run()
    print(json.dumps({m: {s: {k: round(v, 3) for k, v in d.items()} for s, d in h["states"].items()}
                      for m, h in r["horizons"].items()}, indent=1)[:3000])
    print(json.dumps({m: h["backtest"] for m, h in r["horizons"].items()}, indent=1))
