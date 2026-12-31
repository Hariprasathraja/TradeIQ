"""Dashboard for historical recovery and a read-only comparison of V7.7 observations."""
import json
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v78 as study, v77_monitor, v70_monitor
from desk.v77_view import watch
from desk.v70_view import observer
from desk.v74_view import guidance


def table(found):
    return pd.DataFrame([dict(ETF=r['symbol'].removesuffix('.NS'),Session=r['date'],
                         Open=r['bar'][0],High=r['bar'][1],Low=r['bar'][2],Close=r['bar'][3],
                         Volume=r['bar'][4],**{'Left boundary':r['left'],'Right boundary':r['right'],
                         'Earliest check':r['available'],'Timing':'Late'}) for r in found])


@st.fragment(run_every='60s')
def live():
    try:
        paper = observer()
        state = v70_monitor.read()
        status,_ = guidance(state,study.v.fw.ist_now(),paper.active())
        rows = v77_monitor.records()
        good,label = v77_monitor.status(rows)
        missing,recovered = study.forward()
        st.markdown('**Forward observation**')
        stats([('V7.7 on time',f'{good} / 21',label,''),
               ('Missing ETF rows',str(len(missing)),f'{len(rows)} dates reviewed',''),
               ('Late recoveries',str(len(recovered)),'Research only',''),
               ('V7.0 paper trial',f"{len(state['curve'])} / 252",status,'')])
        active = paper.active() and watch().active()
        st.caption(('Reviews active' if active else 'Reviews paused')+' · '+watch().message)
        if not rows:
            st.info('The first new observation is due December 29 after 5 PM IST. Keep the dashboard server awake and online.')
        elif missing:
            st.caption('A gap stays unresolved until both surrounding quotes and all required NSE reports agree. Conflicts, long gaps and missing boundaries remain excluded.')
            if recovered:
                st.dataframe(table(recovered),hide_index=True,width='stretch')
            unresolved = set(missing)-{(r['symbol'],r['date']) for r in recovered}
            if unresolved:
                st.warning('Unresolved · '+', '.join(f'{s} {d}' for s,d in sorted(unresolved)))
        else:
            st.caption('No missing ETF rows among the recorded V7.7 dates.')
        st.caption('This comparison reads the original captures. It cannot change a paper fill, pass a failed V7.7 date or authorize a trade.')
    except (ValueError,KeyError,OSError,TypeError,ArithmeticError) as exc:
        st.error(f'Forward checks unavailable. {exc}')


def view():
    st.subheader('V7.8 · ETF price recovery')
    st.caption('Historical data repair · NIFTYBEES and GOLDBEES · Original trading rules preserved')
    try:
        study.plan()
        doc = study.read(study.REPORT)
    except (ValueError,KeyError,OSError) as exc:
        st.error(f'Unable to verify recovery evidence. {exc}')
        return
    sessions,found,cases = doc['sessions'],doc['found'],doc['cases']
    n = len(sessions)
    stats([('Missing bars',f"{sum(r['mirror'] for r in found)} / 4",'Reconstructed and checked',''),
           ('Prior closes',str(sum(r['prior'] for r in sessions)),'December 22 dependencies',''),
           ('Original coverage',f"{sum(r['before']==12 for r in sessions)} / {n}",'Complete sessions in V7.7',''),
           ('After recovery',f"{sum(r['after']==12 for r in sessions)} / {n}",'Historical coverage only','')])
    st.warning('December 22 was the earliest possible confirmation for December 18 and 21. These prices cannot be used for trades on either missing date.')
    live()
    st.markdown('**Recovered daily ETF prices · December 2026**')
    st.caption('Prices in rupees. The earlier and later Yahoo quotes bracket each gap. Two NSE price reports and three NSE traded quantities must agree. MarketScreen publishes a separate copy of NSE data.')
    frame = table(found)
    st.dataframe(frame,hide_index=True,width='stretch')
    st.download_button('Download late ETF rows',frame.to_csv(index=False),'v78-late-rows.csv','text/csv')
    st.markdown('**Withheld quote checks · November 26 to December 9**')
    unique = {(r['symbol'],d) for r in cases for d in r['hidden']}
    total = sum(len(r['hidden']) for r in cases)
    stats([('Cases passed',f"{sum(r['passed'] for r in cases)} / {len(cases)}",'One or two missing days',''),
           ('Price matches',f"{sum(r['matched'] for r in cases)} / {total}",'All four prices',''),
           ('Volume matches',f"{sum(r['volume'] for r in cases)} / {total}",'Exact units',''),
           ('Distinct ETF dates',str(len(unique)),'Overlapping tests','')])
    st.caption('Each case hides Yahoo rows before recovery, then checks the result against those rows. This measures historical data quality. It establishes no trading return.')
    with st.expander('Inspect dates, test cases and sources'):
        st.dataframe(pd.DataFrame(sessions).rename(columns={'before':'V7.7 checks','after':'After recovery','prior':'Prior close restored'}),hide_index=True,width='stretch')
        st.dataframe([{'ETF':r['symbol'],'Hidden dates':', '.join(r['hidden']),'Price matches':r['matched'],
                       'Volume matches':r['volume'],'Passed':r['passed']} for r in cases],hide_index=True,width='stretch')
        st.markdown('[NSE reports](https://www.nseindia.com/all-reports) · '+ ' · '.join(
            f"[{s}]({meta['url']})" for s,meta in doc['reference'].items()))
        st.caption('Study receipt · '+doc['receipt'])
        st.download_button('Download historical evidence',json.dumps(doc,indent=2),'v78-evidence.json','application/json')
