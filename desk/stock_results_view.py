"""A short scorecard for the stock scanner. No promotion from research to trading."""
import json
import streamlit as st
from desk import stock_trial as trial, stock_protocol as spec
from desk.stock_study import metric


@st.cache_resource
def watch():
    monitor = trial.StockWatch()
    monitor.resume()
    from desk.relative_view import watch as comparison_watch
    comparison_watch()
    from desk.v90_view import watch as v90_watch
    v90_watch()
    from desk.v91_view import watch as v91_watch
    v91_watch()
    from desk.v92_view import watch as v92_watch
    v92_watch()
    return monitor


def format_row(label, result, costs):
    r = result[costs]
    return {'Period':label, 'Scanner':f"{r['strategy']['net']:+.2%}",
            'Hold stocks':f"{r['basket']['net']:+.2%}",
            'NIFTYBEES':f"{r['fund']['net']:+.2%}" if 'fund' in r else 'Unavailable',
            'Scanner fall':f"{r['strategy']['drawdown']:.2%}",
            'Basket fall':f"{r['basket']['drawdown']:.2%}", 'Trades':result['trades']}


def paper(records, monitor):
    active = monitor.active() and trial.v70_monitor.enabled()
    st.markdown('**Forward paper trial**')
    st.caption(('Running' if active else 'Paused')+' · '+monitor.message)
    if not records:
        st.write('Waiting for the first verified close. The trial starts with ₹1,00,000 and can enter only at a later open.')
        return
    latest = records[-1]
    state = latest['state']
    daily = [d for r in records for d in r['daily']]
    st.write(f"Through {latest['day']} · {len(daily)} sessions · {len(state['fills'])} completed trades · {len(state['holdings'])} open positions · {len(state['pending'])} pending")
    if daily:
        rows = []
        for name,key in [('Stock plans','strategy'),('Buy and hold','basket'),('NIFTYBEES','fund')]:
            values = [d['net'][key] for d in daily]
            r = metric(values,0)
            rows.append({'Paper account':name,'After sale costs':f"₹{values[-1]:,.2f}",
                         'Return':f"{r['net']:+.2%}",'Worst fall':f"{r['drawdown']:.2%}"})
        st.dataframe(rows,hide_index=True,width='stretch')
        if any(d['late'] for d in daily):
            st.caption('Includes delayed price reviews. No new signals were added for missed closes.')
    for h in state['holdings'].values():
        st.write(f"Held in simulation · {h['symbol'][:-3]} · {h['qty']:g} shares · Stop ₹{h['stop']:,.2f} · Target ₹{h['target']:,.2f}")
    for order in state['pending']:
        st.write(f"Planned at the {latest['day']} close · {order['symbol'][:-3]} · {order['qty']} shares · Next open only")
    if state['fills']:
        st.dataframe([{'Symbol':r['symbol'][:-3],'Entered':r['opened'],'Sold':r['sold'],
                       'Exit':r['reason'],'Net result':f"₹{r['pnl']:,.2f}"} for r in reversed(state['fills'])],
                     hide_index=True,width='stretch')


def show():
    with st.expander('Stock backtest and forward paper results'):
        try:
            records = trial.read()
            report = json.loads(spec.RESULT.read_bytes())
        except (ValueError,KeyError,OSError,TypeError):
            st.warning('Cannot verify the stock research record. Paper results are unavailable.')
            return
        paper(records,watch())
        st.caption('This trial waits until all positions are closed before taking a new group of stocks. It uses its own cash balance. The practice calculator is independent.')
        st.divider()
        st.markdown('**Historical test · Lower losses, lower returns**')
        st.caption('A fall measures the decline from a previous high. Returns cover the entire period after estimated trading costs. Each annual test starts over with ₹1,00,000.')
        panel = st.radio('Stock group',['Fresh histories · 2008–2012','Current watchlist · Previously used'],
                         key='stock_report_group', horizontal=True)
        fresh = panel.startswith('Fresh')
        mode = 'continuous' if st.checkbox('Allow additional positions while already invested',key='stock_cont') else 'flat'
        cost = 'stress' if st.checkbox('Double estimated trading costs',key='stock_stress') else 'base'
        windows = report['panels']['Fresh' if fresh else 'Reused'][mode]
        full = windows['Full']
        annual = [v[cost] for key,v in windows.items() if key.isdigit() and key!='2026']
        wins = sum(r['basket']['beat'] for r in annual)
        safer = sum(r['basket']['safer'] for r in annual)
        joint = sum(r['basket']['joint'] for r in annual)
        st.write(f"Of {len(annual)} complete years, the scanner beat holding the same stocks in {wins} and had a smaller worst fall in {safer}. It made a profit and achieved both goals in {joint}.")
        if fresh:
            st.caption('It beat the stock basket in 2008 and 2011 by losing less. It trailed the basket in every rising year.')
        st.dataframe([format_row('2009–11' if key=='ETF overlap' else key,x,cost)
                      for key,x in windows.items()],hide_index=True,width='stretch')
        st.caption(f"{full['start']} to {full['end']} · Average invested {full['exposure']:.1%} · {full['trades']} completed trades · Estimated costs ₹{full[cost]['strategy']['cost']:,.2f}.")
        st.caption('Fresh stock prices came from 32 other NSE companies selected for data coverage. Previously known companies and adjusted prices can bias results. 17 incomplete dates were omitted in the test period. NIFTYBEES lacks valid endpoints for 2008 and 2012. A second group had only 27 qualifying stocks.' if fresh else 'These 32 stocks have already been used for research. The last year stops on 29 December 2026.')
        st.caption('The baseline includes modeled delivery charges and 0.05% price impact per side. Historical quotes use adjusted share units. Taxes on personal gains, account overhead and cash interest are excluded. Daily data cannot verify actual execution.')
