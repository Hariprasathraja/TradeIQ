"""Live paper validation and original predictions, separate from backtests."""
import json

import pandas as pd
import streamlit as st

from dashboard.ui import stats,money,tone
from desk.forward_evidence import report


def view(book,monitor):
    st.subheader('Forward validation')
    if not book:
        st.info('There is no trial yet. Use Paper account to record the first completed close.')
        return
    try:
        result=report(book)
    except (ValueError,KeyError) as exc:
        st.error(f'Journal verification failed. Review the original history before using it. {exc}')
        return
    n=result['sessions']
    rules=book['trial']['protocol']
    horizon=rules['checkpoints'][-1]
    state='Auto review on' if monitor.active() else 'Auto review off'
    st.html(f'<div class="v4banner"><div><strong>{result["verdict"]}</strong>'
            f'<div>First close {book["opened"][:10]} · Last close {book["last"]} · {len(book["observations"])} recorded</div></div>'
            f'<span class="badge caution">{state}</span></div>')
    st.progress(min(1,n/horizon),text=f'{n} of {horizon} follow-up sessions · {result["missed"]} missed reviews')
    if result['missed']:
        st.warning('Some sessions were marked without a recorded review. Missing decisions are never recreated.')
    if book['halted'] or book['sat']['halted']:
        st.warning('A drawdown halt has triggered. The trial continues tracking cash and the benchmarks.')
    stats([('Costs paid',money(result['fees']),'Simulated fills',''),
           ('Stock exits',str(result['exits']),f"{rules['min_exits']} needed for review",''),
           ('Cash only',str(result['cash_days']),'Sessions at close',''),
           ('After halt',str(result['after_halt']),'Sessions since halt','')])
    if not n:
        st.info('First close recorded. No fills or returns yet. The next completed session supplies the opening prices for eligible reservations and benchmarks.')
    else:
        p=result['performance']
        stats([('V5.2 net',f"{p['total']:+.2f}%",'After estimated sales',tone(p['total'])),
               ('AI contribution',f"{p['ai_pp']:+.2f} pp",'vs same core + cash',tone(p['ai_pp'])),
               ('vs ETF',f"{p['etf_pp']:+.2f} pp",'Buy and hold',tone(p['etf_pp'])),
               ('vs stocks',f"{p['stocks_pp']:+.2f} pp",'32 starting budgets',tone(p['stocks_pp']))])
        st.caption(f"Average invested {result['exposure']:.2f}% · Maximum marked drawdown {result['drawdown']:.2f}% · pp means percentage points. All return comparisons use starting capital.")
        points=[x['liquidation'] for x in book['observations'] if x['liquidation']]
        df=pd.DataFrame(points).set_index('date')[['total','core_cash','passive','basket']]
        df.columns=['V5.2','Core + cash','ETF','Stocks']
        st.line_chart(100*(df/book['limits']['capital']-1))
        st.caption('Cumulative returns after hypothetical exit costs at recorded closes. Core + cash keeps identical ETF trades and replaces the stock sleeve with idle cash.')
    st.markdown('**Review schedule**')
    table=[]
    for row in result['checkpoints']:
        a=row['metrics'] or {}
        table.append({'Session':row['session'],'Status':row['status'],'Date':row['date'],
                      'V5.2 %':a.get('total'),'ETF %':a.get('passive'),'Stocks %':a.get('basket'),'AI pp':a.get('ai_pp')})
    st.dataframe(pd.DataFrame(table).round(2),hide_index=True)
    st.markdown(f"**63-session periods ahead of ETF · {result['etf_wins']} of {len(result['blocks'])} measured**")
    if result['blocks']:
        st.dataframe(pd.DataFrame(result['blocks']).rename(columns={'first':'From','last':'Through','total':'V5.2 %','passive':'ETF %','basket':'Stocks %','core_cash':'Core + cash %','beat_etf':'Beat ETF'}).round(2),hide_index=True)
    st.caption('Four consecutive periods use net values at each boundary without resetting the portfolio. A period needs both boundary values.')
    st.caption(rules['criteria']+' A single successful trial cannot establish reliable future returns.')
    st.markdown('**Stock ranking accuracy**')
    if result['rankings']:
        st.dataframe(pd.DataFrame(result['rankings']).rename(columns={'top':'Top 8 %','basket':'All 32 %','mae':'Mean absolute error pp','spread':'Difference pp'}).round(2),hide_index=True)
    else:
        st.caption(f"No completed forecast window. The first ranking needs {rules['forecast_horizon']} subsequent sessions.")
    st.caption('Each group starts at the following open. The top eight are compared with all 32 after 42 sessions using equal weights. These gross forecast checks exclude trading costs and are separate from portfolio returns.')
    with st.expander('Recorded decisions and stock forecasts'):
        dates={x['date']:x for x in book['observations']}
        day=st.selectbox('Recorded close',list(reversed(dates)),key='validation_day')
        item=dates[day]
        st.caption(f"{item['timestamp'][:19]} IST · ETF {money(item['core_close'])} · {item['mode']} · {item['regime']} stock regime")
        st.write(f"Core change reserved · {'Yes' if item['order'] else 'No'} · Stock reservations {len(item['stocks'])}")
        table=pd.DataFrame([{'Rank':x['rank'],'Stock':x['symbol'],'Close ₹':x['price'],
                            '42d forecast %':100*x['forecast'],'Relative pp':100*x['relative'],
                            'Signal checks':'Pass' if all(x['checks'].values()) else 'Wait'} for x in item['ranks']])
        st.dataframe(table.round(2),hide_index=True)
        st.caption('Signal checks are evaluated before the weekly entry, risk and cost checks. These ranks were saved at the original review.')
        st.code(item['receipt'])
    st.caption('The local receipt chain verifies recorded decisions against the saved trial. It does not independently certify timestamps or market prices. No live orders can be sent.')
    st.download_button('Download forward evidence',json.dumps(dict(book=book,summary=result),indent=2,allow_nan=False),'v52-forward.json')
