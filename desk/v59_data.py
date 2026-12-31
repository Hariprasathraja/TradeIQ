"""Input collection only. Keep annual facts and filing provenance separate from prices."""
from concurrent.futures import ThreadPoolExecutor
import json
import time
import pandas as pd
from desk.v56_study import FOLDER, COLUMNS, names, exclusive
from desk.v57_study import MEMBERS, build as build57

from desk.v58_data import annual_india, annual_sec, request, SEC_INDEX, SEC_URL, INDIA_URL
from desk.v58 import quality_on

LISTS = """India G|IN|NIFTYBEES|Machinery: ELGIEQUIP KIRLOSENG GREAVESCOT SHANTIGEAR|Building: GREENPLY CENTURYPLY GREENPANEL HIL|Chemicals: DEEPAKFERT BASF TIDEWATER DCMSHRIRAM|Healthcare: FORTIS SHALBY MAXHEALTH RAINBOW|Appliances: TTKPRESTIG HAWKINCOOK BAJAJELEC ORIENTELEC|IT: DATAMATICS NUCLEUS HGS ALLSEC
India H|IN|NIFTYBEES|Utilities: CESC NLCINDIA SJVN JPPOWER|Auto: VARROC FIEMIND LGBBROSLTD SUPRAJIT|Travel: THOMASCOOK ITDC TAJGVK ORIENTHOT|Agriculture: KSCL DHANUKA SHARDACROP INSECTICID|Logistics: TCI VRLLOG TCIEXP ALLCARGO|Industrial: ISGEC KIRLFER CARBORUNIV RATNAMANI
US G|US|IVV|Tech: HPQ NTAP WDC STX|Health: DHR TMO A WAT|Consumer: CLX CAG SYY|Restaurants: DRI CMG MAR WYNN|Materials: ECL SHW PPG DD|Industrial: FAST GWW SWK SNA
US H|US|IVV|Utilities: WEC ETR DTE PPL|Food: TSN MKC ADM|Technology: VRSN AKAM FFIV|Energy: PSX MPC HES MRO|Medical: EW ISRG DGX LH|Retail: NKE GPC KSS"""
PANELS = {}
for line in LISTS.splitlines():
    name, region, etf, *groups = line.split('|')
    PANELS[name] = [region,etf,dict(s.split(': ') for s in groups)]
PERIODS = {'IN':['2019-01-01','2026-12-15',5,3], 'US':['2013-01-01','2025-12-31',10,8]}
FILES = {k:FOLDER/f'v59-{k}.csv.gz' for k in PERIODS}
FACTS = FOLDER/'v59-facts.json'
ASOF = '2014-12-31'
TAGS = {'assets':['Assets'],'profit':['NetIncomeLoss','ProfitLoss'],
        'cashflow':['NetCashProvidedByUsedInOperatingActivities',
                    'NetCashProvidedByUsedInOperatingActivitiesContinuingOperations']}


def expanded_sec(company):
    """Join annual USD facts on accession and period, retaining the chosen tag."""
    groups = {}
    gaap = company['facts']['us-gaap']
    for field,tags in TAGS.items():
        for tag in tags:
            for x in gaap.get(tag,{}).get('units',{}).get('USD',[]):
                if x.get('form')!='10-K' or x.get('fp')!='FY':
                    continue
                end = pd.Timestamp(x['end'])
                if not 0 < (pd.Timestamp(x['filed'])-end).days <= 180:
                    continue
                if field!='assets' and (not x.get('start') or
                        not 330 <= (end-pd.Timestamp(x['start'])).days <= 380):
                    continue
                key = (x['end'],x['filed'],x['accn'])
                groups.setdefault(key,{}).setdefault(field,{}).setdefault(tag,[]).append(x)
    out = []
    for (end,filed,accn),fields in sorted(groups.items()):
        if len(fields)!=3:
            continue
        selected = {}
        for field,options in fields.items():
            # Omit ambiguous duplicate facts. Never combine fiscal periods.
            for tag,items in options.items():
                if len({(x.get('start'),x['val']) for x in items})==1:
                    selected[field] = (tag,items[0])
                    break
        if len(selected)!=3 or selected['assets'][1]['val']<=0:
            continue
        if selected['profit'][1]['start']!=selected['cashflow'][1]['start']:
            continue
        out.append(dict(end=end,available=filed,accession=accn,
                   tags={k:v[0] for k,v in selected.items()},
                   **{k:float(v[1]['val']) for k,v in selected.items()}))
    return out


def get_facts(symbol,index):
    import requests
    rows,standard,issues = [],[],[]
    if symbol.endswith('.NS'):
        base = INDIA_URL.format(symbol[:-3])
        for suffix in ['consolidated/','']:
            url = base+suffix
            try:
                annual = annual_india(request(url).content)
            except requests.RequestException as exc:
                issues.append(type(exc).__name__)
                if isinstance(exc,requests.HTTPError) and exc.response.status_code in (403,429):
                    break
                continue
            if not standard:
                standard = annual
            seen = {r['end'] for r in rows}
            rows.extend(dict(r,source=url,basis='Consolidated' if suffix else 'Standalone')
                        for r in annual if r['end'] not in seen)
            if {f'{y}-03-31' for y in range(2019,2026)} <= {r['end'] for r in rows}:
                break
            time.sleep(.5)
    elif symbol in index:
        url = SEC_URL.format(index[symbol])
        try:
            company = request(url).json()
            if int(company['cik'])!=index[symbol]:
                raise ValueError('Issuer mismatch.')
            standard = annual_sec(company)
            for r in expanded_sec(company):
                fallback = any(v!=TAGS[k][0] for k,v in r['tags'].items())
                rows.append(dict(r,source=url,basis='Alternate SEC tags' if fallback else 'Standard SEC tags'))
        except requests.RequestException as exc:
            issues.append(type(exc).__name__)
    return dict(rows=rows,standard=standard,issues=issues)


def fetch_facts(selected,folder=FOLDER):
    index = {v['ticker']:v['cik_str'] for v in request(SEC_INDEX).json().values()}
    def download(symbol):
        file = folder/('v59-'+symbol+'.json')
        if file.exists():
            info = json.loads(file.read_text())
        else:
            info = get_facts(symbol,index)
            if info['rows']:
                exclusive(file,info)
            time.sleep(.75)
        print(symbol,len(info['rows']),flush=True)
        return symbol,info
    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(pool.map(download,selected))


def prior_coverage(save=False):
    """Assess availability only, without reusing previous returns for model choice."""
    from desk.v58_study import read_results
    panels8 = read_results()['panels']
    missing = {s['symbol'] for p in panels8.values() for a in p['audit']
               for s in a['stocks'] if not s['available']}
    if save:
        fetch_facts(sorted(missing))
    updates = {}
    for symbol in missing:
        f = FOLDER/('v59-'+symbol+'.json')
        updates[symbol] = json.loads(f.read_text())['rows'] if f.exists() else []
    stats = {}
    for name,p in panels8.items():
        dates = []
        for a in p['audit']:
            filled = sum(not s['available'] and quality_on(updates[s['symbol']],a['signal']) is not None
                         for s in a['stocks'])
            dates.append((a['covered'],a['covered']+filled))
        stats[name] = dict(observations=len(dates)*len(p['symbols']),before=sum(x for x,y in dates),
                           after=sum(y for x,y in dates),minimum=min(y for x,y in dates))
    print(stats)
    if save:
        exclusive(FOLDER/'v59-coverage.json',dict(stats=stats,updates=updates))
    return stats


def prices():
    import yfinance as yf
    for r,path in FILES.items():
        if path.exists():
            continue
        start,end,_,_ = PERIODS[r]
        symbols = sorted({s for region,e,g in PANELS.values() if region==r
                          for s in names(r,' '.join([e,*g.values()]))})
        raw = yf.download(symbols, start=start, end=str((pd.Timestamp(end)+pd.Timedelta(days=1)).date()),
                          group_by='ticker',progress=False,auto_adjust=True,threads=3)
        frames = {s:raw[s][COLUMNS].dropna(how='all') for s in symbols if s in raw.columns.levels[0]}
        missing = [s for s in symbols if s not in frames or frames[s].empty]
        if any(names(r,e)[0] in missing for rr,e,g in PANELS.values() if r==rr) or len(missing)>.3*len(symbols):
            raise ValueError('Feed incomplete.')
        print(r,'missing',missing,flush=True)
        pd.concat(frames,names=['Symbol','Date']).to_csv(path,compression='gzip',mode='x')


def panels():
    history = pd.read_csv(MEMBERS).sort_values('date')
    member = history.loc[history.date<=ASOF].iloc[-1]
    for r,path in FILES.items():
        df = pd.read_csv(path,parse_dates=['Date']).set_index('Date')
        data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
        members = set(member.tickers.split(',')) if r=='US' else None
        for name,(region,etf,groups) in PANELS.items():
            if region!=r:
                continue
            failures = {}
            for years in range(PERIODS[r][2],PERIODS[r][3]-1,-1):
                try:
                    m,meta = build57(data,r,etf,groups,years,members)
                except ValueError as err:
                    failures[str(years)] = str(err)
                    continue
                if r=='US' and member.date>=m.dates[253]:
                    raise ValueError('Membership after test date.')
                symbols = [s for pair in meta['sectors'].values() for s in pair]
                yield name,m,dict(**meta,symbols=symbols,failures=failures,
                                  membership=member.date if r=='US' else None)
                break
            else:
                yield name,None,dict(region=r,failures=failures,symbols=[])


def fundamentals():
    if FACTS.exists():
        return
    selected = [s for _,m,meta in panels() for s in meta['symbols']]
    out = fetch_facts(selected)
    if not out or not any(info['rows'] for info in out.values()):
        raise ValueError('Missing company reports.')
    exclusive(FACTS,out)
