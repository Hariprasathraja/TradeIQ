"""One daily state transition used by portfolio research and the forward paper worker."""
from dataclasses import dataclass
from datetime import date
import math

from autonomous.engine import event, new_state
from strategies.rotation import RISK_LIMIT, ROTATIONS, SLOTS, WARMUP, shortlist


@dataclass(frozen=True)
class Costs:
    fee: float
    slip: float
    sale: float

    @classmethod
    def for_settings(cls, cfg, stress=False):
        multiple = 2 if stress else 1
        return cls(multiple*max(cfg.fee_bps,15)/10000, multiple*cfg.slippage_bps/10000, multiple*15.)

    def buy(self, price):
        return price*(1+self.slip)*(1+self.fee)

    def sell(self, price):
        return price*(1-self.slip)*(1-self.fee)


def exposure_risk(positions, costs):
    """Open original-capital risk, excluding gains locked in by a rising stop."""
    return sum(max(0.,p['cost'] - p['qty']*costs.sell(p['stop']) + costs.sale)
               for p in positions.values())


def size(cfg,costs,equity,cash,used,opening,atr,limit=None):
    """Size at the signal close. At execution only reduce quantity, never increase it."""
    fill = opening*(1+costs.slip)
    stop = fill - max(3.,cfg.stop_atr)*atr
    if stop<=0 or stop>=opening or atr<=0:
        return None
    unit = costs.buy(opening)
    budget = min(equity*cfg.risk_fraction, equity*RISK_LIMIT - used)
    risk = unit - costs.sell(stop)
    cap = min(cash,equity*cfg.max_allocation)
    qty = min(math.floor((budget-costs.sale)/risk),math.floor(cap/unit))
    if limit is not None:
        qty = min(qty,limit)
    if qty < 1:
        return None
    return dict(qty=qty,entry=fill,entry_fee=qty*fill*costs.fee,stop=stop,
                cost=qty*unit,initial_risk=qty*risk+costs.sale,raw_open=opening)


def proposals(s, panel, i, cfg, costs):
    rows = shortlist(panel,i,s['config']['strategy'],s['config']['max_positions'],
                     s['positions'],s.get('cooldown',{}))
    used = exposure_risk(s['positions'],costs)
    free = s['cash']
    for row in rows:
        if row['signal'] not in ('PAPER SETUP','WATCH'):
            continue
        p = size(cfg,costs,s['equity'],free,used,row['close'],row['atr'])
        if not p or s['halted']:
            row.update(signal='WAIT',bear_case=['Drawdown halt' if s['halted'] else 'Cash or risk limit'])
            continue
        row['estimate'] = p
        free -= p['cost']
        used += p['initial_risk']
    return rows


def sell_position(s, sym, day, price, reason, costs):
    p = s['positions'].pop(sym)
    fill = price*(1-costs.slip)
    value = p['qty']*costs.sell(price)-costs.sale
    s['cash'] += value
    pnl = value-p['cost']
    friction = (price-p['raw_open'])*p['qty']-pnl
    s['trades'].append(dict(symbol=sym,signal_date=p['signal_date'],entry_date=p['date'],
                            exit_date=day,qty=p['qty'],entry=p['entry'],exit=fill,
                            reason=reason,pnl=pnl,costs=friction,r_multiple=pnl/p['initial_risk']))
    s['cooldown'][sym] = day
    event(s,f'{sym} paper exit · {reason}',day)


def step(s,panel,i,cfg,costs,*,observe=True,final=False,show_scan=False):
    """Process one completed session in place. Signals enter only at a subsequent open."""
    day = str(panel.dates[i].date())
    if s['last_date'] and day<=s['last_date']:
        raise ValueError('Sessions must advance chronologically.')
    s.setdefault('cooldown',{})
    held = s['positions']
    for sym,p in list(held.items()):
        opening = float(panel.open[i,panel.col[sym]])
        if opening<=p['stop'] or p.get('exit_next'):
            sell_position(s,sym,day,opening,p.get('exit_next','gap stop'),costs)
    for sym,o in list(s['pending'].items()):
        del s['pending'][sym]
        opening = float(panel.open[i,panel.col[sym]])
        age = (date.fromisoformat(day)-date.fromisoformat(o['observed'])).days
        if (s['halted'] or not 1<=age<=7 or sym in held or len(held)>=s['config']['max_positions']
                or abs(opening-o['close']) > o['atr']):
            event(s,f'{sym} skipped · gap, timing or position limit',day)
            continue
        p = size(cfg,costs,s['equity'],s['cash'],exposure_risk(held,costs),
                 opening,o['atr'],limit=o['qty'])
        if p:
            s['cash'] -= p['cost']
            held[sym] = dict(p,date=day,signal_date=o['observed'])
            event(s,f'{sym} paper entry · {p["qty"]} shares',day)
        else:
            event(s,f'{sym} skipped · risk or cash limit',day)

    # Stops in force at the open apply throughout this bar. Today's close can only
    # move a trailing stop for the next session.
    for sym,p in list(held.items()):
        j = panel.col[sym]
        if panel.low[i,j] <= p['stop']:
            sell_position(s,sym,day,p['stop'],'protective stop',costs)
        elif final:
            sell_position(s,sym,day,float(panel.close[i,j]),'test end',costs)
    invested = sum(float(panel.close[i,panel.col[k]])*p['qty'] for k,p in held.items())
    value = s['cash']+invested
    s['equity'] = value
    s['peak'] = max(s['peak'],value)
    dd = 1-value/s['peak']
    s['halted'] = s['halted'] or dd>=cfg.max_drawdown
    weekly = bool(panel.review[i])
    strategy = s['config']['strategy']
    ranks = {r['symbol']:r['rank'] for r in panel.ranking(i,strategy)} if weekly and held else {}
    for sym,p in held.items():
        j = panel.col[sym]
        p['stop'] = max(p['stop'],float(panel.close[i,j]-4*panel.atr[i,j]))
        if s['halted']:
            p['exit_next']='drawdown halt'
        elif panel.broken[i,j]:
            p['exit_next']='two closes below SMA 100'
        elif weekly and ranks[sym]>2*s['config']['max_positions']:
            p['exit_next']='rank deterioration'
    if not final and (show_scan or (weekly and observe)):
        rows = proposals(s,panel,i,cfg,costs)
        s['scan'] = rows
        for row in rows:
            if row['signal']!='PAPER SETUP':
                continue
            if not observe:
                row.update(signal='WAIT',bear_case=['Missed observation date'])
                continue
            s['pending'][row['symbol']] = dict(observed=day,close=row['close'],atr=row['atr'],
                                               qty=row['estimate']['qty'])
    s['last_date'] = day
    s['curve'].append(dict(date=day,equity=value,drawdown_pct=100*dd,
                           exposure_pct=100*invested/value if value>0 else 0.,
                           risk=exposure_risk(held,costs)))


def simulate_portfolio(panel,cfg,strategy,start,end,stress=False,slots=SLOTS):
    if strategy not in ROTATIONS or not WARMUP<=start<end<=len(panel.dates):
        raise ValueError('Invalid strategy or test window.')
    s = new_state(cfg,panel.symbols,strategy,slots)
    costs = Costs.for_settings(cfg,stress)
    for i in range(start,end):
        step(s,panel,i,cfg,costs,final=i==end-1)
    return s
