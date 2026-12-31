"""Manual trade history and saved experiments. No orders leave the app."""
import json
import pandas as pd
import streamlit as st
from data.market import ist_now, historical_many, behind
from database.ledger import Ledger, summarize, charge_audit
from backtesting.rotation import Costs
from database.store import Journal
from dashboard.ui import money, stats, tone


def history():
    rows = Journal().recent()
    if not rows:
        st.info('Scans, research, saved plans, backtests and replay snapshots will appear here.')
        return
    table = pd.DataFrame(rows)
    table['created'] = pd.to_datetime(table.created, utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%d %b %Y %H:%M IST')
    selection = st.selectbox('Record', table.id, format_func=lambda i: ' · '.join(
        table.loc[table.id==i, ['created','symbol','kind']].iloc[0]))
    st.json(json.loads(table.loc[table.id==selection,'payload'].iloc[0]), expanded=2)
    st.download_button('Export recent records', json.dumps(rows,indent=2),'journal.json','application/json')


def book(symbol,cfg):
    ledger = Ledger()
    st.caption('Record completed long-only fills manually. This ledger is separate from paper portfolios and sends no orders.')
    manual, research = st.tabs(['My fills', 'Research history'])
    with research:
        history()
    with manual:
        records = ledger.rows()
        positions, realized, sales = summarize(records)
        total = sum(p['cost'] for p in positions.values())/100
        wins = sum(t['pnl']>0 for t in sales)
        stats([('Realized P&L',money(realized/100),'Net of entered charges',tone(realized)),
               ('Open cost',money(total),f'{len(positions)} holdings',''),
               ('Profitable sales',f'{wins} / {len(sales)}','Includes partial sales','')])
        if 'ledger_msg' in st.session_state:
            st.success(st.session_state.pop('ledger_msg'))
        with st.expander('Record a completed fill',expanded=not records):
            with st.form('record_fill', clear_on_submit=False):
                a,b,c = st.columns(3)
                day = a.date_input('Trade date',value=ist_now().date(),max_value=ist_now().date())
                raw = b.text_input('Ticker',symbol)
                side = c.selectbox('Side',['Buy','Sell'])
                qty = a.number_input('Filled shares',1,10_000_000,1)
                price = b.number_input('Actual price (₹)',.01,1_000_000_000.,value=None,step=.05)
                fees = c.number_input('Total charges (₹)',0.,1_000_000_000.,0.,step=1.)
                note = st.text_input('Notes',max_chars=500)
                st.caption('Enter same-day trades in execution order. Use actual prices and charges from your contract note.')
                if st.form_submit_button('Save fill locally', type='primary'):
                    try:
                        if price is None:
                            raise ValueError('Enter an actual fill price.')
                        ledger.record(day,raw,side,qty,price,fees,note)
                        st.session_state.ledger_msg = 'Fill recorded.'
                        st.session_state.pop('marks',None)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
        if positions:
            st.subheader('Open holdings')
            if st.button('Fetch Yahoo closes for holdings', icon=':material/refresh:'):
                try:
                    frames, errors = historical_many(positions,'1y')
                    st.session_state.marks = {s:(f.index[-1],float(f.Close.iloc[-1])) for s,f in frames.items()}
                    for text in errors.values():
                        st.warning(text)
                except Exception as exc:
                    st.session_state.pop('marks',None)
                    st.warning(f'Quotes unavailable. {exc}')
            holdings = []
            for sym,p in positions.items():
                qty, cost = p['qty'], p['cost']/100
                stamp, quote = st.session_state.get('marks',{}).get(sym,(None,None))
                if stamp is not None and (stamp.date().isoformat()<p['last'] or behind(stamp)):
                    quote = None
                holdings.append({'Ticker':sym,'Shares':qty,'Avg cost ₹':round(cost/qty,2),'Basis ₹':cost,
                                 'Quote date':str(stamp.date()) if stamp is not None else '—',
                                 'Close ₹':round(quote,2) if quote else None,
                                 'Open P&L ₹':round(quote*qty-cost,2) if quote else None})
            st.dataframe(pd.DataFrame(holdings), hide_index=True)
            st.caption('Quotes use adjusted Yahoo daily closes. Stale or pre-fill marks are omitted. Open P&L excludes exit costs. Verify splits, dividends and share quantities with your broker.')
        if records:
            with st.expander('Check actual charges against the portfolio model'):
                from risk.charges import Delivery
                delivery = Delivery(slippage=0)
                days = {}
                for record in records:
                    if record['symbol'].endswith('.NS'):
                        key = (record['day'],record['symbol'],record['side'])
                        gross, actual = days.get(key,(0,0))
                        days[key] = (gross + record['price']*record['qty']/100,actual+record['charges']/100)
                if days:
                    estimate = sum(delivery.cost(gross,side=='Sell') for (_,_,side),(gross,_) in days.items())
                    paid = sum(actual for _,actual in days.values())
                    st.write(f'**V4 NSE delivery** · Recorded {money(paid)} · Model {money(estimate)} · Difference {money(paid-estimate)}')
                    st.caption('Consolidated by NSE symbol, day and side with one DP debit per sale day. Assumes delivery, zero brokerage and no slippage in the fee comparison.')
                costs = Costs.for_settings(cfg)
                audit = charge_audit(records,costs)
                st.caption(f'Using {costs.fee*10000:g} bps on each side plus ₹{costs.sale:g} per sell row. '
                           'These are the legacy rotation assumptions. '
                           'A positive difference means the model underestimated entered charges.')
                st.dataframe(pd.DataFrame(audit).rename(columns={'side':'Side','rows':'Fills','turnover':'Value ₹',
                             'entered':'Entered ₹','modeled':'Model ₹','difference':'Difference ₹',
                             'bps':'Entered bps','zero_rows':'Zero charge rows'}),hide_index=True)
                if any(r['zero_rows'] for r in audit):
                    st.warning('Some charges are zero. Check the contract notes before comparing costs.')
                st.caption('Aggregates every active fill. Multiple fills per order can overstate fixed charges. '
                           'Slippage requires a separate reference quote and is excluded here. Settings stay unchanged.')
            pnl = {s['id']:s['pnl']/100 for s in sales}
            table = pd.DataFrame(records[::-1]).drop(columns='void')
            table['price'] = table.price / 100
            table['charges'] = table.charges / 100
            table['realized ₹'] = table.id.map(pnl)
            st.subheader('Fill history')
            st.dataframe(table,hide_index=True)
            st.caption('Moving-average cost, including entered charges. This is a tracking estimate, not a tax statement.')
            st.download_button('Export active fills',table.to_json(orient='records',indent=2,force_ascii=False),
                               'fills.json','application/json')
            with st.expander('Correct a fill'):
                labels = {r['id']:f"#{r['id']} · {r['day']} · {r['symbol']} · {r['side']} {r['qty']} @ {money(r['price']/100)}" for r in records}
                selection = st.selectbox('Fill to void',list(reversed(labels)),format_func=labels.get)
                confirm = st.checkbox('Remove this fill from active totals and keep its audit record.',key=f'void_{selection}')
                if st.button('Void fill',disabled=not confirm):
                    try:
                        ledger.void(selection)
                        st.session_state.pop('marks',None)
                        st.session_state.ledger_msg = 'Fill voided. You can enter its replacement.'
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
