"""Forward decision log, broker cross-checks and current exchange evidence."""
import json

import numpy as np
import pandas as pd
import streamlit as st

from autonomous.store import Conflict
from dashboard.ui import money, stats
from data.broker import configured, market_check
from data.filings import exchange, income
from data.market import historical, ist_now, ticker
from data.v4 import SECTORS
from paper_trading.forward import KEY, performance, store, update
from strategies.v4 import PASSIVE, RULES


def paper():
    st.subheader('Forward paper comparison')
    st.caption('The same 12 stocks, three research rules and a passive account. The first recorded close sets the selections. Fills can only appear from the following session. All four books use ₹100,000 each.')
    auto = st.toggle('Check for a completed session every 15 minutes while this view is open',False)
    @st.fragment(run_every='15m' if auto else None)
    def monitor():
        db = store()
        _, saved = db.read(KEY)
        now = ist_now()
        due = now.weekday()<5 and now.hour>=17 and (not saved or saved['last']<str(now.date()))
        if st.button('Record latest close' if saved else 'Start paper comparison',type='primary') or (auto and due):
            try:
                with st.spinner('Checking all 12 closing prices…'):
                    saved = update(db)
            except (ValueError,Conflict) as exc:
                st.warning(str(exc))
            except Exception:
                st.warning('Unable to refresh the portfolio. Check the price feed and local database.')
        if not saved:
            st.info('Use fresh Yahoo closes after 17:00 IST on a trading day to record the first decision.')
            return
        sessions = len(saved['history'])
        stats([('First observation',saved['opened'][:10],'After the close',''),
               ('Latest mark',saved['last'],'Completed daily data',''),
               ('Forward sessions',str(sessions),'Since first decision',''),
               ('Delayed reviews',str(saved['delayed']),'Across all rules','down' if saved['delayed'] else '')])
        st.dataframe(performance(saved).round(2),hide_index=True)
        if sessions:
            frame = pd.DataFrame(saved['history']).set_index('date')
            st.line_chart(100*(frame/saved['capital']-1),y_label='Net return (%)')
            lagging = [s for s in RULES if frame[s].iloc[-1] < frame[PASSIVE].iloc[-1]]
            if lagging:
                st.warning('Trailing buy and hold so far · '+', '.join(lagging))
        else:
            st.info('Awaiting the first subsequent open. Forward performance is still unknown.')
        st.subheader('Recorded decisions')
        rule = st.selectbox('Paper book',[*RULES,PASSIVE],key='v4_book')
        account = saved['books'][rule]
        names = saved['names']
        review = next(r for r in reversed(saved['reviews']) if r['rule']==rule)
        st.caption('Last review '+review['observed'][:16].replace('T',' ')+' IST · Cash '+money(account['cash'])+' · Experimental selections only')
        rows = []
        for i,name in enumerate(names):
            units = account['shares'][i]
            selected = name in review['selected']
            rows.append({'Symbol':name,'Sector':SECTORS[name], 'Last selection':'Included' if selected else '—',
                         'Adjusted units':units, 'Marked value ₹':units*saved['mark'][i]})
        st.dataframe(pd.DataFrame(rows).sort_values('Last selection',kind='stable').round(2),hide_index=True)
        if account['fills']:
            with st.expander('Paper fills'):
                st.dataframe(pd.DataFrame(account['fills']).round(4),hide_index=True)
        st.download_button('Download paper audit trail',json.dumps(saved,indent=2),'v4-forward.json')
        st.caption('Open values include paid costs and exclude future sale fees. Refresh after 17:00 IST on trading days. Previously saved orders can fill on catch-up. Missed decisions wait for a fresh close and are logged as delayed. Adjusted units track provider split and dividend revisions.')
    monitor()


def show_exchange(feed):
    filings, meetings = feed['Filings'],feed['Meetings']
    now = feed['checked']
    st.caption(f"Exchange check · {now:%d %b %Y %H:%M} IST · Announcements are issuer statements. Only NSE-hosted attachments are linked. Coverage can be incomplete.")
    if meetings:
        event = meetings[0]
        days = (event['Date IST']-now.normalize()).days
        if days <= 7:
            st.warning(f'Event risk within seven days · {event["Type"]} · Check the notice before acting.')
        st.dataframe(pd.DataFrame(meetings[:10]).drop(columns='NSE file'),hide_index=True)
    else:
        st.caption('Meeting calendar unavailable.' if meetings is None else 'No upcoming meetings returned. Other events may exist.')
    if not filings:
        st.warning('No issuer filings returned. Check the exchange directly.')
        return
    age = (now-filings[0]['Date IST']).days
    if age>30:
        st.warning(f'The latest returned filing is {age} days old. Coverage may be stale.')
    highlights = [f for f in filings if (now-f['Date IST']).days<=30 and f['Type']!='Other']
    earnings = next((f for f in filings if 'Earnings' in f['Type']),None)
    summary = [f"{tag} · {sum(tag in f['Type'] for f in highlights)}"
               for tag in ['Earnings','Capital action','Governance','Business update']]
    st.write('**Tagged filings over 30 days**')
    st.caption('  /  '.join(summary))
    if earnings:
        st.text(f"Latest results-related disclosure · {earnings['Date IST']:%d %b %Y}\n{earnings['Disclosure']}")
    st.caption('Topics use keyword matches. Read the underlying announcement to confirm context.')
    only = st.checkbox('Show only earnings and material event tags')
    visible = [x for x in filings if not only or x['Type']!='Other']
    if visible:
        st.dataframe(pd.DataFrame(visible[:50]),hide_index=True,
                     column_config={'NSE file':st.column_config.LinkColumn('Filing',display_text='Open PDF'),
                                    'Disclosure':st.column_config.TextColumn(width='large')},row_height=52)


def research(symbol):
    st.subheader('Market checks')
    names = list(dict.fromkeys([symbol,*SECTORS,*st.session_state.watchlist]))
    raw = st.selectbox('NSE issuer',names,accept_new_options=True,key='v4_issuer')
    try:
        name = ticker(raw or '')
        if not name.endswith('.NS'):
            raise ValueError('Select an NSE symbol.')
    except ValueError as exc:
        st.info(str(exc))
        return
    st.caption('Current information for manual review. Headlines and filings never change the historical tests or paper decisions.')
    with st.container(horizontal=True):
        if st.button('Check NSE filings',type='primary'):
            with st.spinner('Reading issuer disclosures and the meeting calendar…'):
                st.session_state.exchange_check = name,exchange(name)
        if st.button('Compare earnings'):
            st.session_state.pop('income_check',None)
            try:
                st.session_state.income_check = name,income(name)
            except Exception:
                st.warning('Quarterly statements unavailable. Check the issuer’s filed results.')
    saved, data = st.session_state.get('exchange_check',(None,None))
    if saved==name:
        show_exchange(data)
    saved, data = st.session_state.get('income_check',(None,None))
    if saved==name:
        latest,year,rows = data
        label = f'{year:%d %b %Y}' if year is not None else 'unavailable'
        st.write(f'**Quarter ended {latest:%d %b %Y}** · Prior period {label}')
        st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
        st.caption('Yahoo quarterly figures in reported units. Check currency, consolidation and revisions against the signed filing. Growth is omitted for missing or nonpositive prior-year values.')
        if (ist_now().tz_localize(None)-latest).days>160:
            st.warning('The results period is over 160 days old.')
    st.markdown('[NSE announcements](https://www.nseindia.com/companies-listing/corporate-filings-announcements) · [Meeting calendar](https://www.nseindia.com/companies-listing/corporate-filings-event-calendar)')
    st.divider()
    st.subheader('Kite Connect · Read only')
    if not configured():
        st.info('No Kite session detected. Set KITE_API_KEY and KITE_ACCESS_TOKEN in the server environment and restart TradeIQ. Keep credentials out of uploads and chat.')
    st.caption('Fetch the timestamped quote, top-of-book spread and completed daily candles. Broker data is kept separate from adjusted research prices.')
    if st.button('Check broker quote',disabled=not configured()):
        try:
            q = market_check(name)
            history = q['history']
            spread = q['spread_bps']
            stats([('Last trade',money(q['price']),q['time'],''),
                   ('Spread','Unavailable' if spread is None else f'{spread:.2f} bps','Best bid to offer',''),
                   ('Daily close',money(history.Close.iloc[-1]),str(history.index[-1].date()),'')])
            if q['age_min'] > 5:
                st.warning('The broker timestamp is over five minutes old.')
            try:
                daily = historical(name,'1y')
                delta = 100*(daily.Close.iloc[-1]/history.Close.iloc[-1]-1)
                if history.index[-1]!=daily.index[-1] or not np.isfinite(delta) or abs(delta)>.5:
                    st.warning('Provider dates or prices disagree. Check adjustments and corporate events.')
                else:
                    st.caption(f'Yahoo adjusted close difference on the same session · {delta:+.3f}%')
            except Exception:
                st.caption('No Yahoo cross-check available.')
            st.dataframe(history.tail(8),hide_index=False)
            st.download_button('Export broker candles',history.to_csv(index_label='Date'),f'{name}-kite.csv')
        except ValueError as exc:
            st.warning(str(exc))
