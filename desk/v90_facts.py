"""Extract original NSE quarterly results. Never use the comparative columns as original history."""
from collections import Counter
import json, math
import pandas as pd
from lxml import etree as et
from desk import v90_source as src, v90_prices as prices

FACTS=src.RAW/'filings.json'


def parse(row,body,quote):
    root=et.fromstring(body,et.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
    if et.QName(root).localname!='xbrl' or root.getroottree().docinfo.doctype:
        raise ValueError('Bad XML')
    fields={}
    for x in root:
        key=x.get('contextRef')
        if key in ('OneD','OneI','FourD') and x.text and x.text.strip():
            field=(key,et.QName(x).localname)
            v=(x.text.strip(),x.get('unitRef'))
            if field in fields and fields[field]!=v:
                fields[field]=('',None)
            else:
                fields[field]=v
    def text(tag):
        return fields.get(('OneD',tag),('',None))[0]
    def num(tag,context='OneD',unit='INR'):
        raw,u=fields.get((context,tag),('',None))
        if not raw or u!=unit:
            return None
        result=float(raw)
        return result if math.isfinite(result) else None
    name=row['name']
    end=pd.Timestamp(row['end'])
    given=text('DateOfEndOfReportingPeriod')
    start=text('DateOfStartOfReportingPeriod')
    if not given:
        ctx=root.xpath('//*[local-name()="context" and @id="OneD"]//*[local-name()="endDate"]/text()')
        given=ctx[0] if ctx else ''
    if given!=row['end'] or not end.is_quarter_end or (start and pd.Timestamp(start)!=end-pd.offsets.QuarterBegin(startingMonth=1)):
        raise ValueError('Reporting dates')
    if text('Symbol')!=name[:-3] or row['basis']!=text('NatureOfReportStandaloneConsolidated'):
        raise ValueError('Issuer or basis')
    if text('DescriptionOfPresentationCurrency')!='INR':
        raise ValueError('Currency')
    isin,price=quote
    xml_id=text('ISIN')
    legacy=row.get('isin')
    # The older index sometimes supplies a different share series for the same issuer.
    # Require the exact XML ID if present and an unambiguous EQ symbol on both sides.
    if (not isin.startswith('INE') or (xml_id and xml_id!=isin)
            or (legacy and legacy[:9]!=isin[:9]) or not (legacy or xml_id)):
        raise ValueError('ISIN')
    row=dict(row,legacy_id=legacy,xml_id=xml_id,issuer_only=not xml_id and legacy!=isin)
    if not end<pd.Timestamp(row['published'])<end+pd.Timedelta(days=121):
        raise ValueError('Late period')
    bank=src.UNIVERSE[name]=='Banks'
    revenue=num('Income' if bank else 'RevenueFromOperations')
    profit=num('ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates' if bank else 'ProfitLossForPeriod')
    if profit is None and bank:
        profit=num('ProfitLossForThePeriod')
    capital=num('PaidUpValueOfEquityShareCapital')
    face=num('FaceValueOfEquityShareCapital',unit='INRPerShare')
    if revenue is None or revenue<=0 or profit is None or not 0<(face or 0)<=1000 or not capital or capital<=0:
        raise ValueError('Missing income or capital')
    market_cap=price*capital/face
    if market_cap<1e8 or abs(profit)>revenue*2:
        raise ValueError('Check filing units')
    balance=lambda k:num(k,'OneI')
    if bank:
        equity=(balance('Capital') or 0)+(balance('ReservesAndSurplus') or 0) if balance('ReservesAndSurplus') is not None else None
        debt=balance('Borrowings')
    else:
        equity=balance('Equity')
        long,short=balance('BorrowingsNoncurrent'),balance('BorrowingsCurrent')
        debt=long+short if None not in (long,short) else None
    cfo=num('CashFlowsFromUsedInOperatingActivities','FourD') if end.month==3 else None
    return dict(row,isin=isin,quarter_price=price,cap=market_cap,revenue=revenue,profit=profit,equity=equity,
                debt=debt,operating_cash=cfo,bank=bank)


def extract():
    quotes=json.loads(prices.CLOSES.read_bytes())
    accepted=[]
    rejected=[]
    for n in src.SYMBOLS:
        for row in src.index(n):
            path=src.xml_path(row)
            try:
                entry=quotes[row['end']]
                if n not in entry['quotes']:
                    raise ValueError('No closing price')
                record=parse(row,path.read_bytes(),entry['quotes'][n])
                accepted.append(dict(record,sha=src.digest(path),price_day=entry['day']))
            except (ValueError,KeyError,OSError,et.XMLSyntaxError) as ex:
                rejected.append(dict(row,reason='Unavailable' if isinstance(ex,OSError) else str(ex)[:100]))
    return dict(accepted=accepted,rejected=rejected,indices={p.name:src.digest(p) for p in src.RAW.glob('*.json') if p.name not in (FACTS.name,'closes.json')})


if __name__=='__main__':
    data=extract()
    print(len(data['accepted']),Counter(r['reason'] for r in data['rejected']))
    if FACTS.exists():
        if json.loads(FACTS.read_bytes())!=data:
            raise ValueError('Filing replay differs')
    else:
        src.exclusive(FACTS,data)
