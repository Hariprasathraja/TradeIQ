"""Audit only. A delisting notice or a published fair value is not a realized payment."""
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree
import pandas as pd

from config import ROOT
from data.v4 import UNIVERSE

PATH = ROOT/'data/private/nse-delisted.xlsx'
SOURCE = 'https://www.nseindia.com/static/list/list-of-companies-proposed-to-be-delisted'


def notices(path=PATH):
    """Read the six fields of the exchange's archived November 2026 delisted sheet."""
    with ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) > 20_000_000:
            raise ValueError('Unexpected workbook size.')
        strings = [''.join(s.itertext()).strip() for s in ElementTree.fromstring(z.read('xl/sharedStrings.xml'))]
        sheet = ElementTree.fromstring(z.read('xl/worksheets/sheet1.xml'))
    records = []
    for row in sheet.findall('.//{*}row'):
        record = {}
        for c in row.findall('{*}c'):
            v = c.findtext('{*}v')
            if v:
                record[c.get('r')[0]] = strings[int(v)] if c.get('t')=='s' else v
        if record:
            records.append(record)
    keys = ['Symbol','ISIN','Company Name','Board','Delisted Date','Type of Delisting']
    if not records or [records[0].get(k) for k in 'ABCDEF'] != keys:
        raise ValueError('Unexpected delisting sheet format.')
    f = pd.DataFrame(records[1:]).reindex(columns=list('ABCDEF'))
    f.columns = keys
    dates = pd.to_numeric(f['Delisted Date'],errors='coerce')
    stamp = pd.to_datetime(dates,unit='D',origin='1899-12-30',errors='coerce')
    f['Delisted Date'] = stamp.fillna(pd.to_datetime(f['Delisted Date'].where(dates.isna()),format='mixed',dayfirst=True,errors='coerce'))
    return f.dropna(subset=['Symbol','Delisted Date']).sort_values('Delisted Date',ascending=False)


def coverage(pit, exits):
    constituents = pd.read_csv(pit,usecols=['isin','pit_available_date'])
    first = constituents.groupby('isin').pit_available_date.min()
    dates = pd.to_datetime(exits.ISIN.map(first))
    ids = {isin for _,seq in UNIVERSE.values() for isin in seq.split()}
    matched = exits[(dates <= exits['Delisted Date']) & (exits['Delisted Date'] < '2026-01-01')]
    return dict(notices=len(exits),former_members=matched.ISIN.nunique(),
                fixed_matches=int(exits.ISIN.isin(ids).sum()))


def flagged(m, exits):
    """Ticker matches need human confirmation since symbols can be reused."""
    in_range = exits['Delisted Date'].between(m.dates[0],m.dates[-1])
    return exits.loc[in_range & (exits.Symbol+'.NS').isin(m.names)]
