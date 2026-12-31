"""Additional start-date sensitivity. New schedules on the same evidence, no refitting."""
import json
import sys
from desk.v59_study import (MANIFEST, REPORT, FACTS, ROOT, digest, hashes, read_results,
                            panels, Trial, SETTINGS, exclusive)
from desk.v59 import outcome, BENCHMARKS

OUT = ROOT/'reports/v59-starts.json'


def compute():
    read_results()
    if hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('Unexpected data inputs.')
    facts = json.loads(FACTS.read_text())
    results = {}
    for name,m,meta in panels():
        if m is None:
            continue
        trial = Trial(m,meta['symbols'],facts)
        days = (meta['years']-1)*252
        results[name] = {}
        for setting in (SETTINGS[0],SETTINGS[2]):
            rows = []
            for offset in range(0,253,63):
                start = 253+offset
                f,_ = trial.run(start,start+days,setting)
                rows.append(dict(start=m.dates[start],end=m.dates[start+days-1],
                    metrics={k:{field:f[k][field] for field in ('net','dd','feasible')}
                             for k in ['V59',*BENCHMARKS]}))
            results[name][setting[0]] = rows
            counts = {}
            for b in BENCHMARKS:
                pairs = [outcome(r['metrics']['V59'],r['metrics'][b]) for r in rows]
                counts[b] = [sum(x for x,y in pairs),sum(x and y for x,y in pairs)]
            print(name,setting[0],counts)
    return dict(report=digest(REPORT),description='Post-study. Five overlapping starts 63 sessions apart, fixed horizon one year shorter. Base costs.',panels=results)


if __name__=='__main__':
    result = compute()
    if sys.argv[1:]==['save']:
        exclusive(OUT,result)
    elif result!=json.loads(OUT.read_text()):
        raise ValueError('Start date check changed.')
