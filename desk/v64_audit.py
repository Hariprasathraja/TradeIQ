"""V6.4 identity audit and deterministic replays. No substitution of original securities."""
import json
import sys
import numpy as np
import pandas as pd
from desk import v64_study as raw
from desk.v64_study import (DIR, ROOT, CYCLES, INDEX, GOLD, EXCHANGE, SETTINGS, COLUMNS,
    digest, exclusive, ist_now, archive, corrected, load, prepare)

NAMES = DIR/'symbolchange.csv'
CURRENT = DIR/'EQUITY_L.csv'
EXTRA = DIR/'renamed.csv.gz'
PLAN, MANIFEST, REPORT, SEAL = [ROOT/'reports'/f'v64-{k}.json'
    for k in ('identity-plan','identity-inputs','audited','audited-receipt')]


def encode(x):
    if isinstance(x,np.integer):
        return int(x)
    raise TypeError(type(x).__name__)


def original():
    # The initial write stopped at a NumPy integer. Verify and preserve that prefix
    # before resuming the exact original JSON serialization.
    full = json.dumps(raw.compute(),allow_nan=False,default=encode).encode()
    if raw.SEAL.exists():
        raise ValueError('Already sealed.')
    if raw.REPORT.exists():
        prefix = raw.REPORT.read_bytes()
        if not full.startswith(prefix):
            raise ValueError('Unexpected partial result.')
        with (DIR/'original-partial.json.part').open('xb') as f:
            f.write(prefix)
        with raw.REPORT.open('ab') as f:
            f.write(full[len(prefix):])
    else:
        with raw.REPORT.open('xb') as f:
            f.write(full)
    if json.loads(raw.REPORT.read_bytes())!=json.loads(full):
        raise ValueError('Incomplete original export.')
    exclusive(raw.SEAL,raw.receipt())


def identity(members,old,changes,current):
    # Require prior presence of both issuer key and historical ticker.
    # A provider alias additionally needs an exact, full 12-character ISIN.
    old_pairs = set(zip(old.SYMBOL,old.ISIN.str[:7]))
    now = set(zip(current.SYMBOL,current['ISIN NUMBER']))
    reject,aliases = {},{}
    for r in members:
        ticker,isin = r['symbol'][:-3],r['isin']
        if (ticker,isin[:7]) not in old_pairs:
            reject[r['symbol']] = 'Prior listing identity unconfirmed'
            continue
        rows = changes[changes['OLD SYMBOL']==ticker]
        match = [v for v in rows['NEW SYMBOL'] if (v,isin) in now and len(isin)==12]
        if len(match)==1:
            aliases[r['symbol']] = match[0]+'.NS'
    return dict(rejected=reject,aliases=aliases)


def protocol():
    raw.read_results()
    current = pd.read_csv(CURRENT)
    current.columns = current.columns.str.strip()
    changes = pd.read_csv(NAMES,encoding='latin1')
    audit = {y:identity(c['members'],archive(int(y)-1,30)[0],changes,current)
             for y,c in raw.locked().items()}
    return dict(code=digest(__file__),raw=digest(raw.SEAL),sources={p.name:digest(p) for p in [NAMES,CURRENT]},
        urls=['https://archives.nseindia.com/content/equities/'+p.name for p in (NAMES,CURRENT)],
        audit=audit,method='Original lists fixed. Require exact historical ticker and first seven ISIN characters at the prior date. Reject discrepancies without adding another name. Use only NSE documented ticker changes with identical full ISIN for missing prices. Original calendar, quality filters and rule checks apply. Reduced panels are descriptive only.')


def fetch():
    import yfinance as yf
    doc = json.loads(PLAN.read_text())
    if protocol()!=doc['protocol']:
        raise ValueError('Identity plan changed.')
    names = sorted({n for item in doc['protocol']['audit'].values() for n in item['aliases'].values()})
    frames = yf.download(names,start='2015-01-01',end='2026-12-16',group_by='ticker',progress=False,
                         auto_adjust=True,threads=3,timeout=18)
    data = {s:frames[s][COLUMNS].dropna(how='all') for s in names if s in frames.columns.levels[0]}
    if any(s not in data or data[s].empty for s in names):
        raise ValueError('Missing alias histories.')
    pd.concat(data,names=['Symbol','Date']).to_csv(EXTRA,compression='gzip',mode='x')
    exclusive(MANIFEST,dict(plan=digest(PLAN),prices=digest(EXTRA),created=ist_now().isoformat()))


def compute():
    plan = json.loads(PLAN.read_text())['protocol']
    manifest = json.loads(MANIFEST.read_text())
    if protocol()!=plan or manifest['prices']!=digest(EXTRA) or manifest['plan']!=digest(PLAN):
        raise ValueError('Identity evidence changed.')
    if raw.hashes()!=json.loads(raw.MANIFEST.read_text())['hashes']:
        raise ValueError('Original evidence changed.')
    resolved = load(EXTRA)
    results = {}
    for y,c in raw.locked().items():
        start,end,source = CYCLES[y]
        data = load(raw.path(y))
        funds = load(source)
        if y=='2016':
            off = pd.read_csv(EXCHANGE,parse_dates=['Date']).set_index(['Symbol','Date'])
            funds,_ = corrected(funds,off)
        data.update({s:funds[s] for s in (INDEX,GOLD)})
        audit = plan['audit'][y]
        for s,n in audit['aliases'].items():
            if s not in data or data[s].empty:
                data[s] = resolved[n].loc[start:end]
        for s in audit['rejected']:
            data.pop(s,None)
        for letter in 'ABCD':
            members = [r for r in c['members'] if r['basket']==letter]
            t,meta = prepare(data,members,y)
            for s in meta['missing']:
                if s in audit['rejected']:
                    meta['missing'][s] = audit['rejected'][s]
            runs = [t.evaluate(setting) for setting in SETTINGS] if t else []
            key = y+' '+letter
            results[key] = dict(**meta,members=members,runs=runs,dates=t.m.dates if t else [],
                complete=bool(t and not meta['missing']),passed=bool(t and not meta['missing'] and all(r['passed'] for r in runs)))
            print(key,len(meta['symbols']),meta['missing'],results[key]['passed'],flush=True)
    return dict(panels=results,audit=plan['audit'],passed=len(results)==8 and all(p['passed'] for p in results.values()))


def receipt():
    return {p.name:digest(p) for p in (PLAN,MANIFEST,REPORT,raw.SEAL)}


def read_results():
    raw.read_results()
    if receipt()!=json.loads(SEAL.read_text()) or digest(__file__)!=json.loads(PLAN.read_text())['protocol']['code']:
        raise ValueError('Research evidence changed.')
    return json.loads(REPORT.read_text())


if __name__=='__main__':
    action = sys.argv[1]
    if action=='original':
        original()
    elif action=='freeze':
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
    elif action=='fetch':
        fetch()
    elif action=='run':
        data = json.dumps(compute(),allow_nan=False,default=encode)
        with REPORT.open('x',encoding='utf8') as f:
            f.write(data)
        exclusive(SEAL,receipt())
    elif action=='verify':
        if compute()!=read_results():
            raise ValueError('Replay differs.')
        print('Verified identity replay.')
    else:
        raise ValueError(action)
