"""Input collection only. Keep annual facts and filing provenance separate from prices."""
from concurrent.futures import ThreadPoolExecutor
import json
import time
import pandas as pd
from desk.v56_study import FOLDER, COLUMNS, names, exclusive
from desk.v57_study import MEMBERS, build as build57

LISTS = """India E|IN|NIFTYBEES|Capital equipment: ELECON TRITURB HLEGLAS WENDT|Pharma: ERIS JBCHEPHARM ORCHPHARMA INDOCO|Textiles: VARDHACR SUTLEJTEX NITINSPIN RSWM|Food: CCL KRBL AVANTIFEED DAAWAT|Chemicals: NOCIL SUDARSCHEM RALLIS AARTIDRUGS|IT: MASTEK SAKSOFT MINDTECK HAPPSTMNDS
India F|IN|NIFTYBEES|Cement: HEIDELBERG STARCEMENT BIRLACORPN ORIENTCEM|Auto parts: JAMNAAUTO MINDACORP LUMAXTECH GNA|Electrical: HPL GENUSPOWER SHILCHAR APARINDS|Consumer: VSTIND VMART RELAXO V2RETAIL|Packaging: EPL UFLEX POLYPLEX COSMOFIRST|Healthcare: APLLTD SHILPAMED SPARC STAR
US E|US|IVV|Industrials: DOV PH ROK IR|Services: ADP CTAS RHI|Staples: CL KMB GIS|Healthcare: BAX BSX ZBH CAH|Semis: AMAT KLAC MCHP LRCX|Retail: TJX ROST AZO ORLY
US F|US|IVV|Rail: CSX NSC KSU|Retail: BBY DG DLTR KMX|Food: HSY SJM CPB HRL|Industrial: PNR AME JCI EMN|Energy: EOG DVN VLO APA|Health: MCK CVS CI ABC"""
PANELS = {}
for line in LISTS.splitlines():
    name, region, etf, *groups = line.split('|')
    PANELS[name] = [region,etf,dict(s.split(': ') for s in groups)]
PERIODS = {'IN':['2019-01-01','2026-12-15',5,3], 'US':['2013-01-01','2025-12-31',10,8]}
FILES = {k:FOLDER/f'v58-{k}.csv.gz' for k in PERIODS}
FACTS = FOLDER/'v58-facts.json'
SEC_INDEX = 'https://www.sec.gov/files/company_tickers.json'
SEC_URL = 'https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json'
INDIA_URL = 'https://www.screener.in/company/{}/'
ASOF = '2014-12-31'


def annual_sec(company):
    """Original 10-K figures from matching accession and end date, excluding comparatives."""
    tags = company['facts']['us-gaap']
    groups = {}
    for tag,key in [('Assets','assets'),('NetIncomeLoss','profit'),
                    ('NetCashProvidedByUsedInOperatingActivities','cashflow')]:
        for item in tags.get(tag,{}).get('units',{}).get('USD',[]):
            if item.get('form')!='10-K' or item.get('fp')!='FY':
                continue
            end = pd.Timestamp(item['end'])
            if not 0 < (pd.Timestamp(item['filed'])-end).days <= 180:
                continue
            if key!='assets' and not 330 <= (end-pd.Timestamp(item['start'])).days <= 380:
                continue
            group = (item['end'],item['filed'],item['accn'])
            groups.setdefault(group,{})[key] = float(item['val'])
    rows = []
    for (end,filed,accn),record in sorted(groups.items()):
        if len(record)==3 and record['assets']>0:
            rows.append(dict(end=end,available=filed,accession=accn,**record))
    return rows


def annual_india(html):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html,'html.parser')
    records = {}
    for table,label,key in [('profit-loss','Net Profit','profit'),('balance-sheet','Total Assets','assets'),
                            ('cash-flow','Cash from Operating Activity','cashflow')]:
        root = soup.select_one('#'+table+' table')
        if root is None:
            return []
        columns = [c.get_text(strip=True) for c in root.select('thead th')]
        for tr in root.select('tbody tr'):
            cells = [c.get_text(strip=True).replace(',','') for c in tr.select('td')]
            if not cells or cells[0].rstrip('+ ').strip()!=label or len(cells)!=len(columns):
                continue
            for period,value in zip(columns[1:],cells[1:]):
                if not period.startswith('Mar ') or not period[4:].isdigit():
                    continue
                try:
                    amount = float(value)
                except ValueError:
                    continue
                records.setdefault(int(period[4:]),{})[key] = amount
    return [dict(end=f'{y}-03-31',available=f'{y+1}-03-31',**r) for y,r in sorted(records.items())
            if len(r)==3 and r['assets']>0]


def request(url):
    import requests
    for attempt in range(2):
        try:
            r = requests.get(url,timeout=17,headers={'User-Agent':'TradeIQ/5.8 personal research'})
            r.raise_for_status()
            return r
        except (requests.Timeout,requests.ConnectionError):
            if attempt:
                raise
            time.sleep(1)


def collect_one(symbol,index):
    import requests
    urls = []
    if symbol.endswith('.NS'):
        base = INDIA_URL.format(symbol[:-3])
        urls = [base+'consolidated/',base]
    elif symbol in index:
        urls = [SEC_URL.format(index[symbol])]
    issues = []
    for url in urls:
        try:
            response = request(url)
            if symbol.endswith('.NS'):
                rows = annual_india(response.content)
            else:
                company = response.json()
                if int(company['cik'])!=index[symbol]:
                    raise ValueError('Issuer mismatch')
                rows = annual_sec(company)
            if rows:
                return dict(source=url,rows=rows)
            issues.append('No complete years')
        except (requests.RequestException,KeyError,ValueError) as err:
            issues.append(type(err).__name__)
            if isinstance(err,requests.HTTPError) and err.response.status_code in (403,429):
                break
    return dict(source=None,rows=[],issues=issues or ['No identifier'])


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
    index = {v['ticker']:v['cik_str'] for v in request(SEC_INDEX).json().values()}
    selected = [s for _,m,meta in panels() for s in meta['symbols']]
    def download(symbol):
        file = FOLDER/('v58-'+symbol+'.json')
        if not file.exists():
            info = collect_one(symbol,index)
            if info['rows']:
                exclusive(file,info)
            time.sleep(.7)
        else:
            info = json.loads(file.read_text())
        print(symbol,len(info['rows']),flush=True)
        return symbol,info
    with ThreadPoolExecutor(max_workers=2) as pool:
        out = dict(pool.map(download,selected))
    if not out or not any(info['rows'] for info in out.values()):
        raise ValueError('Missing company reports.')
    exclusive(FACTS,out)
