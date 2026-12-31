"""Ex ante local protocol and non-overwriting replay command."""
import json
import sys
import pandas as pd
from config import ROOT, EXPANDED
from data.market import ist_now
from data.v4 import Market, SECTORS
from intelligence.stock_holdout import SYMBOLS
from intelligence.v4_run import REPORT, STORE, LOCK, digest, check, save
from intelligence.hybrid import BASKETS, compare

PLAN = REPORT/'ridge-blend-plan.json'
RESULT = REPORT/'ridge-blend.json'
FILES = {s:STORE/f'blend-{s}.csv' for group in BASKETS.values() for s in group}


def plan():
    check()
    return dict(parent=digest(LOCK),hashes={n:digest(ROOT/n) for n in
                ('strategies/hybrid.py','intelligence/hybrid.py','intelligence/hybrid_run.py')},
                baskets=BASKETS, training='Since 2012-01-01, only earlier completed labels, up to five trailing years',
                test='2016-01-01 through 2026-12-14, five 2-year resets plus 2026 partial reset',
                selection='Fixed hand-selected surviving stocks, two per sector per basket, new tickers on familiar dates',
                source='Yahoo adjusted daily open and close, positive volume on all names, no replacements',
                costs='V4 delivery costs plus 5 bps one-way slippage, rerun both sides at double costs',
                rule='Pass all checks in both baskets, including drawdown below Ridge, positive conservative bootstrap bound, profitable and ahead of passive in every period at both cost levels.')


def run(action):
    expected = plan()
    if action=='lock':
        old = {*EXPANDED,*SECTORS,*(s+'.NS' for s in SYMBOLS.values())}
        if len(FILES)!=32 or old.intersection(FILES) or any(p.exists() for p in FILES.values()):
            raise ValueError('Price histories already used.')
        save(PLAN,dict(expected,locked_ist=ist_now().isoformat()))
        print('Locked',digest(PLAN))
        return
    frozen = json.loads(PLAN.read_text(encoding='utf8'))
    frozen.pop('locked_ist')
    if frozen!=expected:
        raise ValueError('Protocol changed.')
    if action=='fetch':
        import yfinance as yf
        for group in BASKETS.values():
            names = [s for s in group if not FILES[s].exists()]
            if not names:
                continue
            raw = yf.download(names,start='2012-01-01',end='2026-12-15',interval='1d',auto_adjust=True,
                              progress=False,threads=4,group_by='ticker',multi_level_index=True,timeout=30)
            for s in names:
                df = raw[s][['Open','Close','Volume']].dropna(how='all')
                if not df.empty:
                    df.index = df.index.tz_localize(None)
                    df.to_csv(FILES[s],mode='x',index_label='Date')
                    print(s,len(df),int((df.Volume<=0).sum()))
        return
    if action!='verify':
        raise ValueError('Use lock, fetch or verify.')
    report = dict(plan=digest(PLAN),prices={s:digest(f) for s,f in FILES.items()},runs={})
    if RESULT.exists() and json.loads(RESULT.read_text(encoding='utf8'))['prices']!=report['prices']:
        raise ValueError('Snapshot changed.')
    for key,group in BASKETS.items():
        frames = {s:pd.read_csv(FILES[s],index_col='Date',parse_dates=True) for s in group}
        m = Market.fixed(frames,group)
        if m.dates.max()>=pd.Timestamp('2026-12-15'):
            raise ValueError('History crossed the holdout boundary.')
        report['runs'][key] = compare(m)
    report['passed'] = all(r['passed'] for r in report['runs'].values())
    if not RESULT.exists():
        save(RESULT,report)
    if json.loads(RESULT.read_text(encoding='utf8'))!=report:
        raise ValueError('Reproduction differs from stored values.')
    print('Verified',digest(RESULT))
    for key,r in report['runs'].items():
        print(key,r['wins'],r['skipped'],r['checks'])
        for rule,m in r['blocks'][0]['metrics'].items():
            print(rule,*[round(m[k],2) for k in ('net','annual','drawdown','stress','costs','exposure')])


if __name__=='__main__':
    run(sys.argv[1])
