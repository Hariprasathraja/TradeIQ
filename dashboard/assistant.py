"""Decision support built on the exact rules used for paper rotation."""
from dataclasses import asdict
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from autonomous.engine import new_state
from backtesting.rotation import Costs, proposals
from config import WATCHLIST, ADDITIONAL, ROOT
from dashboard.ui import CSV, DEMO, YAHOO, AGENT, OVERVIEW, goto, money, stats, tone
from data.market import behind, cutoff, demo_data, ist_now
from intelligence.portfolio import validate
from strategies.rotation import ROTATIONS, SLOTS, Panel


@st.cache_data(max_entries=8,show_spinner=False)
def study(frames,cfg):
    panel = Panel(frames)
    results = {}
    for strategy in ROTATIONS:
        result = validate(panel,cfg,strategy,detail=True)
        sample = new_state(cfg,panel.symbols,strategy,SLOTS)
        rows = proposals(sample,panel,len(panel.dates)-1,cfg,Costs.for_settings(cfg))
        results[strategy] = (result,rows)
    return results, float(panel.breadth[-1]), bool(panel.review[-1])


def compare(results):
    rows = []
    for name,(r,_) in results.items():
        c = r['continuous']
        last = r['blocks'][-1]
        rows.append({'Strategy':name,'Net %':round(c['net_pct'],2),
                     'Double costs %':round(r['stress']['net_pct'],2),
                     'Cash-scaled basket %':round(c['matched_pct'],2),
                     'Max drawdown %':round(c['max_dd_pct'],2),
                     'Recent 504 %':round(last['net_pct'],2),'Trades':c['trades'],
                     'Checks':f"{sum(r['checks'].values())}/{len(r['checks'])}"})
    st.dataframe(pd.DataFrame(rows),hide_index=True)


def scorecard(r):
    c = r['continuous']
    last = r['blocks'][-1]
    stats([('Net · 2,016 sessions',f"{c['net_pct']:+.2f}%",f"{c['annualized_pct']:+.2f}% annualized",tone(c['net_pct'])),
           ('Latest 504',f"{last['net_pct']:+.2f}%",'Separate starting cash',tone(last['net_pct'])),
           ('Latest at 2× costs',f"{last['stress_pct']:+.2f}%",'All modeled costs doubled',tone(last['stress_pct'])),
           ('Peak drawdown',f"{c['max_dd_pct']:.2f}%",f"{c['exposure_pct']:.1f}% average invested",'down')])
    if not r['passed']:
        gap = c['net_pct']-c['matched_pct']
        recent = last['net_pct']-last['matched_pct']
        count = sum(r['checks'].values())
        st.warning(f"**Paper only · {count} of {len(r['checks'])} checks passed**  \n"
                   f"Difference from the cash-scaled basket in percentage points · Full test {gap:+.2f} · Latest 504 sessions {recent:+.2f}. "
                   "See Performance for the failed checks.")
    else:
        st.info('Historical checks passed · Forward paper testing only. Independent future performance is unknown.')


def evidence(r,cfg):
    c = r['continuous']
    line = pd.DataFrame(c['curve']).set_index('date')
    line.index = pd.to_datetime(line.index)
    include = st.checkbox('Include fully invested basket')
    cols = ['portfolio','matched']+(['passive'] if include else [])
    names = {'portfolio':'Strategy','matched':'Cash-scaled basket','passive':'Full basket'}
    fig = go.Figure()
    for col,color in zip(cols,['#39ddb0','#77a8ff','#edbe6a']):
        fig.add_scatter(x=line.index,y=100*(line[col]/cfg.capital-1),name=names[col],
                        mode='lines',line=dict(width=1.8,color=color),hovertemplate='%{y:+.2f}%')
    fig.update_layout(height=315,template='none',hovermode='x unified',margin=dict(l=50,t=40,b=24,r=12),
                      font=dict(color='#a9bbce',size=12),legend=dict(orientation='h',y=1.03,yanchor='bottom'),
                      paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
                      hoverlabel=dict(bgcolor='#172539'),yaxis=dict(automargin=True,ticksuffix='%',gridcolor='#253547',zerolinecolor='#50647c'),
                      xaxis=dict(automargin=True,showgrid=False))
    st.plotly_chart(fig,theme=None,width='stretch',config={'displayModeBar':False})
    st.caption(f"{c['start']} to {c['end']} · {money(cfg.capital)} starting cash. Equal-weight buy and hold returned "
               f"{c['passive_pct']:+.2f}% fully invested or {c['matched_pct']:+.2f}% when scaled to the strategy’s "
               "average exposure. This second comparison uses hindsight. Whole-share rounding changes actual exposure.")
    stats([('Round trips',str(c['trades']),f"{c['terminal_exits']} sold at test end",''),
           ('Mean trade',money(c['expectancy']) if c['expectancy'] is not None else '—','After costs',''),
           ('Profit factor',f"{c['profit_factor']:.2f}" if c['profit_factor'] is not None else '—','Gross gains / losses',''),
           ('Trading costs',money(c['costs']),'Fees and simulated slippage','')])
    st.subheader('Separate 504-session tests')
    st.dataframe(pd.DataFrame([{'From':b['start'],'To':b['end'],'Net %':round(b['net_pct'],2),
        '2× costs %':round(b['stress_pct'],2),'Cash-scaled basket %':round(b['matched_pct'],2),
        'Drawdown %':round(b['max_dd_pct'],2),'Trades':b['trades'],'Halted':b['halted']} for b in r['blocks']]),hide_index=True)
    st.caption('Each block starts flat. The blocks overlap the continuous test. The latest period has already been examined, so this is a retrospective comparison.')
    with st.expander('All checks and closed trades',expanded=True):
        for check,passed in r['checks'].items():
            st.write(('✓ ' if passed else '× ')+check)
        if c['fills']:
            table = pd.DataFrame(c['fills'])
            st.dataframe(table,hide_index=True)
            st.download_button('Export simulated fills',table.to_csv(index=False),'rotation-trades.csv','text/csv')


def paper_draft(rule,group):
    # Hand over the research choices only. The user starts a named paper book separately.
    st.session_state.rotation_draft = (rule,group)
    goto(AGENT)


def shortlist_view(rows,blocked,weekly,breadth,as_of,source,rule,group):
    st.caption(f"{as_of:%d %b %Y} · {breadth:.0%} above their 200-session average · "
               +('Weekly review session' if weekly else 'Between weekly reviews'))
    if blocked:
        st.warning('Saved, late or prior-day prices. New entries and sizing are paused. Historical research remains available.')
    else:
        st.caption('Illustrative fresh paper account. Estimates assume the next open equals the last close. Holdings, cooldowns and earlier losses in a running account can change its decisions.')
    table = []
    for row in rows:
        p = row.get('estimate') if not blocked and weekly else None
        tag = 'CHECK DATE' if blocked else row['signal']
        reason = ' · '.join(row['bear_case']) or ('Recheck at the next weekly review' if not weekly else 'Eligible for a simulated next open')
        if blocked:
            reason = 'Await a fresh same-day close'
        table.append({'Rank':row['rank'],'Symbol':row['symbol'],'Status':tag,
                      'Shares':p['qty'] if p else None,'Stop ₹':round(p['stop'],2) if p else None,
                      'Risk ₹':round(p['initial_risk'],2) if p else None,'Review':reason,
                      '6m %':round(100*row['return6'],1),'12m %':round(100*row['return12'],1),
                      'Volatility %':round(100*row['volatility'],1)})
    table = pd.DataFrame(table).dropna(axis=1,how='all')
    st.dataframe(table,hide_index=True,column_config={'Symbol':st.column_config.TextColumn(pinned=True)})
    a,b = st.columns([2,1],vertical_alignment='bottom')
    sym = a.selectbox('Inspect a chart',[row['symbol'] for row in rows])
    b.button('Open chart',on_click=goto,args=(OVERVIEW,sym),width='stretch')
    st.text(f"{sym} · {table.loc[table.Symbol==sym,'Review'].iloc[0]}")
    st.caption('The chart’s single-stock strategy is a separate diagnostic. A paper setup is a rule match, never a real order.')
    if source == YAHOO:
        st.button('Prepare paper test',on_click=paper_draft,args=(rule,group),icon=':material/account_balance_wallet:',disabled=blocked)


def assistant(cfg,source,load):
    if source==CSV:
        st.info('Portfolio rankings require simultaneous histories for at least five stocks. Choose Yahoo historical or Offline demo.')
        return
    choices = {'My watchlist':st.session_state.watchlist,'10-stock starter':WATCHLIST,
               '15 additional stocks':ADDITIONAL}
    a,b = st.columns(2)
    group = a.selectbox('Universe',list(choices),key='rotation_group')
    rule = b.selectbox('Portfolio strategy',ROTATIONS,key='rotation_rule')
    names = choices[group]
    if len(names)<5:
        st.info('Choose a preset or add at least five stocks to your watchlist.')
        return
    st.caption('A shared cash balance, four slots and weekly reviews. These rules use ten years of history independently of the single-stock controls.')
    with st.expander('Rules, costs and limits'):
        st.write('Momentum rotation ranks six- and twelve-month returns relative to one-year volatility. Defensive trend ranks by lowest 63-session volatility. Only top-four names can enter. Both require a positive six-month return and a healthy trend. Momentum rotation also requires a positive twelve-month return.')
        st.write('New positions require at least half the list above its 200-session average. Skip highly correlated stocks, gaps over one ATR and recent exits. Use a protective stop at least three ATR away and a four-ATR trailing stop. A broken trend or a large rank drop triggers a next-open exit.')
        st.write(f"Risk per trade {cfg.risk_fraction:.2%} · Allocation cap {cfg.max_allocation:.0%} · Total initial risk cap 2% · Drawdown halt {cfg.max_drawdown:.0%}. "
                 f"Use {max(cfg.fee_bps,15):g} bps fees and {cfg.slippage_bps:g} bps slippage per side plus ₹15 per sale. These are estimates. Gaps can exceed planned losses. No fixed target.")
        st.caption('Current constituents introduce survivorship bias. Historical prices can be revised. No live order book, broker-specific tax accounting or independent future test.')
    try:
        with st.spinner('Checking aligned histories and testing both portfolios…'):
            if source==DEMO:
                frames = {s:demo_data(s,2500) for s in names}
                errors,saved,stamp = {},{},'Separate 2,500-bar synthetic series'
            else:
                frames,errors,saved,stamp = load(source,tuple(names),'10y',str(cutoff()))
            if set(frames)!=set(names):
                st.error('Incomplete history. No ranking produced. Check '+', '.join(sorted(set(names)-set(frames))))
                return
            results,breadth,weekly = study(frames,cfg)
    except ValueError as exc:
        st.warning(str(exc))
        return
    as_of = frames[names[0]].index[-1]
    blocked = source==YAHOO and (bool(saved) or behind(as_of) or as_of.date()!=ist_now().date())
    if errors:
        st.warning('Feed issues · '+', '.join(errors))
    st.caption(f'{stamp} · {len(names)} stocks · {rule}')
    r,rows = results[rule]
    scorecard(r)
    today,tests,comparison = st.tabs(['Weekly review','Performance','Compare strategies'])
    with today:
        shortlist_view(rows,blocked,weekly,breadth,as_of,source,rule,group)
    with tests:
        evidence(r,cfg)
    with comparison:
        compare(results)
        st.caption('Fixed rules on the same dates. The research checks evaluate each strategy separately. No automatic switch to the winner.')
        export = dict(source=source,symbols=names,settings=asdict(cfg),fetched=stamp,saved=saved,
                      strategies={k:v[0] for k,v in results.items()})
        st.download_button('Export complete comparison',json.dumps(export,allow_nan=False),
                           'portfolio-comparison.json','application/json')
        report = max((ROOT/'reports').glob('portfolio-*.md'),default=None)
        if report:
            with st.expander('Saved comparison across both stock lists'):
                st.markdown(report.read_text(encoding='utf-8'))
