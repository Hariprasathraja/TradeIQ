"""Secondary historical evidence. Never used by the paper observation or primary gate."""
import sys
import json
import pandas as pd
import numpy as np
from desk import v75 as study, v73_extra as archive
from desk.v75_plan import ROOT, DIR, PIN, locked, digest, prices, calendar, funds
from desk.v67_study import save, load, INDEX, GOLD
from desk.v67_feed import parse, FIELDS
from desk.v70_forward import checked

OUT = ROOT/'reports/v75-extra.json'
SEAL = ROOT/'reports/v75-extra-receipt.json'
DIV = {'CLNINDIA':('2021-08-04',15.),'SRIPIPES':('2021-07-30',6.)}
HOLD = {'MAXVIL','VENUSREM'}
SIGNAL = {'GALLISPAT','GSCLCEMENT',*DIV}
JAN = pd.to_datetime(['2025-01-17','2025-01-20','2025-01-21'])


def daily(day):
    return DIR/f'{day:%Y%m%d}.zip'


def old_quote(t,s,code):
    f = pd.read_csv(daily(t),low_memory=False)
    rows = f[(f.SERIES=='EQ') & (f.SYMBOL==s)]
    if (len(rows)!=1 or rows.iloc[0].ISIN!=code or
        rows.iloc[0].TIMESTAMP.strip().upper()!=t.strftime('%d-%b-%Y').upper()):
        raise ValueError('Bad identity or date')
    return rows.iloc[0][archive.RAW+['PREVCLOSE']].to_numpy(float)


def recover(s,code,prior,days):
    g = archive.restore(s,code,prior,days)
    if s in DIV:
        t,payment = DIV[s]
        day = pd.Timestamp(t)
        a = old_quote(day,s,code)
        if (not np.allclose(g.loc[day],a[:5],atol=.001,rtol=0)
            or abs(g.loc[g.index<day,'Close'].iloc[-1]-a[-1])>.001):
            raise ValueError('Dividend anchor mismatch')
        g.loc[g.index<day,archive.COLS[:4]] *= 1-payment/a[-1]
    if s not in HOLD:
        return g
    frames = [pd.read_parquet(archive.month(t),filters=[('SYMBOL','==',s)])
              for t in pd.period_range(prior[-1],days[-1],freq='M')]
    f = pd.concat(frames).set_index('DATE').sort_index().loc[prior[-1]:days[-1]]
    expected = prior[-1:].append(days)
    if (not f.index.equals(expected) or set(f.SERIES)!={'EQ'} or
        not set(f.ISIN.dropna()).issubset({code})):
        raise ValueError('Holding identity or calendar mismatch')
    raw = f[archive.FIELDS71+['PREV_CLOSE']].astype(float).round(2).to_numpy()
    if (not np.allclose(raw[0,:5],g.iloc[-1],atol=.001,rtol=0)
        or not np.allclose(raw[:-1,3],raw[1:,5],atol=.001,rtol=0)
        or not np.allclose(raw[-1],old_quote(days[-1],s,code),atol=.001,rtol=0)):
        raise ValueError('Unverified close chain')
    return pd.concat([g,pd.DataFrame(raw[1:,:5],index=days,columns=archive.COLS)])


def rename(f,code):
    bars = []
    for t,ticker in zip(JAN,['GLS.NS','ALIVUS.NS','ALIVUS.NS'],strict=True):
        bar,prev = checked(parse(daily(t).read_bytes(),t),ticker,code)
        if bars and abs(prev-bars[-1][3])>.001:
            raise ValueError('Broken rename bridge')
        bars.append(bar)
    raw = np.array(bars)
    ends = f.loc[JAN[[0,2]],archive.COLS].to_numpy(float)
    scales = ends[:,:4]/raw[[0,2],:4]
    if (f.loc[JAN[1],'Volume']!=0 or not np.allclose(scales,scales[0,0],rtol=1e-5)
        or not np.array_equal(ends[:,4],raw[[0,2],4])):
        raise ValueError('Conflicting rename data')
    g = f.copy()
    g.loc[JAN[1],archive.COLS] = [*(raw[1,:4]*np.median(scales)),raw[1,4]]
    return g


def compute():
    base = study.read()['windows']
    _,recent = funds()
    checks = {}
    for y,c in locked().items():
        if y not in ('2021','2024'):
            continue
        data = load(prices(y))
        for s,n in c['aliases'].items():
            data.setdefault(s,data[n])
        data.update({s:recent[s] for s in (INDEX,GOLD)})
        prior,days = calendar(data,y)['First']
        ids = {m['symbol'][:-3]:m['isin'] for m in c['members']}
        if y=='2021':
            for s in sorted(HOLD|SIGNAL):
                name = s+'.NS'
                if name in data and (data[name].Volume>0).any():
                    raise ValueError('Refusing to overwrite existing volume')
                data[name] = recover(s,ids[s],prior,days)
        else:
            data['GLS.NS'] = rename(data['GLS.NS'],ids['GLS'])
        for letter in ('ABC' if y=='2021' else 'C'):
            k = y+' '+letter
            names = [m['symbol'] for m in c['members'] if m['basket']==letter]
            x = study.window(data,names,prior,days)
            old = base[k]
            if x['dates']!=old['dates'] or (old['selected'] and old['selected']!=x['selected']):
                raise ValueError('Previous selection changed')
            for before,after in zip(old['runs'],x['runs'],strict=True):
                for key,line in before['curves'].items():
                    if after['curves'][key]!=line or before['full'][key]!=after['full'][key]:
                        raise ValueError('Earlier result changed')
            checks[k] = x
            print(k,ascii(x['selected']),ascii(x['errors']))
    return dict(windows=checks,eligible=False)


def receipt():
    files = [PIN,OUT,ROOT/'desk/v75_extra.py',ROOT/'desk/v70_forward.py',ROOT/'desk/v73_extra.py',
             ROOT/'desk/v71_history.py',*sorted(DIR.glob('*.zip')),
             *[archive.daily(pd.Timestamp(t)) for t in ('2021-03-09','2021-09-20')],
             *[archive.month(m) for m in pd.period_range('2021-03','2022-09',freq='M')]]
    return {str(p.relative_to(ROOT)):digest(p) for p in files}


def read():
    if receipt()!=json.loads(SEAL.read_text()):
        raise ValueError('Archive evidence changed')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    save(compute(),OUT,SEAL,receipt,read,sys.argv[1])
