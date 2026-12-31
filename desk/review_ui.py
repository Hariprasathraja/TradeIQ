"""Read-only diagnostics. Historical evidence never changes the active book."""
import json
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dashboard.ui import money, stats, tone
from desk.view import plot


def assessment(data):
    st.subheader('Where V5 loses ground')
    st.caption('Archived research · ₹100,000 starting cash · Same stocks and dates reused · Paper rules unchanged')
    a,b = st.columns(2)
    label = a.selectbox('Stock basket',list(data['groups']),index=1,key='review_stocks')
    group = data['groups'][label]
    n = b.selectbox('Sessions',[r['sessions'] for r in group['periods']],index=2,key='review_period')
    r = next(x for x in group['periods'] if x['sessions']==n)
    m,t = r['desk'],r['trend']
    days = m['trend_days']
    st.caption(f"{r['start']} to {r['end']} · V5 compared with equal-budget buy and hold")
    stats([('V5 net',f"{m['net']:+.2f}%",f"Passive {m['passive']:+.2f}%",tone(m['net'])),
           ('Avg invested',f"{m['exposure']:.2f}%",'At daily closes',''),
           ('Max drawdown',f"{m['drawdown']:.2f}%",f"Passive {m['passive_dd']:.2f}%",''),
           ('Completed trades',str(m['closed']),f"{money(m['costs'])} costs",'')])
    st.write(f"V5 held shares at the close on **{m['trend_invested']} of {days}** sessions that began in its Trend regime. Low exposure limits both losses and gains.")
    st.write(f"Before modeled costs, the completed trades made **{money(m['gross_pnl'])}**. After costs, the result was **{money(m['realized'])}**.")
    if m['closed']:
        st.caption(f"Mean net per trade {money(m['realized']/m['closed'])} · Profitable trades {m['win_pct']:.1f}% · Time exits {m['exits'].get('Time exit',0)} · Stop exits {m['exits'].get('Stop',0)}")
    st.markdown('**Where candidates dropped out**')
    other = m['qualified']-m['cost_reject']-m['reserved']
    st.write(f"Of {m['qualified']:,} stock observations passing the signal checks, the cost filter rejected {m['cost_reject']:,}. Other constraints or existing holdings accounted for {other:,}.")
    st.write(f"{m['reserved']} reservations → {m['skipped']} skipped at the open → {m['closed']} completed trades.")
    st.caption('A stock can appear on multiple days. An observation is a stock on one session. The final liquidation day has no new signals.')

    st.subheader('Does more participation help?')
    st.write('The experiment adds an estimate of broad market growth to the cost check in the Trend regime. Stock rankings, risk limits, opening rules and exits stay fixed.')
    rows=[]
    for name,x in [('V5',m),('Trend test',t),('Cost filter off',r['no_gate'])]:
        rows.append({'Version':name,'Net %':x['net'],'Max DD %':x['drawdown'],'Trades':x['closed'],
                     'Costs ₹':x['costs'],'Before costs ₹':x['realized']+x['costs']})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    st.caption(f"Trend test exposure {t['exposure']:.2f}% · At double costs, V5 {r['desk_stress']['net']:+.2f}%, trend test {r['trend_stress']['net']:+.2f}%, passive {r['trend_stress']['passive']:+.2f}%.")
    if t['net']<=m['net']:
        st.warning(f"Trend test trailed V5 by {m['net']-t['net']:.2f} percentage points. It stays out of the paper account.")
    else:
        st.info('An improvement in this sample needs fresh forward validation.')

    st.subheader('Five separate 252-session periods')
    blocks=group['windows']
    hits=sum(w['desk']['excess']>0 for w in blocks)
    wins=sum(w['trend']['excess']>0 for w in blocks)
    st.caption(f"V5 beat passive in {hits} of 5 periods. The trend test beat it in {wins} of 5. Each period starts with fresh cash. These periods cover the full 1,260 sessions regardless of the selection above.")
    fig = go.Figure()
    for title,src,field,color in [('V5','desk','net','#37dcb0'),('Trend test','trend','net','#edb165'),('Passive','desk','passive','#92a9cf')]:
        fig.add_bar(x=[w['end'] for w in blocks],y=[w[src][field] for w in blocks],name=title,
                    marker_color=color,hovertemplate='%{y:+.2f}%<extra>'+title+'</extra>')
    fig.update_xaxes(type='category')
    plot(fig,235)
    st.caption('Net return % by period end · Green V5 · Amber trend test · Blue passive')
    with st.expander('Period results and assumptions'):
        st.dataframe(pd.DataFrame([{'Start':w['start'],'End':w['end'],'V5 %':w['desk']['net'],
                                    'Trend test %':w['trend']['net'],'Passive %':w['desk']['passive']}
                                   for w in blocks]).round(2),hide_index=True)
        st.write('The cost check normally uses predicted ten-session return relative to the basket. The experiment adds the lower of the trailing 63- and 126-session basket growth rates, compounded over ten sessions, only when both rates are positive and the regime is Trend. It still requires positive predicted relative performance.')
        st.write('The row with the filter off removes only the forecast threshold. All simulations pay modeled costs. Before-cost P&L adds those charges back to the same fills. The baskets contain surviving stocks. These comparisons reuse known history and cannot establish future profitability.')
    st.download_button('Download research results',json.dumps(data,indent=2),'decision-review.json')
