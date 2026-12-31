import hashlib, json, re
from dataclasses import asdict
import pandas as pd
import streamlit as st
from config import WATCHLIST, ROOT, EXPANDED
from data.market import historical_many,demo_data
from intelligence.lab import experiment


def page(cfg,source,uploaded=None):
    st.subheader('Strategy intelligence lab')
    st.caption('Trend pullback and Momentum · Rolling training and test windows with a cash alternative. Each fold starts flat. Open Trading assistant for the V4 portfolio comparisons.')
    if source=='Offline demo': st.warning('Synthetic data only. Use Yahoo historical for market research.')
    elif uploaded: st.caption(f'Imported daily history · {uploaded[0]}')
    else: st.info('Five years of Yahoo adjusted data. Weekday cutoff 17:00 IST. Current-stock selection can cause survivorship bias.')
    if source == 'Yahoo historical':
        latest = max((ROOT/'reports').glob('strategy-lab-*.md'),default=None)
        if latest:
            with st.expander('Saved starter watchlist report · '+latest.stem[13:23]):
                st.caption('Check the report version. Reports from V3.1 used the original return-only ranking.')
                st.markdown(latest.read_text(encoding='utf-8'))
                if latest.with_suffix('.json').exists():
                    st.download_button('Download saved results',latest.with_suffix('.json').read_bytes(),
                                       latest.with_suffix('.json').name,'application/json')
    if uploaded:
        raw=uploaded[0]
    else:
        preset=st.selectbox('Lab universe',['10-stock starter','25-stock example','Custom (up to 50)'])
        default=','.join(EXPANDED if preset=='25-stock example' else WATCHLIST)
        raw=st.text_area('NSE tickers',default,key='lab_universe_'+preset)
    a,b,c=st.columns(3)
    train=a.selectbox('Training candles',[252,378,504]); test=b.selectbox('Test candles',[126,63,252]); minimum=c.number_input('Minimum closed trades per qualifying window',1,20,3)
    optimize=st.checkbox('Also compare fixed alternative stop/target (1.5 ATR, 2.5R)',False)
    uploaded_id = hashlib.sha256(uploaded[1].to_csv().encode()).hexdigest() if uploaded else None
    st.caption('Training candidates must qualify at normal and doubled costs (each input capped at 100 bps). Ranking discounts the lower return for drawdown and small samples. Nonpositive scores stay in cash. Repeated tuning on the same holdout weakens the test.')
    if st.button('Run strategy lab',type='primary'):
        syms=list(dict.fromkeys(s.strip().upper() for s in raw.split(',') if s.strip()))
        if not uploaded and (not 1<=len(syms)<=50 or any(not re.fullmatch(r'[A-Z0-9&.\-]{1,24}\.NS',s) for s in syms)): st.error('Enter 1–50 NSE tickers.'); return
        results={}; errors={}; progress=st.progress(0); status=st.empty()
        frames = {}
        if source == 'Yahoo historical':
            status.write('Fetching five years of daily history…')
            try:
                frames, errors = historical_many(syms,'5y')
            except Exception as exc:
                st.error(f'Yahoo unavailable. {exc}')
                return
        for i,sym in enumerate(syms,1):
            status.write(f'Analyzing {i}/{len(syms)}: {sym}')
            try:
                if sym not in errors:
                    frame=uploaded[1] if uploaded else (demo_data(sym,days=1250) if source=='Offline demo' else frames[sym])
                    results[sym]=experiment(frame,cfg,train,test,int(minimum),optimize)
            except Exception as e: errors[sym]=str(e)
            progress.progress(i/len(syms))
        status.write('Experiment complete.'); st.session_state['lab_report']={'source':source,'universe':raw,'uploaded_id':uploaded_id,'settings':asdict(cfg),'train':train,'test':test,'minimum':minimum,'optimize':optimize,'results':results,'errors':errors}
    report=st.session_state.get('lab_report')
    if not report: return
    if report['source'] != source or report['universe'] != raw or report.get('uploaded_id') != uploaded_id:
        return
    if report['settings'] != asdict(cfg) or (train,test,minimum,optimize) != tuple(report[k] for k in ('train','test','minimum','optimize')):
        st.warning('Settings changed. Run the lab again to update the comparison.')
        return
    st.caption(f"Saved run: {report['source']} · training {report['train']} bars · test {report['test']} bars. Sidebar changes do not alter saved results.")
    rows=[]; details=[]; wf=[]
    for sym,r in report['results'].items():
        h=r['holdout']; rows.append(dict(symbol=sym,through=h['end'],regime=r['regime'],selected=h['strategy'],holdout_pct=h['return_pct'],buy_hold_pct=h['buy_hold_pct'],holdout_trades=h['closed_trades'],holdout_profit_factor=h['profit_factor'],research_gate='PASS (research only)' if r['research_gate'] else 'ABSTAIN'))
        rows[-1].update(stress_pct=h['stress_pct'],reasons=' · '.join(r['failed_checks']))
        details.extend(dict(symbol=sym,**m) for m in r['diagnostics']); wf.extend(dict(symbol=sym,**m) for m in r['selected'])
    if report['errors']: st.warning('Some symbols could not be evaluated.'); st.json(report['errors'])
    if rows:
        passed = sum(r['research_gate'] for r in report['results'].values())
        st.subheader(f'Final holdout · {passed} of {len(rows)} passed the research gate')
        st.dataframe(pd.DataFrame(rows),hide_index=True,column_order=['symbol','research_gate','selected','through','holdout_pct','stress_pct','buy_hold_pct','holdout_trades','holdout_profit_factor','regime','reasons'])
        st.caption('PASS is not proof of an edge. ABSTAIN means insufficient evidence under these illustrative criteria. Worker still uses an explicitly selected fixed strategy; no automatic deployment.')
    if details:
        df=pd.DataFrame(details); summary=df.groupby(['strategy','stop_atr','reward_risk'],as_index=False).agg(windows=('return_pct','size'),mean_return_pct=('return_pct','mean'),mean_buy_hold_pct=('buy_hold_pct','mean'),closed_trades=('closed_trades','sum'),mean_drawdown_pct=('max_drawdown_pct','mean'))
        st.subheader('Strategy leaderboard (earlier test folds only)'); st.dataframe(summary.sort_values('mean_return_pct',ascending=False),hide_index=True)
        st.caption('Equal-weight mean of independent symbol/window experiments, not an investable portfolio return.')
        st.download_button('Export diagnostic folds CSV',df.to_csv(index=False),'strategy-folds.csv','text/csv')
    if wf:
        st.subheader('Chronological strategy selection'); st.dataframe(pd.DataFrame(wf),hide_index=True)
        st.download_button('Export selected folds CSV',pd.DataFrame(wf).to_csv(index=False),'selected-folds.csv','text/csv')
    st.download_button('Export complete experiment JSON',json.dumps(report,indent=2,allow_nan=False,default=str),'strategy-lab.json','application/json')
