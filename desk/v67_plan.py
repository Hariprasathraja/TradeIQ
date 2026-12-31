"""Freeze long-horizon tests before requesting new stock histories."""
import json
import sys
from desk.v66_plan import ROOT,FOLDER,SETTINGS,INDEX,GOLD,CYCLES,check,download,protect,exclusive,digest,ist_now
from desk.v67 import CONTROLS

DIR = FOLDER/'v67'
PLAN,MANIFEST,REPORT,SEAL = [ROOT/'reports'/f'v67-{s}.json' for s in ('plan','inputs','results','receipt')]
ENDS = {'2013':'2017-11-30','2016':'2020-10-30','2019':'2023-10-31','2022':'2026-11-30'}


def path(y):
    return DIR/f'long-{y}.csv.gz'


def protocol():
    lists = check()
    return json.loads(json.dumps(dict(ends=ENDS,settings=SETTINGS,comparisons=CONTROLS,
        baskets={y:lists[y] for y in ENDS},rules={**protect(),**{s:digest(ROOT/s) for s in
        ('desk/v67.py','desk/v67_plan.py','reports/v65-receipt.json','reports/v66-receipt.json')}},
        model='V6.6 initial allocation. Every 126 sessions, if gold drifts at least eight points inside the ETF pool, trade halfway back. Identical fees, funding, capacity and exit rules. No retuning.',
        windows='Four years, last 1008 common sessions plus 20 prior. Require 98% individual, 97% common, prior ticker and issuer rules unchanged. No substitutions. Replay prior complete five-year V6.5 panels and verified corporate-action reconstructions separately. Annual starts of 252, 504, 756 sessions. Longer windows overlap.',
        decision='All 24 baskets complete, all five scenarios. Positive net, lower full costs than quarterly, higher return and smaller drawdown than each control. At each horizon 60% higher and 50% both with zero invalid. No paper promotion.')))


def hashes():
    return {p.name:digest(p) for p in [PLAN,*map(path,ENDS)]}


if __name__=='__main__':
    if sys.argv[1]=='freeze':
        DIR.mkdir(exist_ok=True)
        exclusive(PLAN,dict(protocol=protocol(),created=ist_now().isoformat()))
    elif sys.argv[1]=='fetch':
        doc = json.loads(PLAN.read_text())['protocol']
        if doc!=protocol():
            raise ValueError('Plan changed.')
        for y,c in doc['baskets'].items():
            names = {r['symbol'] for r in c['members']}|set(c['aliases'].values())
            download(path(y),names,y+'-06-01',ENDS[y])
        exclusive(MANIFEST,dict(hashes=hashes(),created=ist_now().isoformat()))
