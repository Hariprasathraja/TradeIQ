"""TradeIQ portfolio home. Signals never submit orders."""
from copy import deepcopy
import json
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard.ui import stats,money,tone,DESK,goto
from data.market import ist_now
from desk.service import storage,current
from desk.view import plot
from desk.v52 import Limits,create,review,costs
from desk.v52_study import REPORT,protocol
from desk.v52_diagnostic import OUT
from desk.v52_forward import KEY,DAILY,PRICES,record,version,snapshot
from desk.v67_reviews import Primary,refresh
from desk.forward_view import view as validation_view


@st.cache_data(max_entries=2,show_spinner=False)
def market_cache(source,modified,code):
    return snapshot()


@st.cache_resource
def worker():
    w=Primary()
    try:
        w.resume()
    except (KeyError,ValueError,OSError) as exc:
        w.message=f'Auto review paused. {exc}'
    return w


def chart(x,lines,height=255):
    fig=go.Figure()
    for label,series,color in lines:
        fig.add_scatter(x=x,y=series,name=label,mode='lines',line=dict(color=color,width=1.9))
    plot(fig,height)


def evidence():
    if not REPORT.exists():
        st.warning('The archived V5.2 study is unavailable.')
        return
    data=json.loads(REPORT.read_text(encoding='utf8'))
    if data['plan']['protocol']!=protocol():
        st.warning('These results apply to a previous version of the rules.')
    st.subheader('Did the AI improve the portfolio?')
    st.caption('Four baskets of 32 stocks · ₹100,000 each · Returns after modeled costs. The fourth basket and ETF were new inputs. All periods overlap previously studied dates.')
    a,b=st.columns(2)
    days=a.selectbox('Sessions',[1260,756,252],key='core_days')
    factor=b.radio('Trading costs',[1,2],format_func=lambda x:'Base' if x==1 else 'Double',horizontal=True,key='core_factor')
    results=[]
    for name,g in data['groups'].items():
        x=next(r for r in g['windows'] if r['days']==days and r['multiple']==factor)
        results.append({'Basket':name,'V5.2 %':x['total'],'ETF %':x['passive'],'Stocks %':x['basket'],
                        'AI pp':x['ai_pp'],'Core + cash %':x['core_cash'],'DD %':x['total_dd'],
                        'ETF DD %':x['passive_dd'],'Invested %':x['exposure'],'Costs ₹':x['costs'],
                        'Stock exits':x['exits'],'Halted':x['halted']})
    st.dataframe(pd.DataFrame(results).round(2),hide_index=True)
    st.caption(f"{x['start']} to {x['end']} · AI pp measures the difference from the same ETF trades with 20% held in cash. ETF and Stocks are separate buy-and-hold portfolios. DD is maximum drawdown.")
    if not data['passed']:
        st.warning('V5.2 failed the historical test. In all four 1,260-session base runs the 10% halt triggered early. No automatic restart occurred.')
    st.subheader('What happened after the halt?')
    label=st.radio('Full history at base costs',list(data['groups']),index=3,horizontal=True,key='core_history')
    group=data['groups'][label]
    df=pd.DataFrame(group['detail']['curve'])
    cap=data['plan']['protocol']['defaults']['capital']
    chart(df.date,[(name,100*(df[key]/cap-1),color) for key,name,color in
          [('basket','32 stocks','#e1b16a'),('passive','ETF','#8babf8'),('total','V5.2','#37dcb0')]])
    st.caption('Full 1,260 sessions, base costs · Green V5.2 · Blue ETF · Gold 32 stocks · Cumulative return %')
    st.write(f"V5.2 beat both passive portfolios in **{group['wins']} of five** separate 252-session periods. Each period starts with fresh capital.")
    with st.expander('Reset periods and simulated transactions'):
        st.dataframe(pd.DataFrame(group['blocks'])[['start','end','total','passive','basket','ai_pp','halted']].round(2),hide_index=True)
        st.dataframe(pd.DataFrame(group['detail']['fund']+group['detail']['stocks']).sort_values('date').round(3),hide_index=True)
    if OUT.exists():
        alt=json.loads(OUT.read_text(encoding='utf8'))[label]
        st.markdown('**Follow-up test · historical only**')
        st.write(f"Raising the account halt to 30% while keeping the stock halt at 10% produced {alt['total']:+.2f}% over 1,260 sessions with a {alt['total_dd']:.2f}% drawdown. The stock allocation added {alt['ai_pp']:+.2f} percentage points versus cash.")
        st.caption('This comparison was added after reviewing the original result. It does not change paper settings.')
    with st.expander('Research limits, excluded dates and frozen rules'):
        st.write('These baskets use present-day survivors. We aligned all 129 instruments on positive-volume dates after ETF data validation failed. Omitting sessions can miss stops or gaps and change the start date. The forward account uses its own 33-instrument calendar.')
        st.json(data['calendar'])
        st.json(data['plan'])
    st.download_button('Download research archive',REPORT.read_bytes(),'v52-results.json')


def settings(cfg,locked):
    st.subheader('Paper account settings')
    st.caption('The first recorded close freezes the rules and limits. Until then, changes last for this session. V5 and V5.1 use separate accounts.')
    with st.form('v52_config'):
        a,b=st.columns(2)
        capital=a.number_input('Starting capital ₹',50000.,100000000.,float(cfg.capital),10000.,disabled=locked)
        halt=b.slider('Account and stock drawdown halt %',2,30,round(cfg.halt*100),disabled=locked)
        risk=a.slider('Risk per trade, % of stock allocation',.1,1.,round(cfg.risk*100,2),.1,disabled=locked)
        weight=b.slider('Position cap, % of stock allocation',5,20,round(cfg.weight*100),disabled=locked)
        slip=a.number_input('One-way slippage in bps',0.,100.,float(cfg.impact),1.,disabled=locked)
        broker=b.number_input('Brokerage in bps',0.,100.,float(cfg.brokerage),1.,disabled=locked)
        dp=a.number_input('DP charge per sale ₹',0.,100.,float(cfg.dp),disabled=locked)
        if st.form_submit_button('Apply paper settings',disabled=locked):
            st.session_state.v52_limits=Limits(capital,risk/100,weight/100,halt/100,slip,broker,dp)
            st.rerun()
    st.write('The ETF starts with 80% of capital. Its budget is halved below 97% of its 200-day average and restored above 103%. The remaining 20% funds the V5.1 stock strategy. The two allocations drift with returns and never borrow from each other.')
    st.write('A combined drawdown halt sells at the next observed open and blocks re-entry. A stock-only halt leaves the ETF independent. Opening gaps can exceed the configured limits. A halt remains in effect for the life of this trial.')
    st.markdown('Historical results use fixed defaults. Brokerage, taxes, spreads and actual fills can vary. [Delivery charges](https://zerodha.com/charges/) · [ETF tax reference](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/stt-etfs)')


def book_view(m,db,book,cfg,valid):
    w=worker()
    active=w.active()
    st.subheader('Forward paper account')
    st.write(f"Starting cash **{money(cfg.capital)}** · ETF budget {money(.8*cfg.capital)} · Stock budget {money(.2*cfg.capital)} · Halt {cfg.halt:.0%}")
    st.caption('The first close locks settings. Auto review checks every 15 minutes after 17:00 IST on weekdays while this PC and server are running. It may create the first record. Enabled reviews resume when the portfolio desk reopens. No broker orders are sent.')
    now=ist_now()
    due=valid and str(now.date())==str(m.p.dates[-1].date()) and (not book or book['last']!=str(now.date()))
    a,b,c=st.columns(3)
    if a.button('Record close' if book else 'Start paper account',disabled=active or not due,type='primary'):
        try:
            record(m,cfg,db)
            st.rerun()
        except Exception as exc:
            st.warning(str(exc))
    if b.button('Start auto review',disabled=active or (book is not None and book['version']!=version(m))):
        try:
            w.enable(cfg)
            st.rerun()
        except (ValueError,KeyError,OSError) as exc:
            st.warning(str(exc))
    if c.button('Stop auto review',disabled=not active):
        w.disable()
        st.rerun()
    st.caption(('Active · ' if active else '')+w.message)
    if st.button('Reload paper account'):
        st.rerun()
    if not book:
        st.info('No recorded decisions. You can start with a fresh same-day close after 17:00 IST. All previews remain hypothetical.')
        return
    st.caption(f"First record {book['opened'][:19]} IST · Last review {book['last']} · Rules {book['version'][:12]}")
    if book['halted']:
        st.error('Portfolio halt active. No further entries.')
    if book['curve']:
        point=book['observations'][-1]['liquidation']
        st.markdown('**Estimated values after exit costs**')
        stats([(name,money(point[k]),f"{100*(point[k]/cfg.capital-1):+.2f}%",tone(point[k]-cfg.capital))
               for k,name in [('total','V5.2'),('core_cash','Core + cash'),('passive','ETF'),('basket','32 stocks')]])
        df=pd.DataFrame(book['curve']).set_index('date')
        st.line_chart(df[['total','passive','basket']])
        st.caption('Chart shows daily marks before hypothetical sale costs. No historical signals were inserted into this paper account.')
    sat=book['sat']
    st.write(f"ETF units **{book['core']['units']:g}** · Combined cash **{money(book['core']['cash']+sat['cash'])}**")
    for label,records in [('Stock holdings',list(sat['holdings'].values())),
                          ('Reserved orders',([book['order']] if book['order'] else [])+sat['pending']),
                          ('Fills',sorted(book['core']['fills']+sat['fills'],key=lambda x:x['date'],reverse=True)),
                          ('Skipped orders and gaps',book['events']+sat['events'])]:
        with st.expander(f'{label} · {len(records)}',expanded=bool(records) and len(records)<5):
            if records:
                st.dataframe(pd.DataFrame(records).round(3),hide_index=True)
            else:
                st.caption('No records yet.')
    st.download_button('Export full paper history',json.dumps(book,indent=2),'v52-paper.json')


def overview(m,cfg,book,ready):
    i=len(m.close)-1
    price,ma=float(m.close[i]),float(m.ma[i])
    preview=deepcopy(book) if book else create(cfg)
    mode=review(m,i,preview) if ready else 'Paused'
    core=preview['core']
    order=preview['order'] if ready else None
    sat=preview['sat']
    if not ready:
        title='Review paused'
        note='Refresh prices and reconcile the paper account before checking new decisions.'
    elif preview['halted']:
        title='Portfolio halt'
        note='New entries are locked. Any remaining holdings exit at the next observed open.'
    elif order:
        title=('Half ETF budget' if mode=='Reduced' else 'Full ETF budget')+(' reserved' if book else ' proposed')
        note='The next open sets the whole-unit quantity. '+('Paper reservation only.' if book else 'Preview only. No order has been recorded.')
    else:
        title='Keep current ETF position'
        note='No change in trend state. The existing core allocation continues.'
    st.html(f'<div class="v4banner"><div><strong>{title}</strong><div>{note}</div></div><span class="badge caution">{mode}</span></div>')
    target=0 if mode=='Halted' else .5 if mode=='Reduced' else 1.
    budget=(core['cash']+core['units']*price)*target
    desired=int(budget/(price+costs(preview)[1].cost(price)))
    stats([('NIFTYBEES',money(price),f'{price/ma-1:+.2%} vs MA 200',''),
           ('ETF units',f"{core['units']:g}",f'Estimate {desired} after change' if order else 'Current paper units',''),
           ('Stock budget',money(sat['limits']['capital']),'At inception',''),
           ('Stock setups',str(len(sat['pending'])) if ready else '—',m.p.regime(i),'')])
    st.caption('Historical checks failed. This workspace is for paper research only. See Results for costs, drawdowns and buy-and-hold comparisons.')
    st.subheader('ETF trend and risk thresholds')
    chart(m.p.dates[-252:],[('NIFTYBEES',m.close[-252:],'#37dcb0'),('Restore',1.03*m.ma[-252:],'#8babf8'),('Reduce',.97*m.ma[-252:],'#fa8795')],220)
    st.caption(f"Last 252 sessions · Green ETF · Blue restore above {money(1.03*ma)} · Red reduce below {money(.97*ma)}. The initial state inside the band uses the 200-day average of {money(ma)}.")
    st.subheader('AI stock allocation')
    if sat['halted']:
        st.warning('Stock risk halt active. No new stock reservations.')
    elif ready:
        st.write('New stock entries paused while ETF exposure is reduced.' if mode=='Reduced' else
                 'Weekly entry review. Stock positions are checked daily.' if m.model.entry_day[i] else
                 'Between weekly reviews. Entries are checked after the first trading session of each week. Exits are monitored daily.')
    if ready and sat['pending']:
        st.dataframe(pd.DataFrame(sat['pending'])[['symbol','qty','low','high','stop','loss']].round(2),hide_index=True)
    rows=m.model.scan(i)
    table=pd.DataFrame([{'Rank':r['rank'],'Stock':r['symbol'],'Sector':r['sector'],'Close ₹':r['price'],
                          '42d forecast %':r['forecast']*100,'Relative pp':r['relative']*100,
                          'Signal checks':'Pass' if all(r['checks'].values()) else 'Wait',
                          'Failed checks':' · '.join(k for k,v in r['checks'].items() if not v)} for r in rows]).round(2)
    st.dataframe(table if st.toggle('Show full basket') else table.head(5),hide_index=True)
    st.caption('Ranks use relative strength, sector trends, downside risk and a rolling ridge forecast. Signal checks precede timing, cost and portfolio checks. Rank alone never reserves a position.')
    st.download_button('Export ranked watchlist',table.to_csv(index=False),'v52-ranks.csv')
    st.button('Open earlier decision desk',on_click=goto,args=(DESK,))


def workspace(recommendations=False):
    w=worker()
    from desk import v60_view
    shadow=v60_view.worker()
    research62=st.query_params.get('study')=='v62'
    research63=st.query_params.get('study')=='v63'
    research64=st.query_params.get('study')=='v64'
    research65=st.query_params.get('study')=='v65'
    research66=st.query_params.get('study')=='v66'
    research67=st.query_params.get('study')=='v67'
    research68=st.query_params.get('study')=='v68'
    from desk.v70_view import observer
    observer()
    from desk.v77_view import watch
    watch()
    from desk.v81_view import watch as watch81
    watch81()
    from desk.prior_sessions import watch as watch_prior
    watch_prior()
    from desk.volume_view import watch as watch_volume
    watch_volume()
    from desk import feed_retry
    feed_retry.watch()
    from desk.stock_results_view import watch as stock_watch
    stock_watch()
    if recommendations:
        from desk.recommendation_view import panel
        panel()
        return
    from dashboard.ui import RECOMMEND
    st.button('Recommendations  ·  What to trade, when and how much',icon=':material/explore:',
              key='rec_shortcut',on_click=goto,args=(RECOMMEND,),width='stretch')
    research81=st.query_params.get('study')=='v81'
    research69=st.query_params.get('study')=='v69'
    research70=st.query_params.get('study')=='v70'
    research71=st.query_params.get('study')=='v71'
    research72=st.query_params.get('study')=='v72'
    research73=st.query_params.get('study')=='v73'
    research74=st.query_params.get('study')=='v74'
    research75=st.query_params.get('study')=='v75'
    research76=st.query_params.get('study')=='v76'
    research77=st.query_params.get('study')=='v77'
    research78=st.query_params.get('study')=='v78'
    research79=st.query_params.get('study')=='v79'
    research80=st.query_params.get('study')=='v80'
    view=st.segmented_control('Portfolio workflow',['Overview','Paper account','Validation','V6.0 shadow','Results','Settings'],
        key='v52_view',default='Results' if research62 or research63 or research64 or research65 or research66 or research67 or research68 or research69 or research70 or research71 or research72 or research73 or research74 or research75 or research76 or research77 or research78 or research79 or research80 or research81 else 'V6.0 shadow' if st.query_params.get('shadow')=='1' else 'Overview',
        required=True,label_visibility='collapsed')
    if view=='V6.0 shadow':
        v60_view.view(shadow,chart,w)
        return
    if view=='Results':
        feed_retry.guide()
        picker=st.expander('Choose a study or browse past results',expanded=not (research70 or research76 or research77 or research81))
        study=picker.radio('Study',['V5.2 portfolio','V5.3 drawdown research','V5.4 adaptive exposure',
            'V5.5 market regimes','V5.6 diversified equity','V5.7 recovery','V5.8 stock selection',
            'V5.9 index and stocks','V6.2 gold and stocks','V6.3 adaptive gold','V6.4 fixed allocation','V6.5 equal weight',
            'V6.6 passive comparison','V6.7 data and costs','V6.8 downside and recovery','V6.9 stock selection and defense','V7.0 allocation','V7.1 stock selection vs 70/30',
            'V7.2 quality and index fallback','V7.3 liquidity and momentum','V7.4 downside and attribution','V7.5 index replacement','V7.6 quote reconciliation','V7.7 NSE validation','V7.8 ETF recovery','V7.9 adaptive ETF exposure','V8.0 equity and gold','V8.1 forward comparison'],
            index=27 if research81 else 26 if research80 else 25 if research79 else 24 if research78 else 23 if research77 else 22 if research76 else 21 if research75 else 20 if research74 else 19 if research73 else 18 if research72 else 17 if research71 else 16 if research70 else 15 if research69 else 14 if research68 else 13 if research67 else 12 if research66 else 11 if research65 else 10 if research64 else 9 if research63 else 8 if research62 else 0,
            horizontal=True,key='desk_study')
        if study=='V5.2 portfolio':
            evidence()
        elif study=='V5.3 drawdown research':
            from desk.v53_view import view as research
            research(chart)
        elif study=='V5.4 adaptive exposure':
            from desk.v54_view import view as research
            research(chart)
        elif study=='V5.5 market regimes':
            from desk.v55_view import view as research
            research(chart)
        elif study=='V5.6 diversified equity':
            from desk.v56_view import view as research
            research(chart)
        elif study=='V5.7 recovery':
            from desk.v57_view import view as research
            research(chart)
        elif study=='V5.8 stock selection':
            from desk.v58_view import view as research
            research(chart)
        elif study=='V8.1 forward comparison':
            from desk.year_end import panel as deadline_review
            deadline_review()
            from desk.shock_forward_view import panel as shock_research
            shock_research()
            from desk.defense_view import panel as defense_comparison
            defense_comparison()
            from desk.v81_view import view as research
            from desk.trial_health import panel as market_data_checks
            research(chart)
            market_data_checks()
        elif study=='V8.0 equity and gold':
            from desk.v80_view import view as research
            research(chart)
        elif study=='V7.9 adaptive ETF exposure':
            from desk.v79_view import view as research
            research(chart)
        elif study=='V7.8 ETF recovery':
            from desk.v78_view import view as research
            research()
        elif study=='V7.7 NSE validation':
            from desk.v77_view import view as research
            research(chart)
        elif study=='V7.6 quote reconciliation':
            from desk.v76_view import view as research
            research(chart,w,shadow)
        elif study=='V7.5 index replacement':
            from desk.v75_view import view as research
            research(chart,w,shadow)
        elif study=='V7.4 downside and attribution':
            from desk.v74_view import view as research
            research(chart,w,shadow)
        elif study=='V7.3 liquidity and momentum':
            from desk.v73_view import view as research
            research(chart,w,shadow)
        elif study=='V7.2 quality and index fallback':
            from desk.v72_view import view as research
            research(chart,w,shadow)
        elif study=='V7.1 stock selection vs 70/30':
            from desk.v71_view import view as research
            research(chart,w,shadow)
        elif study=='V7.0 allocation':
            from desk.v70_view import view as research
            research(chart,w,shadow)
        elif study=='V6.9 stock selection and defense':
            from desk.v69_view import view as research
            research(chart,w,shadow)
        elif study=='V6.8 downside and recovery':
            from desk.v68_view import view as research
            research(chart,w,shadow)
        elif study=='V6.7 data and costs':
            from desk.v67_view import view as research
            research(chart,w,shadow)
        elif study=='V6.6 passive comparison':
            from desk.v66_view import view as research
            research(chart,w,shadow)
        elif study=='V6.5 equal weight':
            from desk.v65_view import view as research
            research(chart,w,shadow)
        elif study=='V6.4 fixed allocation':
            from desk.v64_view import view as research
            research(chart,w,shadow)
        elif study=='V6.3 adaptive gold':
            from desk.v63_view import view as research
            research(chart,w,shadow)
        elif study=='V6.2 gold and stocks':
            from desk.v62_view import view as research
            research(chart)
        else:
            from desk.v59_view import view as research
            research(chart)
        return
    db=storage()
    _,book=db.read(KEY)
    if view=='Validation':
        validation_view(book,w)
        return
    cfg=Limits(**book['limits']) if book else st.session_state.get('v52_limits',Limits())
    if view=='Settings':
        settings(cfg,bool(book) or w.active())
        return
    if st.button('Refresh market data',icon=':material/refresh:'):
        try:
            with st.spinner('Checking NIFTYBEES and 32 stock histories…'):
                refresh()
            st.session_state.pop('v52_error',None)
        except Exception as exc:
            st.session_state.v52_error=str(exc) if isinstance(exc,ValueError) else 'Provider unavailable. Last snapshot retained.'
    source=DAILY if DAILY.exists() else PRICES
    try:
        m=market_cache(str(source),source.stat().st_mtime_ns,protocol()['hashes'])
    except (OSError,ValueError,KeyError) as exc:
        st.warning(f'Complete price data required. {exc}')
        return
    day=str(m.p.dates[-1].date())
    st.html(f'<div class="desk-stamp">{day} close · Yahoo adjusted prices with NSE gap checks · {money(cfg.capital)} starting cash</div>')
    error=st.session_state.get('v52_error')
    if error:
        st.warning(error)
    valid=bool(not error and current(m.p,ist_now()))
    if book and (book['version']!=version(m) or (book['last']==day and book['observations'][-1]['data']!=m.data_id)):
        valid=False
        st.warning('Data or rules changed after the observation. Original decisions preserved.')
    if view=='Paper account':
        book_view(m,db,book,cfg,valid)
    else:
        if book:
            state='on' if w.active() else 'off'
            st.caption(f"Forward trial · {len(book['curve'])} follow-up sessions · Auto review {state} · See Validation for progress")
        st.caption(f"V6.0 shadow · Auto review {'on' if shadow.active() else 'off'} · Separate V5.9 forward comparison")
        overview(m,cfg,book,valid and (not book or book['last']==day))
