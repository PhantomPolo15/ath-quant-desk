"""Render output/forecast.json into a self-contained HTML dashboard (output/dashboard.html)."""
from __future__ import annotations

import html
import json
import pathlib

OUT = pathlib.Path(__file__).parent / "output"
ORDER = ["AUS", "NSW", "VIC", "QLD", "WA", "SA", "TAS", "ACT", "NT"]
NAMES = {"AUS": "Australia", "NSW": "New South Wales", "VIC": "Victoria", "QLD": "Queensland",
         "WA": "Western Australia", "SA": "South Australia", "TAS": "Tasmania", "ACT": "ACT", "NT": "Northern Territory"}
HLAB = {3: "3 months", 6: "6 months", 12: "12 months", 24: "24 months"}

SOURCES = [
    ("ABS — Total Value of Dwellings (mean dwelling price by state)",
     "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/total-value-dwellings/latest-release"),
    ("ABS — Residential Property Price Indexes (discontinued Dec 2021, used for 2002–2011 history)",
     "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/residential-property-price-indexes-eight-capital-cities/latest-release"),
    ("ABS — Labour Force, Australia (unemployment by state)",
     "https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release"),
    ("ABS — Lending Indicators (new housing loan commitments by state)",
     "https://www.abs.gov.au/statistics/economy/finance/lending-indicators/latest-release"),
    ("ABS — National, State and Territory Population",
     "https://www.abs.gov.au/statistics/people/population/national-state-and-territory-population/latest-release"),
    ("ABS — Consumer Price Index (rents)",
     "https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/consumer-price-index-australia/latest-release"),
    ("RBA — F1.1 Interest Rates and Yields: Money Market (cash rate)", "https://www.rba.gov.au/statistics/tables/#interest-rates"),
    ("RBA — F5 Indicator Lending Rates (mortgage rates)", "https://www.rba.gov.au/statistics/tables/#interest-rates"),
    ("RBA — D1 Growth in Selected Financial Aggregates (housing credit)", "https://www.rba.gov.au/statistics/tables/#money-credit"),
    ("ABS Data API (how the numbers are pulled)", "https://www.abs.gov.au/about/data-services/application-programming-interfaces-apis/data-api-user-guide"),
]


def pct(x: float, d: int = 1, sign: bool = True) -> str:
    s = f"{x*100:+.{d}f}%" if sign else f"{x*100:.{d}f}%"
    return s.replace("-", "−")


def money(k: float) -> str:  # input in $000
    return f"${k/1000:.2f}m" if k >= 1000 else f"${k:,.0f}k"


def tone(p_fall: float) -> str:
    return "down" if p_fall >= 0.5 else ("mixed" if p_fall >= 0.3 else "up")


# ------------------------------------------------------------------------------------------- charts
def fan_chart(hist: list, fan: list, w: int = 320, h: int = 150) -> str:
    pts = [(p["q"], p["v"]) for p in hist[-36:]]
    allv = [v for _, v in pts] + [p["low"] for p in fan] + [p["high"] for p in fan]
    lo, hi = min(allv) * 0.97, max(allv) * 1.03
    n = len(pts) + len(fan) - 1
    pad_l, pad_r, pad_t, pad_b = 4, 4, 10, 20

    def X(i):
        return pad_l + i * (w - pad_l - pad_r) / max(n - 1, 1)

    def Y(v):
        return pad_t + (hi - v) * (h - pad_t - pad_b) / (hi - lo)

    line = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, (_, v) in enumerate(pts))
    i0 = len(pts) - 1
    # first fan point is "now"; join it to the last observed point
    fx = [i0 + 1 + {0: 0, 1: 1, 2: 2, 3: 4, 4: 8}[j] * 1 for j in range(len(fan))]
    span = max(fx) - i0
    scale = (n - 1 - i0) / span if span else 1
    fxs = [i0 + (x - i0) * scale for x in fx]
    band = [f"{X(i0):.1f},{Y(pts[-1][1]):.1f}"] + [f"{X(x):.1f},{Y(p['high']):.1f}" for x, p in zip(fxs, fan)] + \
           [f"{X(x):.1f},{Y(p['low']):.1f}" for x, p in reversed(list(zip(fxs, fan)))]
    mid = [f"{X(i0):.1f},{Y(pts[-1][1]):.1f}"] + [f"{X(x):.1f},{Y(p['mid']):.1f}" for x, p in zip(fxs, fan)]
    first_year, last_q = pts[0][0][:4], fan[-1]["q"]
    grid = "".join(f'<line x1="{pad_l}" x2="{w-pad_r}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                   for v in [lo + (hi - lo) * f for f in (0.25, 0.5, 0.75)])
    return f'''<svg viewBox="0 0 {w} {h}" class="fan" role="img" aria-label="Price history and forecast range">
{grid}
<polygon points="{' '.join(band)}" class="band"/>
<polyline points="{line}" class="hist"/>
<polyline points="{' '.join(mid)}" class="mid"/>
<line x1="{X(i0):.1f}" x2="{X(i0):.1f}" y1="{pad_t}" y2="{h-pad_b}" class="now"/>
<circle cx="{X(i0):.1f}" cy="{Y(pts[-1][1]):.1f}" r="3.5" class="dot"/>
<text x="{pad_l}" y="{h-5}" class="ax">{first_year}</text>
<text x="{X(i0)-4:.1f}" y="{pad_t+2}" class="ax" text-anchor="end">Latest</text>
<text x="{w-pad_r}" y="{h-5}" class="ax" text-anchor="end">{last_q}</text>
</svg>'''


def driver_bars(drv: dict, labels: dict, w: int = 320) -> str:
    items = sorted(drv.items(), key=lambda kv: -abs(kv[1]))
    items = [kv for kv in items if abs(kv[1]) >= 0.05][:5]
    if not items:
        return '<p class="muted small">No input is moving this state far from its long-run trend.</p>'
    m = max(abs(v) for _, v in items) or 1
    rows, y = [], 0
    bh, gap, mid = 12, 22, w * 0.5
    for k, v in items:
        bw = abs(v) / m * (w * 0.5 - 50)
        x = mid if v >= 0 else mid - bw
        cls = "pos" if v >= 0 else "neg"
        rows.append(f'<text x="0" y="{y+10}" class="dl">{html.escape(labels[k])}</text>')
        rows.append(f'<rect x="{x:.1f}" y="{y+16}" width="{max(bw,1):.1f}" height="{bh}" class="{cls}"/>')
        tx = x + bw + 4 if v >= 0 else x - 4
        anchor = "start" if v >= 0 else "end"
        rows.append(f'<text x="{tx:.1f}" y="{y+26}" class="dv" text-anchor="{anchor}">{v:+.1f} pts</text>'.replace("-", "−"))
        y += bh + gap + 10
    H = y
    return f'''<svg viewBox="0 0 {w} {H}" class="drv" role="img" aria-label="What is pushing the 12-month forecast">
<line x1="{mid}" x2="{mid}" y1="14" y2="{H-6}" class="axis"/>{''.join(rows)}</svg>'''


# ------------------------------------------------------------------------------------------- page
def render(r: dict) -> str:
    H = r["horizons"]
    hz = [3, 6, 12, 24]
    meta = r["meta"]
    nat12 = H["12"]["states"]["AUS"] if "12" in H else H[12]["states"]["AUS"]
    H = {int(k): v for k, v in H.items()}
    st12 = {s: H[12]["states"][s] for s in ORDER}
    ranked = sorted([s for s in ORDER if s != "AUS"], key=lambda s: st12[s]["median"])
    weakest, strongest = ranked[0], ranked[-1]
    most_risk = max([s for s in ORDER if s != "AUS"], key=lambda s: st12[s]["p_fall"])
    ex = r["snapshot_extra"]

    bottom = (
        f"Nationally, the model's middle estimate is <b>{pct(nat12['median'])}</b> over the next 12 months, "
        f"with an 80% range of {pct(nat12['low'])} to {pct(nat12['high'])}. It puts the chance of national prices "
        f"being lower in 12 months at <b>{nat12['p_fall']*100:.0f}%</b>. Strongest state: <b>{NAMES[strongest]}</b> "
        f"({pct(st12[strongest]['median'])}). Weakest: <b>{NAMES[weakest]}</b> ({pct(st12[weakest]['median'])}). "
        f"Highest chance of a fall: <b>{NAMES[most_risk]}</b> ({st12[most_risk]['p_fall']*100:.0f}%)."
    )

    # ---- main table
    head = "".join(f"<th colspan='2'>{HLAB[m]}<span class='sub'>to {H[m]['target_quarter']}</span></th>" for m in hz)
    sub = "".join("<th class='sub2'>Middle (80% range)</th><th class='sub2'>Chance of fall</th>" for _ in hz)
    body = []
    for s in ORDER:
        cells = []
        for m in hz:
            d = H[m]["states"][s]
            cells.append(f"<td class='num'><b>{pct(d['median'])}</b><span class='rng'>{pct(d['low'],0)} to {pct(d['high'],0)}</span></td>"
                         f"<td class='num'><span class='pill {tone(d['p_fall'])}'>{d['p_fall']*100:.0f}%</span></td>")
        cls = " class='nat'" if s == "AUS" else ""
        body.append(f"<tr{cls}><th scope='row'>{NAMES[s]}<span class='rng'>{money(r['price_latest'][s])} · {pct(r['price_change_1y'][s])} last 12m</span></th>{''.join(cells)}</tr>")
    table = f"<div class='scroll'><table class='main'><thead><tr><th rowspan='2'>State</th>{head}</tr><tr>{sub}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"

    # ---- state cards
    cards = []
    for s in ORDER:
        d12 = H[12]["states"][s]
        drv = driver_bars(r["drivers_12m"][s], r["features"]) if s != "AUS" else \
            '<p class="muted small">National figures are the state forecasts weighted by the value of each state\'s housing stock.</p>'
        cards.append(f'''<article class="card">
<header><h3>{NAMES[s]}</h3><span class="pill {tone(d12['p_fall'])}">{pct(d12['median'])} in 12m</span></header>
{fan_chart(r['history'][s], r['fan'][s])}
<p class="small muted">Mean dwelling price, ABS. Shaded: 80% range to {H[24]['target_quarter']}.</p>
<h4>What's pushing the 12-month call</h4>
{drv}
</article>''')

    # ---- conditions snapshot
    feat = r["features"]
    snap_rows = []
    for s in [x for x in ORDER if x != "AUS"]:
        sn = r["snapshot"][s]
        snap_rows.append(
            f"<tr><th scope='row'>{s}</th><td class='num'>{ex['unemp_latest'][s]:.1f}%</td>"
            f"<td class='num'>{sn['d_unemp_6m']:+.2f} pts</td><td class='num'>{pct(sn['lending_1y'])}</td>"
            f"<td class='num'>{pct(sn['pop_1y'])}</td><td class='num'>{pct(sn['mom_1y'])}</td><td class='num'>{pct(sn['gap_5y'])}</td></tr>".replace("+-", "−"))
    snap = f'''<div class="kpis">
<div><span class="k">Cash rate</span><span class="v">{ex['cash_rate']:.2f}%</span><span class="s">RBA, {ex['cash_rate_month']}</span></div>
<div><span class="k">Variable mortgage rate</span><span class="v">{ex['mortgage_rate']:.2f}%</span><span class="s">Discounted, owner-occupier · {r['snapshot']['NSW']['d_mortgage_1y']:+.2f} pts in 12m</span></div>
<div><span class="k">Housing credit growth</span><span class="v">{ex['housing_credit_12m']:.1f}%</span><span class="s">12 months to {ex['credit_month']}</span></div>
<div><span class="k">Unemployment</span><span class="v">{ex['unemp_latest']['AUS']:.1f}%</span><span class="s">Trend, {ex['unemp_month']}</span></div>
</div>
<div class="scroll"><table class="snap"><thead><tr><th>State</th><th>Unemployment</th><th>Change, 6m</th><th>New lending, 12m</th><th>Population, 12m</th><th>Prices, 12m</th><th>Price vs 5-yr avg</th></tr></thead>
<tbody>{''.join(snap_rows)}</tbody></table></div>
<p class="small muted">Lending to {ex['lending_quarter']} (ABS, seasonally adjusted, owner-occupier plus investor, excluding refinancing). Population to {ex['pop_quarter']}. Prices to {meta['last_price_quarter']}.</p>'''

    # ---- trust table
    tr = []
    for m in hz:
        b = H[m]["backtest"]
        better = (1 - b["rmse_model"] / b["rmse_no_change"]) * 100
        vs_tr = (1 - b["rmse_model"] / b["rmse_drift"]) * 100
        tr.append(f"<tr><th scope='row'>{HLAB[m]}</th><td class='num'>{b['n']}</td><td class='num'>{b['mae_model']*100:.1f} pts</td>"
                  f"<td class='num'>{better:+.0f}%</td><td class='num'>{vs_tr:+.0f}%</td><td class='num'>{b['direction_hit']*100:.0f}%</td>"
                  f"<td class='num'>{b['coverage_80']*100:.0f}%</td><td class='num'>{b['falls_seen']}</td></tr>".replace("+-", "−").replace("-", "−"))
    trust = f'''<div class="scroll"><table class="snap"><thead><tr><th>Horizon</th><th>Test forecasts</th><th>Typical miss</th>
<th>Better than "no change"</th><th>Better than long-run trend</th><th>Direction right</th><th>Landed in 80% range</th><th>Falls that happened</th></tr></thead>
<tbody>{''.join(tr)}</tbody></table></div>'''

    src = "".join(f'<li><a href="{u}" rel="noopener">{html.escape(t)}</a></li>' for t, u in SOURCES)
    nowcast_note = ""
    if meta["nowcast_gap_quarters"] > 0:
        nowcast_note = (f"The latest ABS price reading is {meta['last_price_quarter']} (marked "
                        f"{'preliminary' if 'p' in meta['last_price_status'] else 'final'}). We are now in {meta['current_quarter']}, "
                        f"so the model first estimates where prices sit today, then measures each horizon from there.")

    return f'''<title>Australian Property Outlook</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* Layout: a single editorial column of flat sections on paper; summary first, then the table, then a grid of state cards. Square corners, mint rule, no shadows. */
:root {{
  --surface: #f7f5f2; --ink: #1a1a1a; --muted: #5a5a55; --forest: #1b4332; --mint: #52b788;
  --tint: #eae6de; --grid: #e3ded5; --up: #2f8a62; --down: #b4432f; --mixed: #8a6a12;
  --up-bg: #dcefe3; --down-bg: #f6dfd8; --mixed-bg: #f3e9c9; --band: rgba(82,183,136,.22); --link: #1b4332;
  --sans: "Helvetica World","Helvetica Neue",Helvetica,Arial,sans-serif;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --surface: #1a1a1a; --ink: #f7f5f2; --muted: #b5c0b8; --forest: #7fcda6; --mint: #52b788;
  --tint: #2a2a2a; --grid: #333330; --up: #7fcda6; --down: #f0a08e; --mixed: #e6c56b;
  --up-bg: #1f3a2d; --down-bg: #43231c; --mixed-bg: #3d3318; --band: rgba(82,183,136,.25); --link: #a9dcc2; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --surface: #1a1a1a; --ink: #f7f5f2; --muted: #b5c0b8; --forest: #7fcda6; --mint: #52b788;
  --tint: #2a2a2a; --grid: #333330; --up: #7fcda6; --down: #f0a08e; --mixed: #e6c56b;
  --up-bg: #1f3a2d; --down-bg: #43231c; --mixed-bg: #3d3318; --band: rgba(82,183,136,.25); --link: #a9dcc2; color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ background: var(--surface); color: var(--ink); font-family: var(--sans); font-size: 15px; line-height: 1.5;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); padding-block: 0 48px; }}
main {{ max-width: 1120px; margin: 0 auto; display: grid; gap: 44px; }}
main > * {{ min-width: 0; }}
.hero {{ padding-top: 36px; display: grid; gap: 14px; }}
.eyebrow {{ font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }}
h1 {{ font-size: clamp(30px, 5vw, 52px); line-height: 1.05; letter-spacing: -.015em; margin: 0; text-wrap: balance; }}
h2 {{ font-size: 22px; letter-spacing: -.01em; margin: 0 0 6px; text-wrap: balance; }}
h3 {{ font-size: 17px; margin: 0; }}
h4 {{ font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: 14px 0 6px; }}
.rule {{ width: 80px; height: 3px; background: var(--mint); }}
.lede {{ font-size: 18px; max-width: 70ch; margin: 0; }}
.small {{ font-size: 13px; }} .muted {{ color: var(--muted); }}
section > p {{ max-width: 72ch; }}
.bl {{ background: var(--forest); color: #f7f5f2; padding: 22px 24px; display: grid; gap: 8px; }}
:root[data-theme="dark"] .bl {{ color: #1a1a1a; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) .bl {{ color: #1a1a1a; }} }}
.bl .eyebrow {{ color: inherit; opacity: .8; }}
.bl p {{ margin: 0; font-size: 17px; max-width: 75ch; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 9px 10px; text-align: left; border-bottom: 2px solid var(--grid); vertical-align: top; }}
thead th {{ font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 700; }}
th .sub {{ display: block; text-transform: none; letter-spacing: 0; font-weight: 400; }}
.sub2 {{ font-size: 11px; }}
td.num {{ text-align: right; white-space: nowrap; }}
.rng {{ display: block; font-size: 12px; color: var(--muted); font-weight: 400; }}
table.main {{ min-width: 860px; }} table.main tbody th {{ white-space: nowrap; }}
tr.nat {{ background: var(--tint); }}
table.snap {{ min-width: 640px; }}
.pill {{ display: inline-block; padding: 2px 8px; font-size: 13px; font-weight: 700; }}
.pill.up {{ background: var(--up-bg); color: var(--up); }}
.pill.down {{ background: var(--down-bg); color: var(--down); }}
.pill.mixed {{ background: var(--mixed-bg); color: var(--mixed); }}
.legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; color: var(--muted); margin-top: 10px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 28px 24px; }}
.card {{ min-width: 0; border-top: 3px solid var(--mint); padding-top: 12px; }}
.card header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 6px; }}
svg {{ display: block; width: 100%; height: auto; }}
.fan .grid {{ stroke: var(--grid); stroke-width: 1; }}
.fan .band {{ fill: var(--band); stroke: none; }}
.fan .hist {{ fill: none; stroke: var(--ink); stroke-width: 2; }}
.fan .mid {{ fill: none; stroke: var(--mint); stroke-width: 2.5; }}
.fan .now {{ stroke: var(--muted); stroke-width: 1; stroke-dasharray: 2 3; }}
.fan .dot {{ fill: var(--ink); stroke: var(--surface); stroke-width: 2; }}
.fan .ax, .drv .dl, .drv .dv {{ fill: var(--muted); font-size: 10.5px; font-family: var(--sans); }}
.drv .dl {{ fill: var(--ink); font-size: 11.5px; }}
.drv .axis {{ stroke: var(--grid); stroke-width: 2; }}
.drv .pos {{ fill: var(--up); }} .drv .neg {{ fill: var(--down); }}
.kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 18px; margin-bottom: 18px; }}
.kpis div {{ display: grid; gap: 2px; border-top: 2px solid var(--grid); padding-top: 10px; min-width: 0; }}
.kpis .k {{ font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 700; }}
.kpis .v {{ font-size: 28px; font-weight: 700; letter-spacing: -.015em; }}
.kpis .s {{ font-size: 12px; color: var(--muted); }}
.two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 24px; }}
.two > div {{ min-width: 0; }}
ul {{ padding-left: 18px; margin: 6px 0; }} li {{ margin: 4px 0; }}
a {{ color: var(--link); }} a:focus-visible {{ outline: 2px solid var(--mint); outline-offset: 2px; }}
.disc {{ border-top: 3px solid var(--mint); padding-top: 14px; font-size: 13px; color: var(--muted); max-width: 80ch; }}
.plain {{ background: var(--tint); padding: 14px 16px; font-size: 14px; }}
.plain b {{ color: var(--ink); }}
</style>
<main>
<section class="hero">
  <span class="eyebrow">Dollars With Dan · Model run {html.escape(r['generated'])}</span>
  <h1>Australian Property Outlook</h1>
  <div class="rule"></div>
  <p class="lede">Where dwelling prices are likely to head over the next 3, 6, 12 and 24 months, nationally and by state. Built from RBA and ABS data and refreshed monthly.</p>
  <p class="small muted">{nowcast_note}</p>
</section>

<section class="bl" aria-label="Bottom line">
  <span class="eyebrow">Bottom line</span>
  <p>{bottom}</p>
  <p class="small" style="opacity:.85">These are ranges, not targets. In back-testing the model was about as accurate as each state's long-run trend and clearly better than assuming no change, but it has never reliably called the start of a downturn. Read the chance-of-fall column alongside the middle estimate.</p>
</section>

<section>
  <h2>Forecast by state</h2>
  <p class="small muted">Change in mean dwelling price from {meta['current_quarter']}. "Middle" is the median outcome; the range covers 8 in 10 outcomes the model expects. Chance of fall is the probability prices are lower at the end of the period than today.</p>
  {table}
  <div class="legend"><span><span class="pill up">under 30%</span> fall unlikely</span><span><span class="pill mixed">30–49%</span> coin-flip territory</span><span><span class="pill down">50%+</span> fall more likely than not</span></div>
</section>

<section>
  <h2>State by state</h2>
  <p class="small muted">Black line: ABS mean dwelling price over the last nine years. Green line and shading: the forecast path and its 80% range. Bars: how far each input pushes the 12-month forecast above or below the state's long-run trend, in percentage points.</p>
  <div class="cards">{''.join(cards)}</div>
</section>

<section>
  <h2>Conditions going in</h2>
  {snap}
</section>

<section>
  <h2>How much to trust it</h2>
  <p class="small muted">Back-test: at every quarter from {meta['backtest_start']} the model was re-built using only data available at the time, then scored against what happened. Each row pools all eight states.</p>
  {trust}
  <div class="plain small"><b>In plain English:</b> the model beats "prices won't move" at every horizon. It roughly matches "prices grow at their long-run average," with a small edge at 3 months and a small loss at 12–24 months. Its ranges are well calibrated (about 80% of outcomes landed inside the 80% range). Its middle estimate has almost never called a fall in advance. House prices are hard to forecast, and this model is a disciplined starting point, not a crystal ball.</div>
</section>

<section class="two">
  <div>
    <h2>How it works</h2>
    <ul class="small">
      <li><b>Prices.</b> ABS mean dwelling price by state, quarterly from Sep 2011. Before that, history is extended back to 2002 with the ABS capital-city price index.</li>
      <li><b>Inputs.</b> Recent price momentum, price versus its 5-year average, change in the variable mortgage rate (RBA), change in state unemployment (ABS), growth in new home lending by state (ABS), state population growth (ABS) and rent growth (ABS CPI).</li>
      <li><b>Model.</b> Each state's forecast is its own long-run trend growth plus a tilt for current conditions. The tilt comes from a shrunk (ridge) regression fitted across all eight states, one per horizon. Each input may only push prices in the direction economics expects, so rising rates or unemployment can never be read as good for prices.</li>
      <li><b>Ranges and probabilities</b> come from the model's own past forecast errors, scaled for how volatile each state is. Darwin and Perth get wider ranges than Melbourne.</li>
      <li><b>Refresh.</b> A scheduled job re-downloads every source on the 20th of each month, after the ABS Labour Force release, re-fits everything and rebuilds this page.</li>
    </ul>
  </div>
  <div>
    <h2>Known limits</h2>
    <ul class="small">
      <li>The ABS mean price covers all dwellings, including ones that didn't sell, and shifts with the mix of houses and units. It moves more smoothly than auction-led indexes such as Cotality's.</li>
      <li>Prices are quarterly and the latest reading is often preliminary, so the most recent quarter can be revised.</li>
      <li>Rents are national, not by state. Interest rates are national.</li>
      <li>No supply data yet (building approvals or completions), no investor tax settings, no credit policy shocks such as APRA serviceability changes.</li>
      <li>About 23 years of history includes one GFC, the 2017–19 slowdown, COVID and the 2022 rate rises. A shock unlike those will be missed.</li>
    </ul>
  </div>
</section>

<section>
  <h2>Sources</h2>
  <ul class="small">{src}</ul>
</section>

<p class="disc"><b>General information only.</b> This page is general information and does not consider anyone's objectives, financial situation or needs. It is not financial or property advice, and it is not a recommendation to buy, sell or hold any property or financial product. Forecasts are statistical estimates that can be wrong. Content must be reviewed by a licensed adviser before being used with clients or published.</p>
</main>'''


def main() -> None:
    r = json.loads((OUT / "forecast.json").read_text())
    (OUT / "dashboard.html").write_text(render(r), encoding="utf-8")
    print(f"  wrote {OUT / 'dashboard.html'}")


if __name__ == "__main__":
    main()
