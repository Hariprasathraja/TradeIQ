"""Paper accounting for stock recommendations. The live paper collector shares these rules."""
from math import floor
from desk.engine import Limits, new, decide, net_sale
from desk.v51 import RANK, HORIZON, EntryView
from desk.v52 import FundCosts

CFG = Limits()
CASH = CFG.capital
STOCK = CFG.costs()
FUND = FundCosts()
KEYS = ('strategy','basket','fund')


def initial():
    s = new(CFG)
    s.update(spent=dict.fromkeys(KEYS,0.), fund_qty=0, fund_cash=CASH,
             misses=0, requests=0, exposure=0., days=0)
    return s


def reserve(m, i, s, continuous=False):
    s['pending'] = []
    if s['holdings'] and not continuous:
        return
    rows = decide(EntryView(m.model, RANK, s), i, s, STOCK)
    s['pending'] = [r['plan'] for r in rows if r['plan']]
    s['requests'] += len(s['pending'])


def pay(s, key, price, qty, sell=False):
    gross = float(price)*qty
    fee = (FUND if key=='fund' else STOCK).cost(gross,sell)
    s['spent'][key] += fee
    return (gross if sell else -gross)-fee


def controls(m, i, s, fund):
    p = m.p
    allocation = CASH / len(p.names)
    for name, op in zip(p.names,p.o[i]):
        q = floor(allocation / (op+STOCK.cost(op)))
        s['bench'][name] = q
        if q:
            s['reserve'] += pay(s,'basket',op,q)
    if fund:
        op = float(m.op[i])
        s['fund_qty'] = floor(CASH/(op+FUND.cost(op)))
        s['fund_cash'] += pay(s,'fund',op,s['fund_qty'])


def marks(m, i, s, final=False, fund=True):
    prices = dict(zip(m.p.names,map(float,m.p.c[i])))
    basket = s['reserve']
    for name,q in s['bench'].items():
        if q:
            basket += pay(s,'basket',prices[name],q,True) if final else q*prices[name]
    held = sum(prices[name]*h['qty'] for name,h in s['holdings'].items())
    equity = s['cash']+held
    values = dict(strategy=equity, basket=basket)
    if fund:
        q = s['fund_qty']
        values['fund'] = s['fund_cash']+(pay(s,'fund',m.close[i],q,True) if final else q*float(m.close[i]))
    s['days'] += 1
    s['exposure'] += held/equity
    return dict(date=str(m.p.dates[i].date()), values=values, fees=s['spent'].copy(),
                invested=held, cash=s['cash'])


def step(m, i, s, final=False, fund=True, valid=True):
    p = m.p
    day = str(p.dates[i].date())
    prev = str(p.dates[i-1].date())
    if i<1 or (s['last'] and s['last']!=prev):
        raise ValueError('Out of order stock review.')
    if not s['bench']:
        controls(m,i,s,fund)
    positions = s['holdings']
    for order in s['pending']:
        name = order['symbol']
        j = p.names.index(name)
        op = float(p.o[i,j])
        if (not valid or order['signal']!=prev or (p.dates[i]-p.dates[i-1]).days>5
                or p.v[i,j]<=0 or not order['low']<=op<=order['high']):
            s['misses'] += 1
            continue
        if name in positions:
            raise ValueError('Stacked entry.')
        basis = -pay(s,'strategy',op,order['qty'])
        if basis>s['cash']+.000001:
            raise ValueError('Unfunded order.')
        s['cash'] -= basis
        positions[name] = dict(order, basis=basis, entry=op, opened=day, age=0)
    s['pending'] = []
    for name,h in list(positions.items()):
        j = p.names.index(name)
        h['age'] += 1
        op = float(p.o[i,j])
        if op<=h['stop'] or op>=h['target']:
            price,why = op,'Gap'
        elif p.l[i,j]<=h['stop']:
            price,why = h['stop'],'Stop'
        elif p.h[i,j]>=h['target']:
            price,why = h['target'],'Target'
        elif h['age']>=HORIZON or final:
            price,why = float(p.c[i,j]),'Time' if h['age']>=HORIZON else 'End'
        else:
            continue
        proceeds = pay(s,'strategy',price,h['qty'],True)
        s['cash'] += proceeds
        s['fills'].append(dict(h, sold=day, exit=price, reason=why, pnl=proceeds-h['basis']))
        del positions[name]
    s['last'] = day
    return marks(m,i,s,final,fund)


def liquidation(m, i, s):
    """Net liquidation value for forward reporting, without simulating a sale."""
    c = dict(zip(m.p.names, map(float,m.p.c[i])))
    return dict(strategy=s['cash']+sum(net_sale(c[n],h['qty'],STOCK) for n,h in s['holdings'].items()),
                basket=s['reserve']+sum(net_sale(c[n],q,STOCK) for n,q in s['bench'].items() if q),
                fund=s['fund_cash']+net_sale(float(m.close[i]),s['fund_qty'],FUND))
