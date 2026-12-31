"""Read-only V9.1 report and paired month-end paper results."""
from io import BytesIO
from hashlib import sha256
import pandas as pd
import streamlit as st

from desk import v91_forward as fw

study, sig, book = fw.study, fw.sig, fw.study.book
DISPLAY = (sig.COMBINED, sig.BASE, book.PASSIVE, book.FLAT, book.MIX)
NAMES = {book.FLAT: 'Monthly ETF mix', book.MIX: 'Buy and hold ETF mix',
         book.PASSIVE: 'Hold NIFTYBEES'}
PERIODS = ['Full', '2024', '2025', '2026 YTD', '2025 onward']


@st.cache_resource
def watch():
    worker = fw.Watch()
    worker.resume()
    return worker


@st.cache_data(max_entries=4, show_spinner=False)
def _parse(body):
    return pd.read_csv(BytesIO(body))


def table(result, key):
    body = study.path(key).read_bytes()
    if sha256(body).hexdigest() != result[key]:
        raise ValueError('V9.1 history changed.')
    return _parse(body)


def portfolio(books, methods):
    st.dataframe([{'Portfolio': NAMES.get(n, n), 'Net return': f"{books[n]['net']:+.2%}",
        'Worst fall': f"{books[n]['dd']:.2%}", 'Stock buys': books[n]['entries'],
        'Orders': books[n]['trades'], 'Trading costs': f"₹{books[n]['fees']:,.0f}"}
        for n in methods], hide_index=True, width='stretch')


def comparison(result, label):
    left, right = st.columns([2, 1], vertical_alignment='bottom')
    window = left.selectbox('Test period', PERIODS, key='v91_window')
    scenario = 2 if right.checkbox('Double costs', key='v91_cost') else 1
    w = result['cases'][label]['windows'][window]
    test = w['costs'][str(scenario)]
    books = test['books']
    new, old = books[sig.COMBINED], books[sig.BASE]
    change = (new['net'] - old['net']) * book.CAPITAL
    st.caption(f"{w['first']} to {w['last']} · ₹1 lakh starting cash · After estimated trading costs")
    st.write(f"V9.1 ended at ₹{book.CAPITAL*(1+new['net']):,.0f}, "
             f"₹{abs(change):,.0f} {'ahead of' if change >= 0 else 'behind'} V9.0. "
             f"Individual stocks averaged {new['stocks']:.1%} of the portfolio.")
    portfolio(books, DISPLAY)
    st.caption('Worst fall is the biggest drop from a previous high. Both ETF mixes start with 85% NIFTYBEES, '
               '10% GOLDBEES and 5% cash. One reviews those weights monthly. The other holds after purchase.')
    if window == 'Full':
        daily = table(result, 'daily')
        mask = (daily['case'] == label) & (daily.scenario == scenario) & daily.method.isin(DISPLAY[:4])
        chart = daily[mask].pivot(index='day', columns='method', values='value')[list(DISPLAY[:4])]
        chart.index = pd.to_datetime(chart.index)
        chart = chart.rename(columns=NAMES).rename_axis(index='Date', columns=None)
        st.line_chart(chart, y_label='Portfolio value (₹)', x_label='Date', height=265)
    if st.checkbox('Show each change separately', key='v91_parts'):
        portfolio(books, [sig.SCALE, sig.STABLE])
        st.caption('Calibration reduces overconfident forecasts. Confirmation requires a prior top-ten rank before buying. '
                   'V9.1 uses both rules. These individual tests help explain the result.')
    st.caption('Previously studied dates and 32 stocks. The stricter test excludes 238 older filings '
               'without exact security IDs. Personal taxes, account fees and cash interest are excluded.')


def reliability(result):
    st.markdown('**Did it keep winning over a year?**')
    rows = table(result, 'rolling')
    net = rows.pivot(index='first', columns='method', values='net')
    dd = rows.pivot(index='first', columns='method', values='dd')
    a, b = net[sig.COMBINED], dd[sig.COMBINED]
    st.write(f"V9.1 made money in {int((a>0).sum())} of {len(a)} one-year periods. "
             f"Over the worst period it lost {abs(a.min()):.2%}.")
    counts = []
    for name in DISPLAY[1:]:
        ahead, smaller = a > net[name], b < dd[name]
        counts.append({'Compared with': NAMES.get(name, name), 'Higher return': int(ahead.sum()),
                       'Tied return': int((a == net[name]).sum()), 'Smaller fall': int(smaller.sum()),
                       'Both improvements': int((ahead & smaller).sum())})
    st.dataframe(counts, width='stretch', hide_index=True)
    st.caption('Standard filings and normal costs. Each period starts with fresh cash. Consecutive periods '
               'share 11 months, so they provide limited independent evidence. The November 2024 start was '
               'excluded for all portfolios because a price session was missing.')
    st.markdown('**How accurate were the forecasts?**')
    c = result['cases']['Standard']['errors']
    st.write(f"Across {c['observations']} stock predictions over {c['months']} comparable months, "
             'the simplest forecast had the smallest average error.')
    st.dataframe([{'Forecast': name, 'Average error in percentage points': f"{c[k]*100:.2f}"}
                  for name, k in [('V9.0', 'raw_mae'), ('V9.1 after calibration', 'calibrated_mae'),
                                  ('Stock matches the ETF', 'zero_mae')]], width='stretch', hide_index=True)
    st.caption('The forecast measures next-month stock performance relative to NIFTYBEES. '
               'We compare absolute errors on identical stocks and weight months equally. '
               'Calibration uses up to 12 earlier months, with a minimum of four. Confirmation affects buying only through the portfolio score.')


def forward():
    worker = watch()
    rows = fw.read()
    completed = [r for r in rows if r['outcomes']]
    running = worker.active() and fw.trial.v70_monitor.enabled()
    st.markdown(f"**{len(completed)} of 6 monthly comparisons complete**")
    st.write(('Running' if running else 'Paused') + ' · ' + worker.message)
    st.caption('Keep the dashboard running after 5 PM IST. V9.1 uses the same verified close as V9.0. '
               'Each period starts with a separate ₹1 lakh and includes sale costs. A missed forecast skips that period.')
    st.caption('Scheduled closes · ' + ' · '.join(fw.dates))
    if rows:
        cost = '2' if st.checkbox('Double trading costs', key='v91_forward_stress') else '1'
        summary = []
        for r in rows:
            results = r['outcomes'].get(cost, {})
            summary.append({'Close': r['day'], 'Forecast saved': 'Yes' if r['state'] else 'Final review',
                **{NAMES.get(k, k): f"{results[k]['net']:+.2%}" if results else 'No comparison'
                   for k in (sig.COMBINED, sig.BASE, book.PASSIVE, book.MIX)}})
        st.dataframe(summary, hide_index=True, width='stretch')
    else:
        st.write('First forecast scheduled for 31 December 2026. First comparison due 29 January 2027.')


def show():
    with st.expander('V9.1 · Fewer trades and forecast accuracy'):
        try:
            results = fw.load()
            st.markdown('**Paper test only · V9.1 did not qualify to replace V9.0**')
            st.caption('At normal costs, V9.1 spent 65% less on trading but earned less than V9.0 '
                       'and the monthly ETF mix over the full standard test. The practice plans below are unchanged.')
            page = st.radio('View V9.1', ['Results', 'Consistency', 'Forward check'],
                            horizontal=True, key='v91_page')
            if page == 'Results':
                exact = st.checkbox('Require exact security IDs', key='v91_ids')
                comparison(results, 'Exact only' if exact else 'Standard')
            elif page == 'Consistency':
                reliability(results)
            else:
                forward()
        except (KeyError, ValueError, TypeError, OSError):
            st.warning('V9.1 records could not be verified. Results are unavailable.')
