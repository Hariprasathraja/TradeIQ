"""V5 local daily trading desk."""
from dataclasses import asdict
import json
import pandas as pd
import streamlit as st

from dashboard.ui import stats,money,tone
from data.market import ist_now
from data.broker import configured
from data.hybrid_quotes import KITE,YAHOO
from desk.engine import Limits,new,decide,summary
from desk.service import KEY,CACHE,path,storage,current,refresh,load,Monitor,commit
from desk.feed import snapshot,signals
from desk.evaluation import RESULT,study
from desk.holdout import REPORT as HOLDOUT
from desk.review import OUTPUT as REVIEW
from desk.model import rules_id
from desk.view import overview,evaluation


@st.cache_resource
def worker():
    return Monitor()


@st.cache_data(max_entries=3,show_spinner=False)
def panel(filename,modified,rule_version):
    # Invalidate cached panels after code changes even when the CSV did not change.
    return load(filename)


def settings(cfg,frozen):
    st.subheader('Portfolio limits')
    st.caption('V5 uses a separate paper account. Recording the first observation freezes these assumptions. The sidebar settings apply to older single-stock tools.')
    with st.form('limits_v5'):
        a,b = st.columns(2)
        cash = a.number_input('Starting capital ₹',10000.,100000000.,float(cfg.capital),10000.,disabled=frozen)
        risk = b.slider('Risk per position %',.1,1.,round(cfg.risk*100,2),.1,disabled=frozen)
        weight = a.slider('Position cap %',5,20,round(cfg.weight*100),disabled=frozen)
        halt = b.slider('Drawdown halt %',2,30,round(cfg.halt*100),disabled=frozen)
        slip = a.number_input('One-way slippage (bps)',0.,100.,float(cfg.impact),1.,disabled=frozen)
        broker = b.number_input('Brokerage (bps)',0.,100.,float(cfg.brokerage),1.,disabled=frozen)
        dp = a.number_input('DP per sale ₹',0.,100.,float(cfg.dp),disabled=frozen)
        if st.form_submit_button('Apply to this session',disabled=frozen):
            st.session_state.desk_cfg = Limits(cash,risk/100,weight/100,halt/100,slip,broker,dp)
            st.rerun()
    st.write('**What the controls enforce**')
    st.markdown('''- Up to five holdings and one per sector. Combined modeled stop risk at entry is capped at 2% of marked equity.
- The next opening reference must fall inside the range. Stop distance is two ATR from the signal close. The target uses 2.5 times the distance between the highest allowed entry and the stop.
- Opposing touches on the same day count as a stop first. Time exits occur at the tenth close. The halt blocks new positions and schedules liquidation at a subsequent open. Gaps can exceed these limits.
- A setup must have at least 1.8 net reward per unit of risk and estimated relative performance above modeled round-trip costs. This is a screening rule. The actual stop and target path can differ from the model's fixed horizon.''')
    st.markdown('[Delivery charges](https://zerodha.com/charges/) · [NSE sessions](https://www.nseindia.com/market-data/market-timings)')


def portfolio(s,cfg,exists,p,db):
    w = worker()
    active = w.active()
    st.subheader('Forward paper account')
    st.caption('Auto review checks every 15 minutes while this server is running. It records fresh daily decisions after 17:00 IST. It cannot send orders. Starting a new book locks the current limits.')
    a,b,c = st.columns(3)
    ready = (not st.session_state.get('desk_error') and current(p,ist_now()) and
             str(p.dates[-1].date())==str(ist_now().date()) and s['last']!=str(p.dates[-1].date()))
    if a.button('Record close' if exists else 'Start paper book',type='primary',disabled=active or not ready):
        try:
            commit(p,cfg,db)
            st.rerun()
        except Exception as exc:
            st.warning(str(exc))
    if b.button('Start auto review',disabled=active or (exists and s.get('rules_id')!=p.rules_id)):
        try:
            w.start(cfg)
            st.rerun()
        except ValueError as exc:
            st.warning(str(exc))
    if c.button('Stop auto review',disabled=not active):
        w.stop()
        st.rerun()
    st.caption(('Active · ' if active else '')+w.message)
    if st.button('Reload account'):
        st.rerun()
    if not exists:
        st.info('Ready for the first observation. Review Limits before recording. A book starts with cash and no historical fills.')
    m = summary(s)
    eq = s['curve'][-1]['equity'] if s['curve'] else cfg.capital
    stats([('Equity',money(eq),f"{m['net']:+.2f}% marked",tone(m['net'])),
           ('Cash',money(s['cash']),f"{len(s['holdings'])} held · {len(s['pending'])} pending",''),
           ('Max drawdown',f"{m['drawdown']:.2f}%",f"Halt at {cfg.halt:.0%}",'down' if m['drawdown'] else ''),
           ('vs passive',f"{m['excess']:+.2f} pp",f"{len(s['curve'])} sessions",tone(m['excess']))])
    if s['halted']:
        st.error('Drawdown halt is active. New entries are blocked. Outstanding positions are scheduled to exit at the next observed open.')
    if exists:
        st.caption(f"First observation {s['opened'][:16].replace('T',' ')} IST · Last processed close {s['last']} · First fill must occur after the signal day.")
        if s['curve']:
            point = s['curve'][-1]
            excess = 100*(point['equity_net']-point['passive_net'])/cfg.capital
            reviewed = len(s['reviews'])-1
            st.subheader('Forward comparison')
            st.write(f"After estimated exit charges at this close, V5 has **{money(point['equity_net'])}** vs buy and hold **{money(point['passive_net'])}** ({excess:+.2f} pp).")
            st.caption(f"Marked values above exclude future sale costs. {reviewed} of {len(s['curve'])} follow-up closes reviewed · {m['closed']} exits · {money(m['costs'])} charged to V5 so far.")
            if reviewed!=len(s['curve']):
                st.warning('Some closes were missed. Holdings were marked, but missed signals were never recreated.')
            if reviewed<252 or m['closed']<20:
                st.info('Collecting forward evidence. The first review requires 252 observed follow-up closes and 20 completed trades.')
            elif excess<=0 or point['equity_net']<=cfg.capital or s['halted'] or reviewed!=len(s['curve']):
                st.warning('Forward check failed. Review the return, benchmark, coverage and halt history.')
            else:
                st.info('Ahead in this paper sample. A single result cannot establish a durable advantage.')
            st.line_chart(pd.DataFrame(s['curve']).set_index('date')[['equity','passive']])
        with st.expander('Last recorded decisions'):
            review = s['reviews'][-1]
            st.caption(f"{review['observed'][:19]} IST · {review['regime']} · Rules {s['rules_id'][:12]} · Data {review['data_id'][:12]}")
            st.dataframe(pd.DataFrame(review['reasons'].items(),columns=['Stock','Decision reason']),hide_index=True)
        for title,rows in [('Holdings',list(s['holdings'].values())),('Next-open reservations',s['pending']),
                           ('Fills',s['fills'][::-1]),('Exceptions and skipped entries',s['events'][::-1])]:
            with st.expander(f'{title} · {len(rows)}',expanded=bool(rows) and len(rows)<6):
                if rows:
                    st.dataframe(pd.DataFrame(rows).round(3),hide_index=True)
                else:
                    st.caption('No records yet.')
        st.download_button('Download paper audit trail',json.dumps(s,indent=2),'paper-v5.json')


def pulse(s,rows,fresh,p):
    st.subheader('Market monitor')
    source = st.radio('Quote source',[YAHOO,KITE] if configured() else [YAHOO],horizontal=True)
    if not configured():
        st.caption('Read-only Kite requires KITE_API_KEY and KITE_ACCESS_TOKEN in the server environment. Yahoo data can be delayed.')
    auto = st.toggle('Refresh each minute during regular hours while this view is open')
    @st.fragment(run_every='60s' if auto else None)
    def board():
        now = ist_now()
        trade_hours = now.weekday()<5 and 555<=now.hour*60+now.minute<930
        key = 'live_desk_'+source
        saved = CACHE/'quotes.json'
        if key not in st.session_state and source==YAHOO and saved.exists():
            st.session_state[key] = json.loads(saved.read_text(encoding='utf8'))
        if st.button('Refresh 32 prices',icon=':material/refresh:') or (auto and trade_hours):
            try:
                with st.spinner('Checking quotes and timestamps…'):
                    st.session_state[key] = snapshot(source)
            except Exception:
                st.warning('Feed unavailable. No alerts produced.')
                return
        if key not in st.session_state:
            st.info('Refresh to fetch quotes.')
            return
        snap = st.session_state[key]
        stamp = ist_now()
        marks,live = signals(s,snap,rows,stamp,fresh and current(p,stamp))
        if not marks:
            st.warning('No usable quotes returned. Alerts are paused.')
            return
        df = pd.DataFrame(marks)
        status = 'Same-session quotes' if live else 'Snapshot only · Alerts paused outside hours or for incomplete or stale data'
        st.caption(f"{status} · Retrieved {snap['requested'][:19].replace('T',' ')} IST · {len(marks)} of 32 symbols")
        if live:
            for r in marks:
                if r['Observation'] in ('Below stop','Above target','Outside band','Exit scheduled'):
                    st.warning(r['Stock']+' · '+r['Observation'])
        stats([('Advancing',str(int((df['Move %']>0).sum())),'From session open','up'),
               ('Declining',str(int((df['Move %']<0).sum())),'From session open','down'),
               ('Median move',f"{df['Move %'].median():+.2f}%",'Available stocks','')])
        st.dataframe(df.sort_values('Move %',ascending=False).round(2),hide_index=True,height=460)
        st.caption('The monitor flags price levels only. Daily decisions use completed Yahoo bars. No trade is booked from this screen.')
        st.download_button('Export prices',df.to_csv(index=False),'v5-prices.csv')
    board()


def workspace():
    if 'next_symbol' in st.session_state:
        st.session_state.desk_pick = st.session_state.pop('next_symbol')
    view = st.segmented_control('Decision workflow',['Today','V5.1','Market pulse','Paper account','Evidence','Limits'],
        default='Today',required=True,label_visibility='collapsed',key='desk_view')
    db = storage()
    _,book = db.read(KEY)
    cfg = Limits(**book['limits']) if book else st.session_state.get('desk_cfg',Limits())
    s = book or new(cfg)
    if view=='Limits':
        settings(cfg,bool(book) or worker().active())
        return
    if view in ('Today','V5.1') or not path().exists():
        if st.button('Refresh daily scan',icon=':material/refresh:'):
            try:
                with st.spinner('Fetching 32 daily histories…'):
                    refresh()
                st.session_state.pop('desk_error',None)
            except Exception as exc:
                st.session_state.desk_error = str(exc) if isinstance(exc,ValueError) else 'Provider unavailable.'
    if not path().exists():
        st.warning('A complete daily panel is required. Use Refresh daily scan to obtain market histories.')
        return
    file = path()
    try:
        p = panel(str(file),file.stat().st_mtime_ns,rules_id())
    except (OSError,ValueError,KeyError) as exc:
        st.error(f'Price archive needs a refresh. {exc}')
        return
    date = str(p.dates[-1].date())
    fresh = current(p,ist_now()) and not st.session_state.get('desk_error')
    capital_note = '' if view=='V5.1' else f' · {money(cfg.capital)} initial'
    st.html(f'<div class="desk-stamp">{date} close · Yahoo adjusted bars · 32 NSE stocks · 8 sectors{capital_note}</div>')
    if st.session_state.get('desk_error'):
        st.warning(st.session_state.desk_error)
    if view=='V5.1':
        from desk.v51_ui import workspace as trend_desk
        trend_desk(p,db,cfg,fresh,pulse)
        return
    if book and s['last']!=date:
        st.warning('Paper ledger and daily scan have different dates. Update the paper account before reviewing new reservations.')
        fresh = False
    if book and (s.get('rules_id')!=p.rules_id or
                 (s['last']==date and s['reviews'][-1]['data_id']!=p.data_id)):
        st.warning('Rules or data have changed since the recorded observation. Review the frozen paper decisions.')
        fresh = False
    if view=='Paper account':
        portfolio(s,cfg,bool(book),p,db)
        return
    rows = decide(p,len(p.dates)-1,s,cfg.costs())
    if view=='Market pulse':
        pulse(s,rows,fresh,p)
        return
    report = st.session_state.get('desk_run')
    if not report and RESULT.exists():
        report = json.loads(RESULT.read_text(encoding='utf8'))
    if report and (report['limits']!=asdict(cfg) or report['runs'][0]['end']!=date or
                   report.get('data_id')!=p.data_id or report.get('rules_id')!=p.rules_id):
        report = None
    if view=='Evidence':
        if HOLDOUT.exists() or REVIEW.exists():
            choices = ['Current desk']
            if HOLDOUT.exists():
                choices.append('Separate 32 stocks')
            if REVIEW.exists():
                choices.append('Strategy review')
            mode = st.segmented_control('Evidence view',choices,default='Current desk',
                                        required=True,key='v5_universe')
            if mode=='Strategy review':
                from desk.review_ui import assessment
                assessment(json.loads(REVIEW.read_text(encoding='utf8')))
                return
            if mode=='Separate 32 stocks':
                external = json.loads(HOLDOUT.read_text(encoding='utf8'))
                st.caption('Frozen historical experiment · ₹100,000 starting capital · Independent of your Limits settings')
                evaluation(external)
                with st.expander('Frozen universe and rules'):
                    st.json(external['plan'])
                st.download_button('Export stock holdout',json.dumps(external,allow_nan=False),'decision-holdout.json')
                return
        if st.button('Run historical comparison',type='primary'):
            with st.spinner('Replaying three horizons at base and stressed costs…'):
                try:
                    report = study(p,cfg)
                    st.session_state.desk_run = report
                except ValueError as exc:
                    st.warning(str(exc))
        if report:
            evaluation(report)
            st.download_button('Export evaluation',json.dumps(report,allow_nan=False),'decision-v5.json')
        else:
            st.info('Run a comparison for the current data and assumptions.')
        return
    if not fresh:
        st.warning('Review only. The feed or account is out of date. Current entry decisions are paused.')
    if report:
        n = report['runs'][0]['normal']
        result = 'Historical checks passed · Research only' if report['cleared'] else 'Historical checks failed · Paper only'
        st.html(f'<div class="desk-check">{result} · Last 252 sessions {n["net"]:+.2f}% vs passive {n["passive"]:+.2f}% · Closed trades {n["closed"]}</div>')
    else:
        st.caption('No matching historical evaluation. Use Evidence to check current assumptions.')
    overview(p,rows,cfg,s,fresh)
