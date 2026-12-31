"""Daily and five-minute price panels. All daily indicators use the full input history."""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from dashboard.ui import YAHOO, money, tone
from data.market import intraday, ist_now, cutoff

UP, DOWN, FAST, SLOW = '#34d7ad', '#ff7183', '#77a8ff', '#ecb669'
SPANS = {'1M': 1, '3M': 3, '6M': 6, '1Y': 12, 'All': None}


@st.cache_data(ttl=60, show_spinner=False)
def five_minutes(symbol):
    return intraday(symbol)


def candle(x, span='3M', line=False, rsi=False):
    intraday_view = span == '1D'
    if SPANS.get(span):
        x = x.loc[x.index > x.index[-1] - pd.DateOffset(months=SPANS[span])]
    labels = x.index.strftime('%H:%M' if intraday_view else '%d %b %Y').tolist()
    # A sequential x axis removes weekends and exchange holidays without imputing bars.
    axis = list(range(len(x)))
    green = x.Close.iloc[-1] >= x.Close.iloc[0]
    color = UP if green else DOWN
    fig = make_subplots(rows=3 if rsi else 2, cols=1, shared_xaxes=True,
                        row_heights=[.64,.16,.20] if rsi else [.81,.19], vertical_spacing=.045)
    if line:
        fig.add_trace(go.Scatter(x=axis, y=x.Close, mode='lines', line=dict(color=color, width=2),
                                 name='Close', customdata=labels,
                                 hovertemplate='%{customdata} · ₹%{y:,.2f}<extra></extra>'), 1, 1)
    else:
        fig.add_trace(go.Candlestick(x=axis, open=x.Open, high=x.High, low=x.Low, close=x.Close,
            increasing=dict(line=dict(color=UP, width=1), fillcolor=UP),
            decreasing=dict(line=dict(color=DOWN, width=1), fillcolor=DOWN),
            text=[f'{stamp}<br>O {o:,.2f}   H {h:,.2f}<br>L {l:,.2f}   C {c:,.2f}'
                  for stamp,o,h,l,c in zip(labels,x.Open,x.High,x.Low,x.Close)],
            hoverinfo='text', name='Price', whiskerwidth=0), 1, 1)
    if not intraday_view:
        for name, c in [('EMA20', FAST), ('EMA50', SLOW)]:
            fig.add_trace(go.Scatter(x=axis, y=x[name], name=name, mode='lines',
                                     line=dict(color=c,width=1.55), hoverinfo='skip'), 1, 1)
    fig.add_trace(go.Bar(x=axis, y=x.Volume, marker_color=[UP if a >= b else DOWN for a,b in zip(x.Close,x.Open)],
                         opacity=.58, name='Volume', customdata=labels,
                         hovertemplate='%{customdata} · %{y:,}<extra>Volume</extra>'), 2, 1)
    last = float(x.Close.iloc[-1])
    color = UP if last >= x.Open.iloc[-1] else DOWN
    fig.add_hline(y=last, line=dict(width=1,dash='dot',color=color), row=1, col=1)
    fig.add_annotation(x=1, xref='x domain', xanchor='right', y=last, yref='y', text=f'{last:,.2f}',
                       showarrow=False, bgcolor=color, borderpad=3, font=dict(color='#07141a',size=11))
    if rsi:
        fig.add_trace(go.Scatter(x=axis,y=x.RSI,mode='lines',name='RSI',line=dict(color='#b495fa',width=1.5)),3,1)
        for level in (30,70):
            fig.add_hline(y=level,line_dash='dot',line_color='#685998',row=3,col=1)
        fig.update_yaxes(range=[0,100],tickvals=[30,70],row=3,col=1)
    ticks = axis[::max(1, (len(x)+5)//6)]
    fig.update_xaxes(type='linear', tickvals=ticks, ticktext=[labels[i] if intraday_view else
                     x.index[i].strftime('%b %y' if len(x)>200 else '%d %b') for i in ticks],
                     showgrid=False, rangeslider_visible=False, zeroline=False, showspikes=True,
                     spikecolor='#67829a', spikethickness=1, spikemode='across', range=[-1,len(x)*1.13])
    fig.update_yaxes(side='right',gridcolor='#213043',zeroline=False,nticks=6,fixedrange=True)
    fig.update_yaxes(tickformat=',.2f',row=1,col=1)
    if line:
        low, high = x.Close.min(), x.Close.max()
        if not intraday_view:
            low, high = min(low,x.EMA20.min(),x.EMA50.min()), max(high,x.EMA20.max(),x.EMA50.max())
        pad = max((high-low)*.08, .01)
        fig.update_yaxes(range=[low-pad,high+pad],row=1,col=1)
    fig.update_yaxes(nticks=3,tickformat='.2s',row=2,col=1)
    fig.update_layout(template='none',height=428 if rsi else 324,showlegend=False,
                      font=dict(color='#90a5bd',size=11),margin=dict(l=2,r=67,t=10,b=24),
                      paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
                      hovermode='x',hoverlabel=dict(bgcolor='#20324a',font_color='#eff5ff'))
    st.plotly_chart(fig, theme=None, width='stretch', config={'displayModeBar':False,'scrollZoom':False})


def price_panel(x, symbol, source):
    if source == YAHOO and st.session_state.get('span') == '1D':
        updating_panel(x, symbol, cutoff())
    else:
        draw_panel(x, symbol, source)


@st.fragment(run_every=60)
def updating_panel(x, symbol, loaded_cutoff):
    # A scope change must rebuild the whole page, including the daily signals.
    if cutoff() != loaded_cutoff or st.session_state.get('span') != '1D':
        st.rerun()
    draw_panel(x,symbol,YAHOO)


def draw_panel(x, symbol, source):
    spans = (['1D'] if source == YAHOO else []) + list(SPANS)
    intraday_view = st.session_state.get('span') == '1D' and source == YAHOO
    f = x
    error = None
    if intraday_view:
        try:
            f = five_minutes(symbol)
        except Exception as exc:
            error = str(exc)
    latest = f.iloc[-1]
    reference = f.Open.iloc[0] if intraday_view else f.Close.iloc[-2]
    move = latest.Close - reference
    exchange = 'NSE' if symbol.endswith('.NS') else 'BSE'
    label = f'{f.index[-1]:%d %b %Y}'
    if intraday_view:
        label += f' · {f.index[-1]:%H:%M} IST · 5m bar start · vs open'
    else:
        label += ' · Daily'
    if not error:
        st.html(f'<div class="split"><div class="quote"><b>{symbol.rsplit(".",1)[0]}</b>'
                f'<span class="badge">{exchange}</span><strong>{money(latest.Close)}</strong>'
                f'<span class="delta {tone(move)}">{move:+,.2f} ({move/reference:+.2%})</span></div>'
                f'<span class="subtle">{label}</span></div>')
    with st.container(horizontal=True, vertical_alignment='center'):
        span = st.segmented_control('Chart range',spans,default='3M',required=True,key='span',label_visibility='collapsed')
        view = st.segmented_control('Style',['Candles','Line'],default='Candles',required=True,
                                    label_visibility='collapsed',key='chart_style')
        rsi = st.toggle('RSI',key='show_rsi',disabled=span=='1D')
    if (span == '1D') != intraday_view:
        st.rerun()
    if error:
        st.warning('Five-minute chart unavailable. Choose a daily range. ' + error)
        return
    daily = '' if span == '1D' else (
        f'<span style="color:{FAST}">━ EMA 20 &nbsp;{latest.EMA20:,.2f}</span>'
        f'<span style="color:{SLOW}">━ EMA 50 &nbsp;{latest.EMA50:,.2f}</span>')
    st.html(f'<div class="ohlc"><span>O <b>{latest.Open:,.2f}</b></span><span>H <b>{latest.High:,.2f}</b></span>'
            f'<span>L <b>{latest.Low:,.2f}</b></span><span>Vol <b>{latest.Volume/1e6:.2f}M</b></span>{daily}</div>')
    candle(f,span,view=='Line',rsi and span!='1D')
    if span == '1D':
        age = int((ist_now() - f.index[-1]).total_seconds() // 60) - 5
        st.caption(f'Last bar ended {age:,} min ago · Checks every minute. Delayed, unadjusted prices. Analysis below uses the daily close.')
