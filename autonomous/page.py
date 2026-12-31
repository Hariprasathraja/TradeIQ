import json,re
import pandas as pd
import streamlit as st
from config import DEFAULT_MODEL,WATCHLIST,EXPANDED,ADDITIONAL
from autonomous.worker import Worker
from risk.manager import Settings
from strategies.rotation import ROTATIONS, SLOTS

@st.cache_resource
def get_worker(): return Worker()

def page(cfg,strategy):
    worker=get_worker(); running,active,status,activity=worker.info()
    st.subheader('Single-stock paper agent & V3 archive')
    st.caption('V4 portfolios run separately under Trading assistant → Forward paper. Existing V3 accounts keep their original rules.')
    st.caption('Uses Yahoo daily prices regardless of sidebar source. Weekday cutoff 17:00 IST. The agent runs while the server and laptop are awake. Stopping preserves pending entries and holdings. Resuming reconstructs them from later completed bars.')
    st.caption('A fresh portfolio does not backfill historical trades. New entries are eligible on the first available completed session strictly after the calendar day on which the signal was observed (IST). This intentionally delays execution. Stops and targets use daily OHLC approximations.')
    existing = worker.store.names()
    draft = st.session_state.pop('rotation_draft',None)
    if draft and not running:
        st.session_state.portfolio_name = 'Create new'
        st.session_state.paper_strategy, st.session_state.paper_group = draft
        st.session_state.new_book = draft[0].lower().replace(' ','-')+'-paper'
        st.info('Portfolio choices copied from Trading assistant. Review the settings before starting a forward paper test.')
    if running:
        name = active
        st.info(f'Paper agent running · {name}')
    else:
        last = st.session_state.pop('last_portfolio',None)
        if last in existing:
            st.session_state.portfolio_name = last
        name = st.selectbox('Paper portfolio',existing+['Create new'],key='portfolio_name') if existing else 'Create new'
    saved = name != 'Create new'
    if saved:
        _, portfolio = worker.store.read(name)
        frozen = portfolio['config']
        cfg = Settings(**frozen['risk'])
        symbols, strategy, slots = frozen['symbols'], frozen['strategy'], frozen['max_positions']
        st.caption(f'Saved settings · {strategy} · {len(symbols)} tickers · {slots} slots · ₹{cfg.capital:,.0f} starting cash. Sidebar changes do not affect this portfolio.')
    with st.expander('Agent settings',expanded=not running):
        if not saved:
            legacy = st.session_state.get('paper_strategy')
            strategy=st.selectbox('Paper strategy',[strategy]+([legacy] if legacy in ROTATIONS else []),key='paper_strategy')
            st.session_state.setdefault('new_book','daily-paper')
            name=st.text_input('Portfolio name',max_chars=48,key='new_book')
            universe=st.selectbox('Watchlist preset',['10-stock starter','15 additional stocks','25-stock example','My watchlist','Custom (up to 50)'],key='paper_group')
            default=','.join({'15 additional stocks':ADDITIONAL,'25-stock example':EXPANDED,
                              'My watchlist':st.session_state.get('watchlist',WATCHLIST)}.get(universe,WATCHLIST))
            raw=st.text_area('Tickers, comma separated',default,key='universe_'+universe)
            symbols=list(dict.fromkeys(v.strip().upper() for v in raw.split(',') if v.strip()))
            slots=SLOTS if strategy in ROTATIONS else st.slider('Maximum concurrent positions + pending entries',1,5,3)
        interval=st.selectbox('Scan interval (minutes)',[15,30,60,120,240],index=2,disabled=running)
        if strategy in ROTATIONS:
            ai,model,top = False,DEFAULT_MODEL,1
            st.info('Experimental forward test · Four slots, weekly ranking, trailing stops and no fixed target. Observe after 17:00 IST on the first trading day of each week. Missed entries are skipped. The worker collects paper results even when research checks fail.')
            st.caption('Deterministic ranking uses the Trading assistant rules. Fees start at 15 bps per side plus ₹15 per sale. Review the same universe and risk settings in Trading assistant.')
        else:
            ai=st.checkbox('Require a valid local AI review before queuing new entries',True,disabled=running)
            model=st.text_input('Ollama model',DEFAULT_MODEL,disabled=running or not ai)
            top=st.slider('Research top ranked stocks per new daily bar',1,3,2,disabled=running or not ai)
            st.caption('Ranking uses technical rule pass rates. If enabled, AI selects evidence references and unreviewed candidates are skipped. Existing holdings are managed regardless of AI availability.')
    a,b,c=st.columns(3)
    if a.button('Resume paper agent' if saved else 'Start paper agent',type='primary',disabled=running or (not saved and strategy in ROTATIONS)):
        try:
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,48}',name): raise ValueError('Use letters, digits, underscore or hyphen for portfolio name.')
            if not saved and name in existing: raise ValueError('This name is already in use. Select the saved portfolio to resume it.')
            if not 1<=len(symbols)<=50 or any(not re.fullmatch(r'[A-Z0-9][A-Z0-9&.\-]{0,23}\.(NS|BO)',s) for s in symbols):
                raise ValueError('Enter 1–50 valid tickers ending in .NS or .BO.')
            if ai and not model.strip(): raise ValueError('Specify installed Ollama model.')
            worker.start(name,cfg,symbols,strategy,slots,interval,model,ai,top)
            st.session_state.last_portfolio = name
            st.rerun()
        except Exception as e: st.error(str(e))
    if b.button('Stop agent',disabled=not running): worker.stop(); st.rerun()
    if c.button('Refresh status'): st.rerun()
    if saved:
        status_panel(worker,name)

@st.fragment(run_every=30)
def status_panel(worker,name):
    running,active,status,activity=worker.info()
    st.write('Worker status:',status)
    view=active if running else name
    st.caption(f'Portfolio: {view} · Start/stop controls affect the single worker in this server. Status panel refreshes every 30 seconds; use Refresh status to update controls.')
    _,s=worker.store.read(view)
    if s:
        a,b,c,d=st.columns(4)
        a.metric('Virtual equity',f'₹{s["equity"]:,.2f}')
        b.metric('Cash',f'₹{s["cash"]:,.2f}')
        c.metric('Closed trades',len(s['trades']))
        d.metric('Net return',f'{100*(s["equity"]/s["config"]["risk"]["capital"]-1):.2f}%')
        st.caption(f'Last processed bar · {s["last_date"] or "Awaiting first scan"} · {len(s["positions"])} holdings · {len(s["pending"])} pending')
        if s['halted']:
            st.warning('Drawdown limit reached. New paper entries are disabled for this portfolio.')
        if s['curve']:
            curve = pd.DataFrame(s['curve']).set_index('date')
            cols = ['equity','passive'] if 'passive' in curve else ['equity']
            st.line_chart(curve[cols])
            if 'passive' in curve:
                passive = 100*(curve.passive.iloc[-1]/s['config']['risk']['capital']-1)
                costs = sum(t['costs'] for t in s['trades'])
                wins = sum(t['pnl']>0 for t in s['trades'])
                st.caption(f'Equal-weight basket {passive:+.2f}% · {wins} of {len(s["trades"])} round trips profitable · ₹{costs:,.2f} modeled costs on closed trades. Passive starts at the first open after observation and includes exit costs. Portfolio equity marks open holdings before exit costs.')
        with st.expander('Frozen configuration'): st.json(s['config'])
        tabs=st.tabs(['Ranked scanner','Portfolio','AI research','Trades','Activity'])
        with tabs[0]:
            if s['scan']:
                metric = 'rank' if s['config']['strategy'] in ROTATIONS else 'rsi'
                st.dataframe(pd.DataFrame(s['scan'])[['symbol','as_of','close',metric,'score','signal','bear_case']],hide_index=True)
            else: st.info('No completed scan yet.')
        with tabs[1]:
            st.write('Open paper holdings')
            if s['positions']:
                marks = {row['symbol']:row['close'] for row in s['scan']}
                holdings = []
                for sym,p in s['positions'].items():
                    pnl = (marks[sym]-p['entry'])*p['qty']-p['entry_fee']
                    holdings.append({'Ticker':sym,'Shares':p['qty'],'Entry':p['entry'],'Close':marks[sym],
                                     'Open P&L':round(pnl,2),'Stop':p['stop'],'Target':p.get('target','Trailing'),
                                     'Exit next':p.get('exit_next','—')})
                st.dataframe(pd.DataFrame(holdings),hide_index=True)
            else: st.caption('No open holdings.')
            st.write('Pending simulated entries')
            if s['pending']:
                st.dataframe(pd.DataFrame.from_dict(s['pending'],orient='index'))
            else: st.caption('No queued entries.')
        with tabs[2]:
            if s['config']['strategy'] in ROTATIONS: st.info('Portfolio rotation uses price and risk rules without model overrides.')
            elif not s['reviews']: st.info('No reviews saved for the latest bar. Enable AI on a new portfolio/bar to generate them.')
            for sym,r in s['reviews'].items():
                with st.expander(sym):
                    if 'error' in r: st.error(r['error'])
                    else:
                        for k,v in r['review'].items(): st.markdown('**'+k.replace('_',' ').title()+'**'); st.text(v)
                        st.json(r['context'])
        with tabs[3]:
            if s['trades']:
                t=pd.DataFrame(s['trades']); st.dataframe(t,hide_index=True); st.download_button('Export trades CSV',t.to_csv(index=False),'forward-trades.csv','text/csv')
            else: st.info('No closed paper trades yet; valid outcome.')
            st.download_button('Export complete portfolio JSON',json.dumps(s,indent=2),'portfolio.json','application/json')
        with tabs[4]:
            st.write('Persistent portfolio events'); st.dataframe(pd.DataFrame(s['events'][::-1]),hide_index=True)
    st.write('Current worker activity (IST)')
    if activity:
        a=pd.DataFrame(activity[::-1]); a['time']=pd.to_datetime(a['time'],utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d %H:%M:%S IST'); st.dataframe(a,hide_index=True)
