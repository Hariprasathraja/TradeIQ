"""Predeclared follow-up. No substitutions, parameter changes or winner selection."""
import sys
import json
import pandas as pd
from config import EXPANDED
from data.market import ist_now
from data.v4 import Market, SECTORS
from intelligence.cohort import sample
from intelligence.v4_run import STORE, REPORT, LOCK, digest, check, save
from intelligence.v4_study import study

SYMBOLS = dict(INE684F='FSL', INE102D='GODREJCP', INE669C='TECHM', INE050A='BBTC',
               INE752H='CARERATING', INE115A='LICHSGFIN', INE811K='PRESTIGE',
               INE237A='KOTAKBANK', INE800H='OMAXE', INE691A='UCOBANK',
               INE326A='LUPIN', INE049B='WOCKPHARMA')
PLAN = REPORT/'stock-holdout-plan.json'
OUTPUT = REPORT/'stock-holdout.json'


def run(stage):
    check()
    rows, members = sample()
    rows['symbol'] = rows.issuer.map(SYMBOLS)+'.NS'
    sectors = dict(zip(rows.symbol,rows.industry))
    if (rows.symbol.isna().any() or len(sectors)!=12 or set(sectors).intersection([*SECTORS,*EXPANDED])):
        raise ValueError('Unexpected or previously tested symbol.')
    files = {s:STORE/f'holdout-{s}.csv' for s in sectors}
    config = dict(protocol=digest(LOCK),selection=digest(PLAN.parents[1]/'intelligence/cohort.py'),
                  runner=digest(__file__),sample=rows.to_dict('records'),
                  test='2018–2025, same rules and costs, two hashed issuers per sector, no backfills or replacements.')
    if stage=='lock':
        if any(f.exists() for f in files.values()):
            raise ValueError('Prices already present.')
        save(PLAN,dict(config,locked=ist_now().isoformat()))
        return
    original = json.loads(PLAN.read_text(encoding='utf8'))
    original.pop('locked')
    if original!=config:
        raise ValueError('Stock holdout changed.')
    if stage=='fetch':
        import yfinance as yf
        pending = [s for s,f in files.items() if not f.exists()]
        if not pending:
            return
        raw = yf.download(pending,start='2014-01-01',end='2026-01-01',interval='1d',auto_adjust=True,
                          group_by='ticker',threads=4,multi_level_index=True,progress=False,timeout=30)
        for s in pending:
            df = raw[s][['Open','Close','Volume']].dropna(how='all')
            if not df.empty:
                df.index = df.index.tz_localize(None)
                df.to_csv(files[s],mode='x',index_label='Date')
                print(s,len(df))
        return
    flags = pd.DataFrame({row.symbol:members.map(lambda names: row.issuer in names) for row in rows.itertuples()})
    flags.index = pd.to_datetime(flags.index)
    market = Market.fixed({s:pd.read_csv(p,index_col='Date',parse_dates=True) for s,p in files.items()},sectors,flags)
    out = dict(plan=digest(PLAN),prices={s:digest(p) for s,p in files.items()},
               membership_changes=int((market.member[1:]!=market.member[:-1]).sum()),
               results=study(market,2018))
    if not OUTPUT.exists():
        save(OUTPUT,out)
    if json.loads(OUTPUT.read_text(encoding='utf8'))!=out:
        raise ValueError('Stock holdout differs from the saved run.')
    print('Verified',digest(OUTPUT),'membership changes',out['membership_changes'])
    for s,m in out['results']['blocks'][0]['metrics'].items():
        d = out['results']['decisions'].get(s,{})
        print(s,round(m['net'],2),round(m['stress'],2),round(m['drawdown'],2),d.get('wins'),d.get('passed'))


if __name__=='__main__':
    run(sys.argv[1])
