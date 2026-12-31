"""Descriptive price-only check using historical exchange units before 2016."""
import csv
import io
import json
import sys
import zipfile
import pandas as pd
from desk.v66_plan import DIR,ROOT,digest,exclusive,ist_now,LETTERS,COLUMNS,INDEX,GOLD,check
from desk.v66_study import cohort,save,read as primary,SEAL

PLAN,OUT,RECEIPT = [ROOT/'reports'/f'v66-archive-{s}.json' for s in ('plan','results','receipt')]
EARLY = {'2009':('28JAN 26JUN 29JUN 30JUN','2011-09-30'),
         '2011':('28JAN 28JUN 29JUN 30JUN','2013-09-30')}


def roster(y,tokens):
    with zipfile.ZipFile(DIR/(y+'.zip')) as z:
        days = []
        for token in tokens.split():
            with z.open('cm'+token+y+'bhav.csv') as f:
                a = pd.read_csv(f)
            if set(a.TIMESTAMP.str.strip().str.upper().str.replace('-',''))!={token+y}:
                raise ValueError('Wrong screen date.')
            a = a[(a.SERIES=='EQ')&a.TOTTRDVAL.gt(0)&~a.SYMBOL.str.endswith('BEES')]
            days.append(a.set_index('SYMBOL').TOTTRDVAL)
    df = pd.concat(days,axis=1,join='inner')
    ranks = df.iloc[:,1:].median(axis=1).rename('turnover').reset_index()
    top = ranks.sort_values(['turnover','SYMBOL'],ascending=[False,True]).head(60)
    if top.SYMBOL.nunique()!=60:
        raise ValueError('Incomplete early universe.')
    return [dict(symbol=r.SYMBOL+'.NS',turnover=r.turnover,basket=LETTERS[i%6])
            for i,r in enumerate(top.itertuples())]


def protocol():
    return dict(code=digest(__file__),source='https://www.kaggle.com/datasets/mayookhlad/nsecashmarketbhavcopies',
        archives={str(y):digest(DIR/f'{y}.zip') for y in range(2009,2016)},
        members={**{y:roster(y,d) for y,(d,_) in EARLY.items()},'2013':check()['2013']['members']},
        method='Same timing and six baskets. Pre-2013 exact EQ ticker only, excluding BEES suffix. Raw exchange OHLCV. No dividend credits or capital adjustment, renames or imputation. Strict jump filters still apply. Repeat 2013 on original daily quotes. Supplemental only. Never combine with adjusted returns.')


def raw_prices(y,members,end):
    names = [INDEX,GOLD,*[r['symbol'] for r in members]]
    rows = {s[:-3]:[] for s in names}
    for year in range(int(y),int(end[:4])+1):
        with zipfile.ZipFile(DIR/f'{year}.zip') as z:
            for path in z.namelist():
                if not path.lower().endswith('bhav.csv'):
                    continue
                day = pd.to_datetime(path[2:11],format='%d%b%Y')
                if day<pd.Timestamp(y+'-06-01') or day>pd.Timestamp(end):
                    continue
                with z.open(path) as stream:
                    reader = csv.reader(io.TextIOWrapper(stream,encoding='latin1'))
                    cols = next(reader)
                    if cols[:5]!=['SYMBOL','SERIES','OPEN','HIGH','LOW'] or cols[5]!='CLOSE' or cols[8]!='TOTTRDQTY':
                        raise ValueError('Unknown exchange format.')
                    stamp = day.strftime('%d-%b-%Y').upper()
                    for r in reader:
                        if r and r[0] in rows and r[1]=='EQ':
                            if r[10].strip().upper().zfill(11)!=stamp:
                                raise ValueError('Wrong price date.')
                            rows[r[0]].append([day,*map(float,r[2:6]),float(r[8])])
    return {s+'.NS':pd.DataFrame(v,columns=['Date',*COLUMNS]).set_index('Date').sort_index()
            for s,v in rows.items() if v}


def compute():
    primary()
    doc = json.loads(PLAN.read_text())['protocol']
    # Original reader required two-digit days. Retain the original file and
    # all locked members, archives and settings. Seal the corrected reader too.
    expected = protocol()
    if doc['code']!=expected['code']:
        expected['code'] = digest(ROOT/'reports/v66-original-archive.txt')
    if doc!=expected:
        raise ValueError('Archive plan mismatch.')
    panels = {}
    for y,members in doc['members'].items():
        end = EARLY[y][1] if y in EARLY else '2015-10-30'
        data = raw_prices(y,members,end)
        panels.update(cohort(y,data,members,end))
    return dict(panels=panels,eligible=False)


def receipt():
    return {p.name:digest(p) for p in (PLAN,OUT,SEAL,ROOT/'desk/v66_archive.py')}


def read():
    if receipt()!=json.loads(RECEIPT.read_text()):
        raise ValueError('Archived replay evidence changed.')
    return json.loads(OUT.read_text())


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        exclusive(PLAN,dict(created=ist_now().isoformat(),protocol=protocol()))
    else:
        save(compute(),OUT,RECEIPT,receipt,read,sys.argv[1])
