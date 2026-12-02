# Australian Property Outlook

A forecasting model for Australian dwelling prices, nationally and for all eight states and territories, over the
next **3, 6, 12 and 24 months**. It pulls official RBA and ABS data, re-fits itself, back-tests itself and rebuilds a
dashboard every month.

> **General information only.** Not financial or property advice. Forecasts are statistical estimates and can be
> wrong. Content must be reviewed by a licensed adviser before use with clients or publication.

This folder is separate from the trading-desk roles in the rest of this repository and doesn't touch them.

## What you get

| File | What it is |
|---|---|
| `output/dashboard.html` | The page to read: bottom line, forecast table, state-by-state charts, conditions, back-test |
| `output/forecast.csv` | Every state × horizon: middle estimate, 80% range, chance of a fall, chance of a 5%+ fall or rise |
| `output/forecast.json` | Everything the dashboard is built from |

## Running it

```bash
cd property-outlook
pip install -r requirements.txt
python run.py            # download fresh data, fit, forecast, build the dashboard
python run.py --offline  # re-run on data already downloaded
```

**Monthly refresh.** `.github/workflows/property-outlook.yml` runs `run.py` at 10am AWST on the 20th of each month
(after the ABS Labour Force release) and commits the new `output/`. GitHub only runs scheduled workflows from the
repository's default branch, so this starts once the folder is merged into `main`. It can also be run on demand from
the Actions tab ("Run workflow").

## Data

| Input | Source | Frequency | By state? |
|---|---|---|---|
| Mean dwelling price (target) | ABS Total Value of Dwellings (`RES_DWELL_ST`) | Quarterly, 2011– | Yes |
| Price history 2002–2011 | ABS Residential Property Price Index (`RPPI`, discontinued 2021), capital cities | Quarterly | Capital city |
| Unemployment rate (trend) | ABS Labour Force (`LF`) | Monthly | Yes |
| New home lending, owner-occupier + investor, ex-refinancing | ABS Lending Indicators (`LEND_HOUSING`) | Quarterly | Yes |
| Population | ABS ERP (`ERP_Q`) | Quarterly (≈6-month lag) | Yes |
| Rents | ABS CPI rents, 8 capitals (`CPI`) | Quarterly | No |
| Cash rate | RBA F1.1 | Monthly | No |
| Discounted variable owner-occupier mortgage rate | RBA F5 | Monthly | No |
| Housing credit growth (shown, not modelled) | RBA D1 | Monthly | No |

ABS data comes from the ABS Data API (`data.api.abs.gov.au`); RBA data from its statistical-table CSVs.

## Method

1. **Panel.** 8 states × quarters from 2003. Target: log change in mean dwelling price *h* quarters ahead, *h* = 1–9.
2. **Inputs.** Last-quarter and 12-month price change, price vs its 5-year average, 12-month change in the mortgage
   rate, 6-month change in unemployment, 12-month growth in new lending, 12-month population growth (lagged two
   quarters to match when it's published), 12-month rent growth.
3. **Model.** One ridge regression per horizon, pooled across states, predicting each state's growth **above or below
   its own long-run trend** (the expanding average of its past quarterly growth). Inputs are standardised; λ = 1000.
   Each input is sign-constrained to its economic direction (higher rates and unemployment can only lower the
   forecast; more lending, population and rent growth can only raise it).
4. **"From today."** ABS prices lag about a quarter. The model forecasts from the last reading, estimates where
   prices are now, and reports each horizon from now.
5. **Ranges and probabilities.** Taken from the back-test's own errors, centred on zero and scaled by each state's
   price volatility. National = states weighted by the value of their dwelling stock.
6. **Back-test.** Expanding window from 2010: re-fit using only data available at each quarter, forecast, score.
   Benchmarks: "no change" and "long-run trend".

### Back-test results (December 2026 run)

| Horizon | Better than "no change" (RMSE) | vs long-run trend | Direction right | In 80% range |
|---|---|---|---|---|
| 3m | +3% | +1% | 63% | 77% |
| 6m | +3% | −1% | 67% | 75% |
| 12m | +10% | −2% | 76% | 78% |
| 24m | +17% | −2% | 83% | 79% |

**Read this honestly.** The economic inputs add only a small edge over each state's trend, which is typical for
house-price models. Its ranges are well calibrated. Its middle estimate has almost never called a fall before it
happened, and the chance-of-fall figures were roughly right on average but didn't separate risky quarters from safe
ones well. Treat it as a disciplined baseline and a way to see *which* conditions are pushing each state, not as a
timing tool.

Design choices that were tested and rejected: an unconstrained, lightly shrunk regression fitted the past well but
forecast worse than trend out of sample (rising unemployment came out as *good* for prices, a spurious fit).

## Known gaps

- The ABS mean price includes unsold stock and mix shifts; it is smoother than Cotality's hedonic index (paid).
- No supply (approvals, completions), arrears (APRA, S&P SPIN) or credit-policy inputs yet.
- Rents and rates are national.
- History covers ~23 years; a shock unlike the GFC, 2017–19, COVID or 2022 hikes will be missed.
