import math

ACTIVE_SINGLE = ['Trend pullback', 'Momentum']
# Retired rules remain readable for previous saves and audit replays.
STRATEGIES = [*ACTIVE_SINGLE, '20-day breakout', 'Mean reversion']

def evaluate(row, strategy='Trend pullback'):
    if strategy not in STRATEGIES:
        raise ValueError('Unknown strategy')
    fields = ['Close','EMA20','EMA50','RSI','ATR','VolumeRatio','PriorHigh20']
    if not all(math.isfinite(float(row.get(k,float('nan')))) for k in fields) or row.ATR <= 0:
        return {'signal':'NO TRADE','score':0,'checks':{},'bear_case':['Insufficient indicator history or volatility data.']}
    checks = {'EMA20 above EMA50':row.EMA20>row.EMA50,'Close above EMA20':row.Close>row.EMA20,
              'RSI between 45 and 68':45<=row.RSI<=68,'Volume at least recent average':row.VolumeRatio>=1,
              'ATR below 5% of price':row.ATR/row.Close<=.05}
    if strategy == '20-day breakout':
        checks['Close above previous 20-day high'] = row.Close>row.PriorHigh20
    elif strategy == 'Momentum':
        checks = {'Close above EMA20':row.Close>row.EMA20,'EMA20 above EMA50':row.EMA20>row.EMA50,'RSI between 55 and 80':55<=row.RSI<=80,'Volume at least recent average':row.VolumeRatio>=1,'ATR below 5% of price':row.ATR/row.Close<=.05,'Positive 20-day return':row.get('Return20',float('nan'))>0}
    elif strategy == 'Mean reversion':
        checks = {'EMA20 above EMA50':row.EMA20>row.EMA50,'Close below EMA20':row.Close<row.EMA20,'RSI between 30 and 45':30<=row.RSI<=45,'Close within 2 ATR of EMA20':abs(row.Close-row.EMA20)<=2*row.ATR,'ATR below 5% of price':row.ATR/row.Close<=.05}
    else:
        checks['Close within 1 ATR of EMA20'] = abs(row.Close-row.EMA20)<=row.ATR
    checks = {k:bool(v) for k,v in checks.items()}
    return {'signal':'LONG CANDIDATE' if all(checks.values()) else 'NO TRADE',
            'score':round(100*sum(checks.values())/len(checks)), 'checks':checks,
            'bear_case':[k+' — failed' for k,v in checks.items() if not v] or ['Trend reversal, gaps, news and liquidity can invalidate this setup.']}

def exit_signal(row, strategy='Trend pullback'):
    if strategy == 'Mean reversion': return bool(row.Close >= row.EMA20 or row.EMA20 < row.EMA50)
    return bool(row.Close < row.EMA20 or row.EMA20 < row.EMA50)
