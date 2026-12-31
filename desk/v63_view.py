"""V6.3 study and progress toward forward validation."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v59 import outcome
from desk.v63 import LABELS, REQUIRED
from desk.v63_replay import read_results


def result(x):
    return f"{x['net']:+.2%} / {x['dd']:.2%}" if x['feasible'] else 'Infeasible'


def progress(primary,shadow):
    from desk.v52_forward import KEY as main_key
    from desk.v60_feed import KEY as shadow_key
    from desk.v60 import verify,CHECKS
    _,main = primary.db.read(main_key)
    _,trial = shadow.db.read(shadow_key)
    if not trial or not main:
        st.caption('Open the paper accounts to check trial status.')
        return
    verify(trial)
    n = trial['sessions']
    due = next((i for i in CHECKS if i>n),None)
    remaining = f'Next checkpoint at session {due}' if due else 'Final checkpoint reached'
    st.caption(f"V5.2 · {len(main['curve'])} follow-up sessions · Auto review {'on' if primary.active() else 'off'}   |   V5.9 shadow · {n} of 252 sessions · {remaining} · Auto review {'on' if shadow.active() else 'off'}")
    st.progress(min(n/252,1.),text='V5.9 forward observation period')
    st.caption('The progress bar counts observed trading sessions. Only V5.2 and V5.9 have forward trials. Both accounts remain paper only.')


def view(chart,primary=None,shadow=None):
    st.subheader('V6.3 · Adaptive gold in India')
    try:
        d = read_results()
    except (ValueError,OSError,KeyError) as exc:
        st.warning(f'Cannot verify the study. {exc}')
        return
    panels = d['panels']
    if not d['passed']:
        st.warning('Research only. Adaptive gold failed the consistency test. No paper strategy has been changed.')
    st.caption('The selected stocks start at 30%. Every 21 sessions the ETF allocation targets more gold when the index is weak and gold leads, less when the index is strong and gold lags.')
    i = st.radio('Execution scenario',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 horizontal=True,key='v63_costs')
    full = [p['runs'][i]['full'] for p in panels.values()]
    pairs = [outcome(f['V63'],f['ETF']) for f in full]
    def ratio(n):
        return f'{n} / {len(full)}'
    stats([('Higher return',ratio(sum(x for x,y in pairs)),'Against NIFTYBEES',''),
           ('Smaller drawdown',ratio(sum(y for x,y in pairs)),'Against NIFTYBEES',''),
           ('Both goals',ratio(sum(x and y for x,y in pairs)),'Same basket and period',''),
           ('All tests passed',ratio(sum(p['passed'] for p in panels.values())),'All five settings','')])
    st.caption('Cumulative return after modeled costs / maximum drawdown. Each comparison covers five 252-session years. Earlier periods include four archived NSE corrections. Recent periods reuse V6.2 prices.')
    rows = [{'Basket':key,**{LABELS[k]:result(f[k]) for k in ('V63','ETF','V62','Balanced')}}
            for key,f in zip(panels,full)]
    st.dataframe(rows,hide_index=True,width='stretch')
    st.caption('Fixed V6.2 lets gold drift. Rebalanced 20% gold restores the original ETF mix when it drifts by five percentage points. All three use the same selected stocks.')
    with st.expander('Progress toward forward validation',expanded=True):
        if primary is not None and shadow is not None:
            try:
                progress(primary,shadow)
            except (ValueError,KeyError,OSError):
                st.warning('Trial status unavailable. Check the paper records.')
        st.write('Historical qualification remains open. Each basket must beat every required benchmark on both measures and pass the shorter tests in all five execution scenarios.')
    name = st.radio('Basket and market period',list(panels),horizontal=True,key='v63_panel')
    p = panels[name]
    r = p['runs'][i]
    dates = p['dates']
    st.caption(f"{dates[0]} to {dates[-1]} · ₹100,000 per portfolio · {p['coverage']} of 12 or more company reports available at each quarterly reset")
    chart(dates,[(LABELS[k],[100*x for x in r['curves'][k]],color)
                  for k,color in zip(('V63','ETF','V62','Balanced'),('#37dcb0','#8babf8','#e1b16a','#c5a1fe'))
                  if k in r['curves']])
    st.caption('Cumulative return in percent. Charges reduce the account as trades occur. Final values include simulated liquidation.')
    st.dataframe([{'Portfolio':LABELS[k],'Net / drawdown':result(v),'Trading costs ₹':round(v['fees'],2),
                  'Fills':v['fills'],'Incomplete orders':v['unfilled'],'Funded':v['funded']}
                  for k,v in r['full'].items()],hide_index=True,width='stretch')
    st.subheader('Consistency across holding periods')
    b = st.selectbox('Compare V6.3 against',REQUIRED,format_func=LABELS.get,key='v63_benchmark')
    checks,periods = [],[]
    for length,w in r['windows'].items():
        c = w['counts'][b]
        checks.append({'Sessions':int(length),'Periods':len(w['rows']),'Higher return':c['wins'],
            'Smaller drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],
            'Passed':r['checks'][f'{length} vs {b}']})
        for row in w['rows']:
            periods.append(dict(sessions=int(length),start=row['start'],end=row['end'],benchmark=b,
              **{f'{k}_{field}':row[k][field] for k in ('V63',b) for field in ('net','dd','fees','feasible')}))
    st.dataframe(checks,hide_index=True,width='stretch')
    st.caption('Minimum 60% return wins and 50% joint wins, with no invalid comparisons. Each window starts in cash. Different horizons and baskets overlap.')
    st.download_button('Export comparison periods',pd.DataFrame(periods).to_csv(index=False),f'v63-{name}-{i}-{b}.csv')
    with st.expander('Gold decisions and failed checks'):
        log = pd.DataFrame(r['decisions'])
        log['current'] = (log['current']*100).round(2)
        log['target'] = (log['target']*100).round(2)
        st.caption('Current and target gold weights are percentages of the ETF budget. Orders are sized at the previous close. Volume limits and whole units can prevent a full fill.')
        st.dataframe(log,hide_index=True,width='stretch')
        st.write([k for k,v in r['checks'].items() if not v] or ['All checks passed here'])
    with st.expander('Earlier ETF-only check and price corrections'):
        extra = d['short']
        st.caption(f"{extra['start']} to {extra['end']} · {extra['sessions']} sessions. Earlier data gaps prevented the planned two-year minimum. This shorter check excludes stocks and cannot qualify V6.3.")
        st.dataframe([{'ETF portfolio':LABELS[k],'Net / drawdown':result(v)}
                      for k,v in extra['runs'][i].items()],hide_index=True,width='stretch')
        st.caption('Yahoo used the wrong share units for two funds on two dates. The raw study rejected those histories. The separate replay below uses the archived NSE prices and volumes after checking the conversion factors.')
        st.dataframe(d['edits'],hide_index=True,width='stretch')
        st.caption('Stock lists were chosen in a later period. Survivorship and restatement bias remain possible. Trading costs include slippage and market impact. Gold uses an equity ETF fee proxy. Personal taxes are excluded.')
