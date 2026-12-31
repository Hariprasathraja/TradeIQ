"""Read-only presentation of the sealed holdout study."""
import json
import pandas as pd
import streamlit as st

from desk.v56_view import SCENARIOS
from desk.v62 import BENCH, LABELS
from desk.v62_study import read_results, REPORT, digest
from desk.v62_starts import OUT, counts as start_counts


def net(x):
    return f"{x['net']:+.2%} / {x['dd']:.2%}" if x['feasible'] else 'Infeasible'


def view(chart):
    st.subheader('V6.2 · Gold and stock selection')
    try:
        data = read_results()
    except (OSError,ValueError,KeyError) as exc:
        st.warning(f'Study unavailable. {exc}')
        return
    panels = data['panels']
    passed = sum(p['passed'] for p in panels.values())
    st.caption('50% index ETF · 20% gold ETF · 30% annual stock selection. Keep the existing stock when the peer score advantage is at most 0.10 and the holding still qualifies.')
    if not data['passed']:
        st.warning(f'{passed} of 4 baskets passed every test. Research only. Paper orders remain unchanged.')
    else:
        st.info('Historical criteria met. Independent forward evidence is still required.')
    i = st.radio('Execution scenario',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,
                 key='v62_costs',horizontal=True)
    rows = []
    for name,p in panels.items():
        if not p['runs']:
            rows.append({'Basket':name,'V6.2':'Unavailable'})
            continue
        run = p['runs'][i]
        rows.append({'Basket':name,**{LABELS[k]:net(run['full'][k])
                     for k in ('V62','ETF','V59','GoldMix','Matched')},
                     'All tests here':'Pass' if run['passed'] else 'Fail'})
    st.caption('Cumulative return after modeled costs / maximum drawdown. Each comparison uses the same sessions and starting capital.')
    st.dataframe(rows,hide_index=True,width='stretch')
    name = st.radio('Stock basket',list(panels),horizontal=True,key='v62_panel')
    p = panels[name]
    if not p['runs']:
        st.json(p['failures'])
        return
    run = p['runs'][i]
    st.caption(f"{p['dates'][0]} to {p['dates'][-1]} · {p['etf']} and {p['gold']} · {len(p['symbols'])} stocks · 100,000 {('INR' if p['region']=='IN' else 'USD')} initial capital")
    chart(p['dates'],[(LABELS[k],[100*v for v in run['curves'][k]],color)
          for k,color in zip(['V62','ETF','V59','GoldMix','Matched'],
                             ['#37dcb0','#8babf8','#c5a1fe','#e1b16a','#eb8797']) if k in run['curves']])
    st.caption('Cumulative percentage return. Daily values deduct costs when incurred. The final value includes simulated sales.')
    details = [{'Strategy':LABELS[k],'Net / drawdown':net(x),'Costs':round(x['fees'],2),
                'Fills':x['fills'],'Unfilled orders':x['unfilled'],'Unsold value':round(x['residual'],2)}
               for k,x in run['full'].items()]
    st.dataframe(details,hide_index=True,width='stretch')
    st.subheader('Consistency across fresh starts')
    b = st.selectbox('Compare V6.2 with',BENCH,format_func=LABELS.get,key='v62_benchmark')
    counts,observations = [],[]
    for length,w in run['windows'].items():
        c = w['counts'][b]
        n = len(w['rows'])
        counts.append({'Sessions':int(length),'Periods':n,'Higher return':c['wins'],
                       'Smaller drawdown':c['lower'],'Both':c['both'],'Invalid':c['invalid'],
                       'Pass':run['checks'][f'{length} vs {b}']})
        for r in w['rows']:
            observations.append(dict(sessions=int(length),start=r['start'],end=r['end'],
              strategy_net=r['V62']['net'],strategy_drawdown=r['V62']['dd'],
              benchmark=b,benchmark_net=r[b]['net'],benchmark_drawdown=r[b]['dd']))
    st.dataframe(counts,hide_index=True,width='stretch')
    st.caption('Each horizon requires 60% higher returns and 50% joint wins with no invalid comparisons. Each window resets from cash. Different horizons and same-market baskets overlap.')
    st.download_button('Export comparison periods',pd.DataFrame(observations).to_csv(index=False),
                       f'v62-{name}-{i}-{b}.csv')
    if OUT.exists():
        with st.expander('Sensitivity to the starting date'):
            extra = json.loads(OUT.read_text())
            if extra['report']!=digest(REPORT):
                st.warning('Start dates do not match this study.')
            else:
                st.caption(f"Supplementary check against {LABELS[b]}. Each period covers {p['years']-1} years. Starts are 21 sessions apart. These are overlapping replays at base costs regardless of the scenario selected above.")
                st.dataframe([{'Execution':s,**start_counts(extra['panels'][name],s,b)}
                              for s in ('Open','Close')],hide_index=True,width='stretch')
    with st.expander('Failed checks, inputs and limitations'):
        st.write([k for k,v in run['checks'].items() if not v] or ['All checks passed here'])
        st.dataframe([{'Sector':g,'First':pair[0],'Second':pair[1]} for g,pair in p['sectors'].items()],
                     hide_index=True,width='stretch')
        st.caption('New stock lists with overlapping index, gold and market history. Company survival and restatement bias remain possible. Costs include estimated slippage and volume impact. US fees and Indian gold fees are proxies. No personal taxes or currency conversion. No changes to either paper trial.')
        st.json(p['skipped'])
