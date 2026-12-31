"""Interactive cost scenarios and locally grounded model reviews."""
from dataclasses import asdict
import requests
import streamlit as st
from autonomous.evidence import normalize_context
from config import DEFAULT_MODEL
from dashboard.ui import YAHOO, checks, stats, money, tone
from dashboard.overview import patterns
from data.market import research_context
from database.store import Journal
from intelligence.research import reference_review
from risk.manager import scenario


def planner(x, symbol, source, strategy, signal, cfg, blocked):
    if blocked:
        st.warning('Sizing is paused for saved or delayed daily history. Refresh the feed before planning.')
        return
    latest = x.iloc[-1]
    st.caption('Model a hypothetical opening price. Risk, stop distance, reward multiple, slippage and fees are editable under Risk & costs.')
    a,b = st.columns(2)
    cash = a.number_input('Available cash (₹)',1.,100_000_000.,float(cfg.capital),1000.)
    opening = b.number_input('Assumed opening price (₹)',.01,100_000_000.,max(.01,round(float(latest.Close),2)),.05,
                             key=f'price_{source}_{symbol}_{latest.name.date()}_{latest.Close}')
    p = scenario(cash,opening,float(latest.ATR),cfg)
    if signal['signal'] != 'LONG CANDIDATE':
        st.warning('Entry rules failed. The figures below are a what-if calculation only.')
    if abs(opening-latest.Close)>latest.ATR:
        st.warning('Opening gap exceeds one ATR. The paper portfolio would skip this entry.')
    if not p:
        st.info('No whole-share size fits the risk, price and allocation limits.')
    else:
        budget = cash*cfg.risk_fraction
        stats([('Shares',str(p['qty']),f'Fill at {money(p["entry"])}',''),
               ('Cash required',money(p['cost']),f'{p["cost"]/cash:.1%} of available cash',''),
               ('Budget', money(budget), f'{cfg.risk_fraction:.2%} per trade',''),
               ('Net reward / risk',f'{p["net_rr"]:.2f}×',f'Gross {cfg.reward_risk:.1f}×','')])
        stats([('Stop',money(p['stop']),f'Loss ≈ {money(p["loss"])}','down'),
               ('Break-even exit',money(p['break_even']),'Before exit slippage',''),
               ('Target',money(p['target']),f'P&L ≈ {money(p["profit"])}',tone(p['profit'])),
               ('Gap stress loss', money(p['gap_loss']), 'Open 5% below stop','down')])
        st.caption(f'ATR (14) {money(latest.ATR)} · {cfg.stop_atr:g} ATR stop · {cfg.fee_bps:g} bps fees and {cfg.slippage_bps:g} bps slippage each side. Actual losses may exceed the stress scenario.')
        if p['profit'] <= 0:
            st.error('The target does not cover estimated costs.')
        thesis = st.text_input('Thesis and invalidation conditions',max_chars=500)
        if st.button('Save scenario to research history',type='primary'):
            Journal().record('scenario',symbol,dict(source=source,day=str(latest.name.date()),strategy=strategy,
                             signal=signal,settings=asdict(cfg),cash=cash,opening=opening,scenario=p,notes=thesis))
            st.success('Saved in Trade journal → Research history.')
    with st.container(border=True):
        checks(signal,strategy)


def research(x,symbol,source,strategy,signal,cfg,signature):
    with st.container(border=True):
        patterns(x,cfg,detailed=True)
    with st.container(border=True):
        checks(signal,strategy)
    st.subheader('Evidence review')
    st.caption('Optional Ollama review. The model selects references from the data below. It cannot change strategy rules or submit trades.')
    try:
        reply = requests.get('http://127.0.0.1:11434/api/tags',timeout=1)
        reply.raise_for_status()
        models = [r['name'] for r in reply.json()['models']]
    except (requests.RequestException,ValueError,KeyError,TypeError):
        models = []
    if not models:
        st.info('Open Ollama with a local model installed to use the evidence reviewer. The pattern study above runs independently.')
    model = st.selectbox('Local model',models or [DEFAULT_MODEL],
                         index=models.index(DEFAULT_MODEL) if DEFAULT_MODEL in models else 0)
    include = st.checkbox('Include current Yahoo fundamentals and headlines',disabled=source!=YAHOO) and source==YAHOO
    key = (signature,model,include,strategy)
    if st.button('Generate local AI review',type='primary',disabled=not models):
        st.session_state.pop('review',None)
        try:
            with st.spinner('Checking evidence with Ollama…'):
                context = normalize_context(research_context(symbol)) if include else {}
                latest = x.iloc[-1]
                technical = dict(source=source,as_of=str(latest.name.date()),strategy=strategy,
                                 close=float(latest.Close),rsi=float(latest.RSI),atr=float(latest.ATR),rule_result=signal)
                result = reference_review(model,symbol,technical,context)
                st.session_state.review = (key,result,context)
                Journal().record('AI review',symbol,dict(technical=technical,context=context,model=model,review=result))
        except Exception as exc:
            st.error(f'Review unavailable. {exc}')
    saved = st.session_state.get('review')
    if saved and saved[0]==key:
        for label,value in saved[1].items():
            st.markdown('**'+label.replace('_',' ').title()+'**')
            st.text(value)
        with st.expander('Provider snapshot'):
            st.json(saved[2])
