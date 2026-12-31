"""V5.1 is a separate opt-in paper trial with its own checks and evidence."""
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.ui import stats, money, tone
from data.market import ist_now
from desk.engine import Limits, summary
from desk.view import plot
from desk.v51 import Signals, initial, reserve
from desk.v51_study import OUTPUT, protocol
from desk.v51_forward import KEY, TrendMonitor, version, record


@st.cache_resource
def trend_worker():
    return TrendMonitor()


def results():
    if not OUTPUT.exists():
        st.warning('V5.1 comparison archive unavailable.')
        return
    data=json.loads(OUTPUT.read_text(encoding='utf8'))
    if data['plan']['protocol']!=protocol():
        st.warning('Current code differs from this archived study. Results apply only to the recorded rules.')
    st.subheader('V5.1 vs V5 and buy and hold')
    st.caption('Archived experiment · ₹100,000 per portfolio · Cumulative returns after modeled costs · 1,260 sessions')
    rows=[]
    for label,group in data['groups'].items():
        a,b=group['variants']['V5'],group['variants']['V5.1']
        rows.append({'Basket':label,'V5 %':a['net'],'V5.1 %':b['net'],'Passive %':b['passive'],
                     'V5.1 DD %':b['drawdown'],'Passive DD %':b['passive_dd'],
                     'Blocks ahead':f"{group['wins']} / 5"})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    if data['passed']:
        st.info('Historical screen passed. Forward evidence is still required.')
    else:
        st.warning('Historical screen failed. V5.1 remains experimental and has no execution access.')
    labels=list(data['groups'])
    key=st.radio('Inspect basket',labels,index=2,horizontal=True,key='v51_basket')
    group=data['groups'][key]
    r=group['variants']['V5.1']
    base=group['variants']['V5']
    st.caption('Only the third stock list was new to this study. The dates overlap. These are selected surviving companies. No future performance has been verified.')
    stats([('Excess vs passive',f"{r['excess']:+.2f} pp",'After costs',tone(r['excess'])),
           ('Account invested',f"{r['exposure']:.2f}%",'Average at close',''),
           ('Turnover',f"{r['turnover']:.1f}×",f"V5 {base['turnover']:.1f}×",''),
           ('Net per exit',money(r['expectancy']) if r['closed'] else '—',f"{r['closed']} closed trades",tone(r['net']))])
    df=pd.DataFrame(group['detail']['curve'])
    capital=data['plan']['protocol']['capital_and_costs']['capital']
    fig=go.Figure()
    for k,label,color in [('passive','Buy and hold','#93acd2'),('equity','V5.1','#38dab0')]:
        fig.add_scatter(x=df.date,y=100*(df[k]/capital-1),mode='lines',
                        name=label,line=dict(color=color,width=2))
    plot(fig,260)
    st.caption(f"{df.date.iloc[0]} to {df.date.iloc[-1]} · Return % · Green V5.1 · Blue passive. Turnover counts purchases and sales divided by starting capital.")
    st.markdown('**Which changes helped?**')
    st.dataframe(pd.DataFrame([{'Rules':k,'Net %':m['net'],'Max DD %':m['drawdown'],
                   'Trades':m['closed'],'Costs ₹':m['costs'],'Turnover ×':m['turnover'],
                   'Avg invested %':m['exposure'],'Halted':m['halted']} for k,m in group['variants'].items()]).round(2),hide_index=True)
    st.caption('Each middle row changes one part of V5. V5.1 combines all three. Weekly entries alone cut turnover. The combined strategy traded more than V5 in all three baskets.')
    for label,periods in [('Base and double costs',group['windows']),('Five non-overlapping periods',group['blocks'])]:
        with st.expander(label):
            st.dataframe(pd.DataFrame([{'Start':x['start'],'End':x['end'],'Days':x['sessions'],
                'Costs':str(x['multiple'])+'×','V5 %':x['base']['net'],'V5.1 %':x['trial']['net'],
                'Passive %':x['trial']['passive'],'V5.1 DD %':x['trial']['drawdown'],
                'V5.1 exits':x['trial']['closed']} for x in periods]).round(2),hide_index=True)
    with st.expander('Simulated fills and skipped opens'):
        st.dataframe(pd.DataFrame(group['detail']['fills']).round(3),hide_index=True)
        st.dataframe(pd.DataFrame(group['detail']['events']),hide_index=True)
    with st.expander('Locked study and stock list'):
        st.json(data['plan'])
    st.download_button('Export complete V5.1 study',OUTPUT.read_bytes(),'v51-study.json')


def watch(model,state,rows,fresh):
    p=model.p
    held=state['holdings']
    approved=[r for r in rows if r['plan']]
    entry=bool(model.entry_day[-1])
    label=('Review paused' if not fresh else 'Drawdown halt' if state['halted'] else
           'Market risk off' if p.regime(-1)=='Risk off' else 'Between weekly reviews' if not entry else
           f'{len(approved)} qualifying setups' if approved else 'No qualifying entries')
    text='Weekly entry review. Only the next opening price inside the band qualifies.' if entry else 'New entries are reviewed after the first trading session of each week. Exits are checked daily.'
    st.html(f'<div class="v4banner"><div><strong>{label}</strong><div>{text}</div></div><span class="badge caution">{p.regime(-1)}</span></div>')
    ready=sum(all(v for k,v in r['checks'].items() if k!='First close of the week') for r in rows)
    stats([('Signal checks',f'{ready} / 32','Before timing and cost checks',''),
           ('Qualifying',str(len(approved)) if fresh else 'Paused','Paper only',''),
           ('Positions',str(len(held)),'Up to five',''),
           ('Breadth',f'{p.breadth[-1]:.1%}','Above 200-day average','')])
    st.subheader('Weekly watchlist')
    st.caption('A rank is a research score. The forecast estimates a 42-session return before costs. Actual holding times vary.')
    show=st.toggle('Show all 32 stocks',key='v51_all')
    table=[{'Rank':r['rank'],'Stock':r['symbol'],'Status':r['status'] if fresh else 'Paused',
            'Forecast %':100*r['forecast'],'Relative pp':100*r['relative'],'63d %':100*r['strength'],
            'Sector':r['sector'],'Sector %':100*r['sector_return']} for r in rows]
    st.dataframe(pd.DataFrame(table if show else table[:8]).round(2),hide_index=True)
    chosen=st.selectbox('Inspect a V5.1 stock',[r['symbol'] for r in rows],key='v51_pick')
    r=next(x for x in rows if x['symbol']==chosen)
    j=p.names.index(chosen)
    st.write(f"**{chosen}** · {r['sector']} · {money(r['price'])} · ATR {money(r['atr'])}")
    h=held.get(chosen)
    if h:
        st.write(f"Held for {h['age']} sessions · {h['qty']:g} shares · Entry {money(h['entry'])} · Stop {money(h['stop'])}")
        if h['exit_next'] or state['exit_all']:
            st.warning('Scheduled paper exit at the next observed open.')
    elif fresh:
        st.write(r['reason'])
    else:
        st.warning('Historical review only. New entry signals are withheld.')
    q=r['plan'] if fresh else None
    if q:
        st.write(f"**Paper proposal** · {q['qty']} shares · Opening band {money(q['low'])} to {money(q['high'])} · Initial stop {money(q['stop'])}")
        st.caption(f"Modeled risk {money(q['loss'])} · Round trip {q['friction']:.2%} · A gap can exceed this estimate.")
        st.caption('Recorded in the V5.1 forward book.' if any(x['symbol']==chosen for x in state['pending']) else 'Preview only. Recording this close reserves qualifying setups in the V5.1 book.')
    fig=go.Figure()
    for name,a,color in [('Close',p.c,'#38dab0'),('50-day average',model.ma50,'#f4bb6b'),('200-day average',p.ma,'#8faedc')]:
        fig.add_scatter(x=p.dates[-126:],y=a[-126:,j],name=name,line=dict(color=color,width=1.8))
    if h or q:
        fig.add_hline(y=(h or q)['stop'],line_color='#fa8091',line_dash='dot')
    plot(fig,245)
    st.caption('Green close · Gold 50-day average · Blue 200-day average · Any dotted line shows the latest stop only.')
    with st.expander('Model and entry checks'):
        st.caption(f"The robust ridge model used {r['periods']} non-overlapping 42-session training periods ending {r['through']}.")
        for k,v in r['checks'].items():
            st.text(('✓  ' if v else '×  ')+k)
        st.write('Rank combines stock and sector momentum, forecast relative to the group, and downside resilience. Weekly trends use completed weeks only. Rupee turnover, current volume and price volatility limit eligibility.')
    with st.expander('Sector strength'):
        sectors=pd.DataFrame(table).groupby('Sector',as_index=False)['Sector %'].first()
        st.dataframe(sectors.sort_values('Sector %',ascending=False).round(2),hide_index=True)
        st.caption('Equal-weight trailing 63-session returns within this basket.')
    with st.expander('Earnings and issuer notices'):
        st.caption('Manual context only. Modern statements cannot establish what was available on historical signal dates.')
        if st.button('Check filings and earnings',key='v51_issuer'):
            from data.filings import exchange,income
            from dashboard.monitor import show_exchange
            show_exchange(exchange(chosen))
            try:
                date,prior,details=income(chosen)
                st.caption(f'Yahoo statement through {date:%d %b %Y}. Confirm with issuer disclosures.')
                st.dataframe(pd.DataFrame(details).round(2),hide_index=True)
            except Exception:
                st.info('No usable quarterly statement returned.')
    st.download_button('Download watchlist',pd.DataFrame(table).to_csv(index=False),'v51-watchlist.csv')


def account(p,s,cfg,exists,db,ready):
    w=trend_worker()
    running=w.active()
    st.subheader('V5.1 forward paper account')
    st.caption('A separate simulation. No historical entries are imported. Starting the account freezes the displayed limits. Auto review checks every 15 minutes after 17:00 IST on weekdays while the server runs.')
    st.write(f"Starting cash **{money(cfg.capital)}** · Entry risk {cfg.risk:.1%} · Position cap {cfg.weight:.0%} · Halt {cfg.halt:.0%}")
    st.caption(f"One-way slippage {cfg.impact:g} bps · Brokerage {cfg.brokerage:g} bps · DP {money(cfg.dp)} on sale. Uses the desk limits at the first review.")
    a,b,c=st.columns(3)
    today=ist_now()
    due=ready and str(today.date())==str(p.dates[-1].date()) and s['last']!=str(today.date())
    if a.button('Record V5.1 close' if exists else 'Start V5.1 book',disabled=running or not due,type='primary'):
        try:
            record(p,cfg,db)
            st.rerun()
        except Exception as exc:
            st.warning(str(exc))
    if b.button('Start V5.1 auto review',disabled=running or (exists and s['rules_id']!=version(p))):
        try:
            w.start(cfg)
            st.rerun()
        except ValueError as exc:
            st.warning(str(exc))
    if c.button('Stop V5.1 auto review',disabled=not running):
        w.stop()
        st.rerun()
    st.caption(('Active · ' if running else '')+w.message)
    if st.button('Reload V5.1 account'):
        st.rerun()
    if not exists:
        st.info('No reviews recorded yet. Start with a fresh same-day close after 17:00 IST or enable auto review.')
        return
    m=summary(s)
    stats([('Cash',money(s['cash']),f"{len(s['pending'])} pending",''),
           ('Marked return',f"{m['net']:+.2f}%",f"{m['closed']} exits",tone(m['net'])),
           ('Max drawdown',f"{m['drawdown']:.2f}%",'Since first observation',''),
           ('Costs',money(m['costs']),f"{len(s['curve'])} sessions",'')])
    st.caption(f"Opened {s['opened'][:19]} IST · Last close {s['last']} · Rules {s['rules_id'][:12]}")
    if s['halted']:
        st.warning('Drawdown halt. No new reservations. Existing holdings exit at the next observed open.')
    if s['curve']:
        last=s['curve'][-1]
        diff=100*(last['equity_net']-last['passive_net'])/cfg.capital
        st.write(f"Estimated after sale costs · V5.1 **{money(last['equity_net'])}** vs passive **{money(last['passive_net'])}** ({diff:+.2f} pp).")
        st.line_chart(pd.DataFrame(s['curve']).set_index('date')[['equity','passive']])
        if len(s['curve'])!=len(s['reviews'])-1:
            st.warning('Missed closes. The simulator only processed existing orders and exits on those days.')
    for title,rows in [('Holdings',list(s['holdings'].values())),('Next-open reservations',s['pending']),
                       ('Transactions',s['fills'][::-1]),('Skipped orders and gaps',s['events'][::-1])]:
        with st.expander(f'{title} · {len(rows)}',expanded=bool(rows) and len(rows)<6):
            if rows:
                st.dataframe(pd.DataFrame(rows).round(3),hide_index=True)
            else:
                st.caption('No records yet.')
    st.download_button('Download V5.1 journal',json.dumps(s,indent=2),'v51-paper.json')


def workspace(p,db,default_cfg,fresh,pulse):
    _,book=db.read(KEY)
    cfg=Limits(**book['limits']) if book else default_cfg
    s=book or initial(cfg)
    st.caption(f'V5.1 · Experimental paper strategy · {money(cfg.capital)} initial · Historical checks failed · No live execution')
    view=st.segmented_control('V5.1 workflow',['Watchlist','Results','Forward book','Quotes'],
                              default='Watchlist',required=True,key='v51_view',label_visibility='collapsed')
    if view=='Results':
        results()
        return
    day=str(p.dates[-1].date())
    incompatible=bool(book and (book['rules_id']!=version(p) or
                      (book['last']==day and book['reviews'][-1]['data_id']!=p.data_id)))
    if incompatible:
        st.warning('Saved rules or data differ. Existing decisions are frozen.')
    if view=='Forward book':
        account(p,s,cfg,bool(book),db,fresh and not incompatible)
        return
    ready=fresh and not incompatible and (not book or book['last']==day)
    if not ready:
        st.warning('Review only. Refresh daily data and reconcile the V5.1 forward book before using new signals.')
    model=Signals(p)
    rows=reserve(model,len(p.dates)-1,s,cfg.costs(),commit=False)
    if view=='Quotes':
        pulse(s,rows,ready,p)
        return
    watch(model,s,rows,ready)
    with st.expander('Exit and risk rules'):
        st.write('Start two ATR below the signal close. After each close, the stop can only rise, to the highest close since entry less three current ATR. A new level takes effect next session. A gap through the stop uses the opening price.')
        st.write('Exit on the next open after a close below the 50-day average from day ten, a crossed new trail, risk-off signal or portfolio halt. Otherwise close by day 63. No fixed profit target. A hypothetical 2.5R reference is retained only for the V5 cost and reward screen.')
        st.write('Wait ten sessions after a sale before reviewing that stock again. Risk is halved in defensive markets. V5 position, sector, correlation, aggregate risk and cash limits also apply.')
