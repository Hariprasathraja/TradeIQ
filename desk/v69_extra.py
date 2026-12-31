"""Exchange checks for diagnostic runs only. No changes to the locked panel."""
import csv
import io
import json
import sys
import zipfile
import numpy as np
import pandas as pd
from desk.v65_events import FILES
from desk.v67_feed import parse,FIELDS
from desk.v69_plan import DIR,ROOT,locked,digest,SEAL,SETTINGS
from desk.v69_study import read,cohorts,align,replay,save,INDEX,GOLD,LOOKBACK
from desk.v69 import run

OUT = ROOT/'reports/v69-extra.json'
PIN = ROOT/'reports/v69-extra-receipt.json'
EXTRA = DIR/'bridges.csv.gz'
NAVA = DIR/'nava.json'
COLS = ['Open','High','Low','Close','Volume']
FIELDS_OLD = ['OPEN','HIGH','LOW','CLOSE','TOTTRDQTY']


def paras(f):
    # NSE CMPT68918, CML68875. Test in units of one original share.
    adjusted = f.copy()
    adjusted.loc['2025-01-01':,COLS[:4]] *= 2
    adjusted.loc['2025-01-01':,'Volume'] /= 2
    scale = []
    for token in ('20241230','20241231','20250101','20250102','20250103','20250703','20250704'):
        day = pd.Timestamp(token)
        path = DIR/f'BhavCopy_NSE_CM_0_0_0_{token}_F_0000.csv.zip'
        a = parse(path.read_bytes(),day).loc['PARAS']
        ratio = 2 if token>='20250704' else 1
        if not isinstance(a,pd.Series) or a.ISIN!=('INE045601023' if ratio==2 else 'INE045601015'):
            raise ValueError('PARAS identity mismatch.')
        official = a[FIELDS].to_numpy(float)
        provider = adjusted.loc[day,COLS].to_numpy(float)
        if provider[-1]*ratio!=official[-1]:
            raise ValueError('PARAS volume units changed.')
        scale.extend(provider[:4]/(official[:4]*ratio))
        if not np.isclose(adjusted.Close.shift().loc[day]/a.PrvsClsgPric,scale[0],rtol=1e-5):
            raise ValueError('PARAS close mismatch.')
    if not np.allclose(scale,scale[0],rtol=1e-5):
        raise ValueError('PARAS adjustment mismatch.')
    return adjusted


def files():
    return sorted((pd.to_datetime(p.name[2:11],format='%d%b%Y'),p)
        for p in FILES.glob('cm*bhav.csv.zip') if p.name[7:11] in ('2022','2023')
        and '2022-03-01'<=str(pd.to_datetime(p.name[2:11],format='%d%b%Y').date())<='2023-03-31')


def archive(members):
    ids = {r['symbol'][:-3]:r['isin'] for r in members}
    ids.update(NIFTYBEES='INF204KB14I2',GOLDBEES='INF204KB17I5')
    series = {s:[] for s in ids}
    for day,p in files():
        names = {s:(s,i) for s,i in ids.items()}
        if day>=pd.Timestamp('2022-07-29'):
            names['NAVA'] = names.pop('NBVENTURES')
        if day>=pd.Timestamp('2023-02-17'):
            del names['INOXLEISUR']
            names['PVR'] = ('INOXLEISUR','INE191H01014')
        with zipfile.ZipFile(p) as z:
            with z.open(z.namelist()[0]) as f:
                reader = csv.DictReader(io.TextIOWrapper(f,encoding='latin1'))
                seen = set()
                for r in reader:
                    sym = r['SYMBOL']
                    if sym not in names or r['SERIES']!='EQ':
                        continue
                    key,isin = names[sym]
                    if (r['ISIN']!=isin or key in seen or
                        r['TIMESTAMP'].strip().upper()!=day.strftime('%d-%b-%Y').upper()):
                        raise ValueError('Exchange identity mismatch for '+sym+' '+str(day))
                    seen.add(key)
                    row = np.array([float(r[k]) for k in FIELDS_OLD])
                    if sym=='PVR':
                        row[:4] *= .30
                        row[4] /= .30
                    series[key].append([day,*row])
    frames = {s+'.NS':pd.DataFrame(v,columns=['Date',*COLS]).set_index('Date') for s,v in series.items()}
    for s,days in [('NBVENTURES.NS',['2022-07-28','2022-07-29']),
                   ('INOXLEISUR.NS',['2023-02-16','2023-02-17'])]:
        if not set(pd.to_datetime(days))<=set(frames[s].index):
            raise ValueError('Missing event date.')
    return frames


def compute():
    read()
    from desk.v64_study import load
    newer = load(EXTRA)
    c = locked()['2022']
    frames = archive([r for r in c['members'] if r['basket'] in 'BC'])
    for s,k,days in [('NAVA.NS','NBVENTURES.NS',['2022-07-28','2022-07-29']),
                     ('PVRINOX.NS','INOXLEISUR.NS',['2023-02-17','2023-02-20'])]:
        def ratio(f):
            return f.loc[days[1],['Open','Close']].to_numpy(float)/f.loc[days[0],'Close']
        if not np.allclose(ratio(newer[s]),ratio(frames[k]),rtol=1e-5):
            raise ValueError('Successor prices differ.')
    panels = {}
    for k,d,m,end,facts in cohorts():
        if k not in ('2022 B','2022 C','2024 B'):
            continue
        data,financials = dict(d),dict(facts)
        if k=='2024 B':
            data['PARAS.NS'] = paras(d['PARAS.NS'])
            t,p = align(data,m,end)
            p.update(note='504 sessions · PARAS unit correction verified against seven NSE dates.')
        elif k=='2022 C':
            data['NBVENTURES.NS'] = newer['NAVA.NS']
            financials['NBVENTURES.NS'] = json.loads(NAVA.read_text())
            t,p = align(data,m,'2023-09-29',252)
            p.update(note='252 sessions · same ISIN after NAVA rename. Ends before missing Force Motors dates.')
        else:
            t,p = align(frames,m,'2023-03-31',126)
            p.update(note='126 sessions · original exchange prices and INOX merger. No dividends. Fractional entitlements and settlement approximated.')
        if t:
            if k=='2022 B':
                if t.m.dates[LOOKBACK-1]<='2022-06-30':
                    raise ValueError('Pre-formation decision.')
                runs = [run(t,financials,LOOKBACK,len(t.m.dates),s,True) for s in SETTINGS]
                p.update(dates=t.m.dates[LOOKBACK:],runs=runs)
            else:
                p.update(replay(t,financials,k[:4]))
        panels[k] = p
        print(k,p['issues'] or p['dates'][0])
    return dict(panels=panels,eligible=False,archives=len(files()))


def receipt():
    paths = [OUT,SEAL,EXTRA,NAVA,ROOT/'desk/v69_extra.py',ROOT/'desk/v67_feed.py',
             *sorted(DIR.glob('Bhav*.zip')),*[p for _,p in files()]]
    return {str(p.relative_to(ROOT)):digest(p) for p in paths}


def verified():
    if receipt()!=json.loads(PIN.read_text()):
        raise ValueError('Archive evidence changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    result = compute()
    save(result,OUT,PIN,receipt,verified,sys.argv[1])
