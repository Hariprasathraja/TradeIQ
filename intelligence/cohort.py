"""Additional stock holdout, fixed sampling from pre-2018 issuer identifiers."""
import hashlib
import pandas as pd
from intelligence.v4_run import PIT

# V3 and first V4 symbols in these six industries.
EXCLUDE = ('Axis Bank','Bank of Baroda','HDFC Bank','ICICI Bank','Punjab National Bank','State Bank of India',
           'Asian Paints','Britannia Industries','Dabur India','Hindustan Unilever','ITC Limited',
           'Nestle India','Bajaj Finance','Cipla Limited','Dr. Reddy','Sun Pharmaceutical Industries',
           'HCL Technologies','Infosys Limited','Tata Consultancy Services','Wipro Limited','Larsen & Toubro Limited')


def sample():
    data = pd.read_csv(PIT)
    # Same ordinary equity issuer, allowing for changes in face value.
    ordinary = data[data['isin'].str.match(r'^INE....010..$',na=False)].copy()
    ordinary['issuer'] = ordinary['isin'].str[:7]
    initial = ordinary[ordinary.year_month=='2017-11']
    sectors = initial[initial.industry!='Diversified'].industry.value_counts().head(6).index
    old = ordinary[ordinary.year_month=='2014-11'].issuer
    eligible = initial[initial.industry.isin(sectors) & initial.issuer.isin(old)
                       & ~initial.company_name.str.startswith(EXCLUDE)].copy()
    eligible['key'] = eligible['isin'].map(lambda x:hashlib.sha256(('TradeIQ V4:'+x).encode()).hexdigest())
    selected = eligible.sort_values('key').drop_duplicates('issuer').groupby('industry').head(2)
    if len(selected)!=12:
        raise ValueError('Sample incomplete.')
    return selected[['issuer','company_name','industry']],ordinary.groupby('pit_available_date').issuer.agg(set)


if __name__ == '__main__':
    print(sample()[0].to_string(index=False))
