"""Beginner stock plans for Recommendations. No broker credentials or order actions."""
from html import escape
from sqlite3 import Error as DatabaseError
import numpy as np
import streamlit as st

from desk import stock_plans as plans
from desk.recommendations import date_label
from desk.recommendation_view import CSS, rupees

FAILED = {
    'Market permits entries': 'Market risk is too high',
    'Above 200-day average': 'Below its long-term trend',
    '10-week above 30-week average': 'Weekly trend is weak',
    'Positive 63-session stock return': 'Stock has not gained over 63 sessions',
    'Positive 63-session sector return': 'Sector has not gained over 63 sessions',
    'Positive forecast vs basket': 'Model sees no advantage over the group',
    'Top eight by score': 'Outside the top eight',
    'Liquid with positive volume': 'Too little trading activity',
    'ATR between 0.4% and 5%': 'Daily price swings outside the allowed range',
    'Within two ATR of EMA 20': 'Too far from its recent average',
}


@st.cache_data(ttl=90, max_entries=8, show_spinner=False)
def load_scan(day, budget, revision, timestamps, _book):
    market, differences = plans.verified(day, _book)
    return dict(plans.screen(market, budget), differences=differences)


def current(budget):
    day = plans.feed.latest(plans.feed.ist_now())
    path = plans.archive_path(day)
    stamps = tuple(p.stat().st_mtime_ns for p in
                   (plans.source.DAILY, path, path.with_suffix('.sha256')))
    revision, book = plans.source.storage().read(plans.source.KEY)
    scan = load_scan(day, budget, revision, stamps, book)
    return plans.timed(scan, day, plans.feed.ist_now())


def reason(row):
    if row['plan']:
        return 'Passed trend, price, cost and risk checks'
    failed = [FAILED.get(name, name) for name, ok in row['checks'].items() if not ok]
    if failed:
        return ' · '.join(failed)
    if row['reason'].startswith('Estimated relative return'):
        return 'Forecast gain does not cover estimated costs'
    if row['reason'].startswith('Insufficient cash'):
        return 'No whole share fits the remaining cash and risk limits'
    return row['reason']


def headline(scan):
    entry = date_label(scan['entry'])
    if scan['expired']:
        title = 'Wait for the next scan'
        detail = f'The 9 AM IST planning deadline for {entry} has passed. Skip these entries, even if the price returns to the range.'
        next_step = 'Check again after 5 PM IST when closing prices are verified.'
    elif not scan['active']:
        title = 'No qualifying stocks'
        detail = ('The market risk filter has paused new entries.' if scan['regime']=='Risk off'
                  else 'No stock passed every test at this budget. Leave the practice cash unused.')
        next_step = 'Review the full scan below or check after the next close.'
    else:
        title = 'Review the next open'
        detail = f'Plan before 9 AM IST on {entry}. Count a paper buy only if the official opening price is inside the range.'
        next_step = 'Skip a missed opening, an unverified price or an opening outside the range. Never chase it later.'
    colour = '#64e1bf' if scan['active'] else '#ffd180'
    st.html(CSS+f"""<div class="rec-panel"><div>
    <div class="rec-kicker">Stock scan · Paper only · {len(scan['rows'])} NSE stocks</div>
    <div class="rec-head" style="color:{colour}">{title}</div>
    <div class="rec-copy">{detail}</div><div class="rec-next">{next_step}</div></div>
    <div class="rec-sum"><div class="rec-kicker">Potential buys</div>
    <div class="rec-head">{len(scan['active'])}</div>
    <div class="rec-hint">{rupees(scan['amount'] if scan['active'] else 0)} planned</div></div></div>""")


def card(row, expired):
    p = row['plan']
    symbol = escape(row['symbol'].removesuffix('.NS'))
    action = 'Expired example' if expired else 'Conditional paper buy'
    fields = [('Opening price range', f"{rupees(p['low'])} – {rupees(p['high'])}", '#eef4fc'),
              ('Stop-loss per share', rupees(p['stop']), '#ffaaa7'),
              ('Profit target per share', rupees(p['target']), '#75e7c5'),
              ('Estimated loss at stop', rupees(p['loss']), '#ffaaa7'),
              ('Estimated gain at target', rupees(p['profit']), '#75e7c5')]
    lines = ''.join(f'<div class="rec-top rec-hint"><span>{k}</span><strong style="color:{c}">{v}</strong></div>'
                    for k, v, c in fields)
    return f"""<div class="rec-fund">
    <div class="rec-top"><b>{symbol}</b><span class="rec-tag">{action}</span></div>
    <div class="rec-hint">NSE · {escape(row['sector'])} · Last close {rupees(row['price'])}</div>
    <div class="rec-row"><strong>{p['qty']} {'share' if p['qty']==1 else 'shares'}</strong>
    <strong>{rupees(p['basis'])}</strong></div>
    <div class="rec-hint">At the top of the range, including buying costs</div>
    {lines}
    <div class="rec-hint">If it sells 5% below the stop, the loss grows to {rupees(p['gap'])}.</div>
    <div class="rec-row rec-copy">Over 63 sessions, this stock gained {row['strength']:.1%} and its sector gained {row['sector_return']:.1%}. Both trend checks passed.</div>
    </div>"""


def show():
    top = st.container()
    from desk.stock_results_view import show as results
    st.caption('Paper research · The stock strategy reduced drawdowns but failed to beat buy and hold consistently.')
    from desk.v92_view import show as v92_research
    v92_research()
    from desk.v91_view import show as v91_research
    v91_research()
    from desk.v90_view import show as v90_research
    v90_research()
    results()
    from desk.index_view import show as core_test
    core_test()
    from desk.vol_view import show as vol_test
    vol_test()
    from desk.adaptive_view import show as adaptive_test
    adaptive_test()
    from desk.core_view import show as hybrid_test
    hybrid_test()
    left, right = st.columns([2, 3], vertical_alignment='bottom')
    budget = left.number_input('Stock practice budget (₹)', min_value=10000, max_value=10000000,
                               value=100000, step=5000, key='stock_budget')
    right.caption('Each practice scan starts with cash. This amount does not change the forward trial. No broker orders or stops are sent.')
    try:
        scan = current(budget)
    except (OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError,
            DatabaseError, np.linalg.LinAlgError):
        with top:
            st.warning('Wait · Stock plans are paused. The latest closing prices, paper review or risk checks are not confirmed. Check Portfolio desk after 5 PM IST.')
        return
    with top:
        headline(scan)
        st.caption(f"NSE prices checked · {date_label(scan['day'])} close · {scan['regime']} market · End-of-day data")
    picks = [r for r in scan['rows'] if r['plan']]
    if picks:
        st.markdown('**Expired examples · No new entries**' if scan['expired'] else '**Conditional entries · Next open only**')
        st.html('<div class="rec-grid">'+''.join(card(r, scan['expired']) for r in picks)+'</div>')
        st.caption(f"Combined example · {rupees(scan['amount'])} invested · {rupees(budget-scan['amount'])} unused · {rupees(scan['loss'])} estimated loss if all stops fill at their levels.")
        st.markdown('**When to exit a paper position**')
        st.write(f"Exit all shares at the first stop-loss or profit target. If neither is reached, exit at the close of session {plans.HORIZON}, counting the entry day ({date_label(scan['entry'])}) as day one. The projected exit is {date_label(scan['exit'])}.")
        st.caption('If a price jumps past a level overnight, use the opening price. If both levels are touched in one day and the order is unknown, count the stop first. Losses can exceed the estimate.')
    st.markdown(f"**Risk limit** · {scan['per_stock']:.2%} of the budget per stock at its stop ({rupees(budget*scan['per_stock'])}). "
                'A defensive market halves the normal 0.50% limit.' if scan['regime']!='Risk off' else '**Risk limit** · No new stock positions.')
    with st.expander(f"All {len(scan['rows'])} stocks and reasons"):
        result = 'Expired' if scan['expired'] else 'Conditional'
        st.dataframe([{'Rank':r['rank'], 'NSE symbol':r['symbol'].removesuffix('.NS'),
                       'Sector':r['sector'], 'Close':rupees(r['price']),
                       'Decision':result if r['plan'] else r['status'], 'Why':reason(r)}
                      for r in scan['rows']], hide_index=True, width='stretch', height=390)
    with st.expander('How the scanner chooses stocks and sizes each position'):
        st.write('The ETF trial tests Indian shares and gold. This independent stock exercise ranks a fixed group of 32 companies using price trends, downside risk and a model trained on earlier prices. It does not check company news or earnings.')
        st.write('Only the top eight can qualify. The stock and sector must be rising, with enough trading activity and a positive forecast relative to the group. The estimated gain must cover costs.')
        st.write('The opening range extends a quarter of the typical daily price move above and below the close. The stop is two such moves below the close. The target is 2.5 times the distance from the highest entry to the stop, added to that entry.')
        st.write('Whole shares only. Up to five stocks, one per sector, with at most 15% in each stock and 2% combined estimated loss at stops. Similar price movements can rule out a second stock. At least ₹1.80 of potential gain per ₹1 of loss is required after modeled costs.')
        st.write('Sizing uses the most expensive allowed entry. Estimates include delivery taxes and charges, 0.05% price impact per side, zero brokerage and ₹15.34 per sale for the depository. Actual costs can vary. Personal taxes are excluded.')
        st.caption(f"Latest open, high, low and close checked against NSE. Volume differs for {scan['differences']} stocks. The model keeps the paper feed’s volume. Both sources must show trading activity. Projected dates assume regular sessions.")
    st.caption('Paper research only. These plans have no proven profit record. Price levels are estimates. To follow a symbol in [Zerodha Kite](https://kite.zerodha.com/), search its exact name and select NSE.')
