"""Post-study attribution only. No effect on the frozen test or its decision."""
import json
from pandas import read_csv
from desk.v56_study import (MANIFEST, FILES, PANELS, COLUMNS, SEAL, REPORT, check_plan,
                            receipt, digest, build)


def zero_cost():
    check_plan()
    if receipt() != json.loads(SEAL.read_text()):
        raise ValueError('Inconsistent evidence.')
    panels = json.loads(REPORT.read_text())['panels']
    hashes = json.loads(MANIFEST.read_text())['hashes']
    for region, path in FILES.items():
        if digest(path) != hashes[region]:
            raise ValueError('Unexpected data.')
        df = read_csv(path,parse_dates=['Date']).set_index('Date')
        data = {s:f[COLUMNS] for s,f in df.groupby('Symbol')}
        for name, (r, etf, groups) in PANELS.items():
            if r != region or not panels[name]['runs']:
                continue
            market, _ = build(data,r,etf,groups,panels[name]['years'])
            print(name)
            for method in ('Protected','Selection','Basket','ETF'):
                metrics, _ = market.run(method,253,len(market.dates),('Open',0,.01))
                print(f"  {method:12} {metrics['net']:+.2%}")


if __name__ == '__main__':
    zero_cost()
