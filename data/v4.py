"""Point-in-time universes. A missing price is never a zero-return exit."""
from io import BytesIO
import numpy as np
import pandas as pd

from data.market import cutoff, ticker

# Fixed before requesting price history. ISIN changes follow the same listed equity.
UNIVERSE = {
    'CIPLA.NS': ('Health', 'INE059A01026'),
    'DRREDDY.NS': ('Health', 'INE089A01023 INE089A01031'),
    'BANKBARODA.NS': ('Banks', 'INE028A01039'),
    'PNB.NS': ('Banks', 'INE160A01022'),
    'TATASTEEL.NS': ('Metals', 'INE081A01012 INE081A01020'),
    'HINDALCO.NS': ('Metals', 'INE038A01020'),
    'BPCL.NS': ('Energy', 'INE029A01011'),
    'IOC.NS': ('Energy', 'INE242A01010'),
    'M&M.NS': ('Autos', 'INE101A01026'),
    'HEROMOTOCO.NS': ('Autos', 'INE158A01026'),
    'DABUR.NS': ('Staples', 'INE016A01026'),
    'BRITANNIA.NS': ('Staples', 'INE216A01030'),
}
SECTORS = {k: v[0] for k, v in UNIVERSE.items()}


def index_snapshots(path):
    """Map the published monthly Nifty 500 reconstruction to the locked cohort."""
    m = pd.read_csv(path, usecols=['as_of_date','pit_available_date','isin','index_name'])
    if set(m.index_name) != {'NIFTY_500'}:
        raise ValueError('Unexpected universe.')
    m['asof'] = pd.to_datetime(m.as_of_date)
    m['known'] = pd.to_datetime(m.pit_available_date)
    if (m.known <= m['asof']).any() or m.groupby('known')['isin'].nunique().min() < 450:
        raise ValueError('Invalid historical index snapshot.')
    ids = m.groupby('known')['isin'].agg(set)
    return pd.DataFrame({s: ids.map(lambda group: bool(group.intersection(codes.split())))
                         for s, (_, codes) in UNIVERSE.items()})


class Market:
    """Arrays are indexed by session, then symbol. Flags are known by that close."""
    def __init__(self, opens, closes, sectors, members=None, payouts=None, skipped=0):
        self.dates = opens.index
        self.names = list(opens.columns)
        self.sectors = [sectors[s] for s in self.names]
        self.skipped = skipped
        if (not self.dates.is_monotonic_increasing or self.dates.has_duplicates
                or self.dates.hasnans or not self.names or opens.columns.has_duplicates
                or not self.dates.equals(self.dates.normalize())):
            raise ValueError('Expected unique, chronological trading days and symbols.')
        def array(df):
            if not (df.index.equals(self.dates) and df.columns.equals(opens.columns)):
                raise ValueError('Session or symbol mismatch.')
            return df.to_numpy(float, copy=True)
        self.open = array(opens)
        self.close = array(closes)
        self.pay = np.full_like(self.open, np.nan) if payouts is None else array(payouts)
        flags = np.ones_like(self.open) if members is None else array(members)
        if not np.isin(flags, [0,1]).all() or any(not str(x).strip() for x in self.sectors):
            raise ValueError('Each session requires sector and membership (0 or 1).')
        self.member = flags.astype(bool)
        valid = np.isfinite(self.open) & np.isfinite(self.close) & (self.open > 0) & (self.close > 0)
        settled = ~np.isnan(self.pay)
        if (np.any((~np.isnan(self.open) | ~np.isnan(self.close)) & ~valid)
                or np.any(settled & (~np.isfinite(self.pay) | (self.pay < 0)))):
            raise ValueError('Prices must be positive and settlements nonnegative.')
        ended = settled.cumsum(axis=0)
        listed = np.maximum.accumulate(valid, axis=0)
        if (np.any(ended > 1) or np.any((ended > 0) & valid) or np.any(self.member & ~valid)
                or np.any(listed & ~valid & (ended == 0)) or np.any(settled & ~listed)):
            raise ValueError('Missing quote, unpriced delisting or inconsistent membership. Include every holding until cash settlement.')
        self.price = np.nan_to_num(self.close, nan=0.0)

    @classmethod
    def fixed(cls, frames, sectors=SECTORS, snapshots=None):
        if set(frames) != set(sectors):
            raise ValueError('Universe incomplete. Refusing to drop stocks.')
        pieces = {}
        for name in sectors:
            f = frames[name]
            if f.index.has_duplicates:
                raise ValueError('Duplicate date.')
            pieces[name] = f[['Open','Close']].where(f.Volume > 0)
        joined = pd.concat(pieces, axis=1).sort_index()
        aligned = joined.dropna()
        if aligned.empty:
            raise ValueError('No common traded sessions.')
        members = None
        if snapshots is not None:
            # Availability is end-of-day. Do not use a stale snapshot indefinitely.
            members = snapshots[list(sectors)].reindex(aligned.index, method='ffill',
                                                       tolerance=pd.Timedelta(days=45))
        return cls(aligned.xs('Open',level=1,axis=1), aligned.xs('Close',level=1,axis=1),
                   sectors, members, skipped=len(joined)-len(aligned))


def import_panel(content, now=None):
    """Dense daily as-known panel with explicit terminal net cash (zero is valid)."""
    if len(content) > 100_000_000:
        raise ValueError('Panel must be under 100 MB.')
    f = pd.read_csv(BytesIO(content), keep_default_na=False, na_values=[''])
    fields = {'Date','Symbol','Sector','Open','Close','Member','Settlement'}
    if set(f) != fields or f.empty or f[['Date','Symbol','Sector','Member']].isna().any().any():
        raise ValueError('Required columns: Date, Symbol, Sector, Open, Close, Member, Settlement.')
    f['Date'] = pd.to_datetime(f.Date, format='%Y-%m-%d')
    if f.Date.max() >= cutoff(now):
        raise ValueError('Only completed sessions are accepted.')
    f['Symbol'] = f.Symbol.astype(str).map(ticker)
    if not f.Symbol.str.endswith('.NS').all() or f.groupby('Symbol').Sector.nunique().max() != 1:
        raise ValueError('Use one stable sector per NSE symbol.')
    if f.Symbol.nunique() > 600 or f.Date.nunique()*f.Symbol.nunique() != len(f):
        raise ValueError('Supply one row per symbol and session, up to 600 stocks.')
    sectors = f.groupby('Symbol').Sector.first().to_dict()
    tables = f.pivot(index='Date', columns='Symbol', values=['Open','Close','Member','Settlement'])
    return Market(tables.Open, tables.Close, sectors, tables.Member, tables.Settlement)
