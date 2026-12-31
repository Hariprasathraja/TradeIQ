"""Read-only year-end decision report. Does not own any review threads."""
import json
from hashlib import sha256
import pandas as pd
import streamlit as st

from desk import year_end_history as history, v70_monitor as paper
from desk.year_end_history import e, trial

END = '2026-12-31'
DAYS = [d for d in trial.DAYS if d<=END]
PIN = '463c7db68592fa40fd01bdb66122ecd5c0d3064fedb28d313db46bf3f07ac1bb'
DECISION = 'Paper only. Consistent outperformance has not been demonstrated.'


def historical(plan):
    raw = history.FILE.read_bytes()
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError('Historical report changed.')
    doc = json.loads(raw)
    if doc['plan']!=plan:
        raise ValueError('Historical strategy differs from the locked trial.')
    return doc['periods']


def summarize(periods):
    counts = dict(total=len(periods),valid=0,profit=0,ahead=0,safer=0,joint=0,final=0,all_checks=0)
    for p in periods:
        last = p['checks'][-1]
        cases = [last['costs'][m] for m in e.MODES]
        if not all(c['valid'] for c in cases):
            continue
        counts['valid'] += 1
        for key in ('profit','ahead','safer'):
            counts[key] += int(all(c[key] for c in cases))
        counts['joint'] += int(all(c['profit'] and c['ahead'] and c['safer'] for c in cases))
        counts['final'] += int(last['decision']=='Criteria met')
        counts['all_checks'] += int(p['passed'])
    return counts


def local_date(stamp):
    return str(pd.Timestamp(stamp).tz_convert('Asia/Kolkata').date())


def snapshot(rows,state,now):
    # Never credit a January backfill to the December deadline.
    today = local_date(now)
    cutoff = min(today,END)
    admitted = [r for r in rows if r['day']<=cutoff and local_date(r['stamp'])<=cutoff
                and pd.Timestamp(r['stamp'])<=now]
    if [r['day'] for r in admitted]!=DAYS[:len(admitted)]:
        raise ValueError('Year-end dates are out of order.')
    by_day = {r['day']:r for r in admitted}
    obs = {day:r for r in state['observations'] if local_date(r['timestamp'])<=cutoff
           and pd.Timestamp(r['timestamp'])<=now for day in r['sources'] if day<=cutoff}
    curve = {r['date']:r for r in state['curve'] if r['date'] in obs}
    dates = []
    for day in DAYS:
        if day in by_day and day in obs and by_day[day]['refs']['primary']!=obs[day]['sources'][day]:
            raise ValueError('The two exchange records differ on '+day)
        missing = 'Missed deadline' if today>END else 'Upcoming' if day>today or (
            day==today and now.tz_convert('Asia/Kolkata').hour<17) else 'Pending'
        def status(record):
            return missing if record is None else 'Late' if record['late'] else 'Recorded'
        dates.append({'Date':day,'Purpose':'Initial signal' if day==DAYS[0] else 'Scored session',
                      'V8.1':status(by_day.get(day)),'V7.0':status(curve.get(day))})
    return dict(cutoff=END,decision=DECISION,dates=dates,scored=max(0,len(admitted)-1),
                paper=[dict(day=d,late=r['late'],values=r['values'],reviewed=obs[d]['timestamp'])
                       for d,r in sorted(curve.items())],
                forward=admitted)


def review():
    plan,pin = trial.locked()
    periods = historical(pin)
    rows = trial.read()
    report = snapshot(rows,paper.read(),trial.ist_now())
    # Replay only the observations included in this short report, offline.
    seen = []
    for i,r in enumerate(report['forward']):
        inputs = trial.source.fetch(trial.DATES[i],trial.DIR)
        if trial.entry(plan,pin,seen,pd.Timestamp(r['stamp']),*inputs)!=r:
            raise ValueError('Year-end evidence no longer reproduces.')
        seen.append(r)
    report.update(locked_plan=pin,historical_report=PIN,history=summarize(periods),
                  historical_periods=periods)
    return report


def comparison(periods):
    out = []
    for p in periods:
        last = p['checks'][-1]
        for mode in e.MODES:
            case = last['costs'][mode]
            row = {'Start':p['start'],'End':p['end'],'Costs':mode,
                   'Fills valid':case['valid']}
            for name in e.BOOKS:
                b = case['books'][name]
                row[name] = f"{b['net']:+.2%} / {b['dd']:.2%}"
            row['All checkpoints'] = 'Passed' if p['passed'] else 'Failed'
            out.append(row)
    return out


@st.fragment(run_every='60s')
def panel():
    try:
        report = review()
    except (ValueError,OSError,KeyError,TypeError,IndexError,ArithmeticError) as exc:
        st.warning('December 31 report unavailable. Paper only. '+str(exc))
        return
    h = report['history']
    st.markdown('**December 31 decision · Paper only**')
    st.caption(f"V8.1 has {report['scored']} of 2 possible scored sessions by year end. "
               f"In {h['valid']} valid historical trials, it beat NIFTYBEES with less drawdown in "
               f"{h['joint']} at both cost levels. Consistent outperformance remains unproven.")
    with st.expander('Year-end evidence and report'):
        st.write('The December 29 signal sets the first simulated orders. The next two closes check execution and accounting. The first locked performance checkpoint remains January 28, 2027.')
        st.dataframe(pd.DataFrame(report['dates']),hide_index=True,width='stretch')
        st.caption('Dates refer to V8.1. The separate V7.0 trial started December 28. January backfills cannot count toward this deadline.')
        if report['scored']:
            rows = []
            for mode,books in report['forward'][-1]['values'].items():
                for name,b in books.items():
                    rows.append({'Portfolio':name,'Costs':mode,'Net %':100*b['net'],
                                 'Drawdown %':100*b['dd'],'Paid ₹':b['fees'],
                                 'Exit estimate ₹':b['reserve'],'Fills':b['count']})
            st.dataframe(pd.DataFrame(rows).round(2),hide_index=True,width='stretch')
            st.caption('Initial fill quality can only be assessed after five scored sessions.')
        st.markdown('**Historical stress test · Previously studied data**')
        st.write(f"{h['total']} separate 252-session periods. {h['total']-h['valid']} failed the fill checks. "
                 f"Of the {h['valid']} valid periods, {h['profit']} made money and {h['safer']} had smaller drawdowns than equity at both cost levels. "
                 f"{h['all_checks']} passed all four checkpoints against all three benchmarks.")
        st.caption('Each cell shows net return / maximum drawdown. Both cost models include estimated execution costs and exclude personal taxes. The historical simulation assumes on-time data.')
        st.dataframe(pd.DataFrame(comparison(report['historical_periods'])),hide_index=True,width='stretch')
        st.download_button('Download year-end evidence',json.dumps(report,indent=2,allow_nan=False),
                           'paper-review-2026-12-31.json','application/json',key='year_end_evidence')
