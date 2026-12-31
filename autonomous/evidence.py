"""Normalize provider fields; news grouping is heuristic, not fact checking."""
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
import pandas as pd
from data.market import research_context
from agents.analyst import review


def normalize_context(raw, now=None):
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    f = dict(raw.get('fundamentals', {}))
    for key, new, factor in [('debtToEquity','debt_to_equity_ratio_assuming_provider_percent',.01),
                             ('revenueGrowth','revenue_growth_pct',100),('profitMargins','profit_margin_pct',100)]:
        v = f.pop(key, None)
        if isinstance(v,(float,int)) and not isinstance(v,bool): f[new] = round(v*factor,6)
    groups=[]
    def tokens(title):
        return set(re.findall(r'[a-z0-9]+',title.lower()))-{'the','a','in','to','of','and','with','for','on','at','its','is','as','by'}
    for item in raw.get('headlines',[]):
        title=str(item.get('title','')).strip()
        if not title: continue
        raw_date = item.get('date')
        if re.fullmatch(r'\d{10}',str(raw_date)):
            ts=pd.to_datetime(int(raw_date),unit='s',utc=True,errors='coerce')
        else:
            ts=pd.to_datetime(raw_date,utc=True,errors='coerce')
        if pd.isna(ts) or ts>now or (now-ts).days>30: continue
        t=tokens(title)
        same=None
        for g in groups:
            u=tokens(g['title']); overlap=t&u
            # Conservative duplicate heuristic; shared named actors and amount are a useful hint.
            numeric=any(x.isdigit() or re.fullmatch(r'\d+[mb]',x) for x in overlap)
            if ((len(overlap)>=4 and len(overlap)/max(1,len(t|u))>=.45) or
                (numeric and len(overlap)>=4) or SequenceMatcher(None,title.lower(),g['title'].lower()).ratio()>.82):
                same=g; break
        source={'title':title,'date':ts.isoformat(),'url':str(item.get('url',''))}
        if same: same['related_headlines'].append(source)
        else: groups.append(dict(source,id=f'N{len(groups)+1}',related_headlines=[]))
    return {'retrieved_at':now.isoformat(),'fundamentals':f,'headlines':groups,'errors':raw.get('errors',[]),
            'notes':'Provider snapshot; units normalized by convention, not independently verified. News groups are heuristic, headlines only. No industry benchmarks supplied. Missing data is unknown, not zero.'}


def dual_review(model,symbol,technical,context):
    bull=review(model,symbol,technical,context,role='bull-case specialist: find supporting evidence without assuming profitability')
    bear=review(model,symbol,technical,context,role='bear-case specialist: challenge claims, identify counterevidence and missing benchmarks')
    return {'bull_case':bull['bull_case'],'bear_case':bear['bear_case'],
            'missing_evidence':bear['missing_evidence'],'bull_summary':bull['summary'],'bear_summary':bear['summary'],
            'note':'Two independent prompts to the same model; not independent verification or a trade instruction.'}
