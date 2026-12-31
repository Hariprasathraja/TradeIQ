from dataclasses import dataclass
import math

@dataclass(frozen=True)
class Settings:
    capital: float = 100000
    risk_fraction: float = .005
    max_allocation: float = .20
    stop_atr: float = 2.0
    reward_risk: float = 2.0
    fee_bps: float = 10
    slippage_bps: float = 5
    max_drawdown: float = .10
    def __post_init__(self):
        if not all(math.isfinite(v) for v in vars(self).values()): raise ValueError('Nonfinite setting')
        if not (self.capital>0 and 0<self.risk_fraction<=.02 and 0<self.max_allocation<=1 and self.stop_atr>0 and self.reward_risk>0 and 0<=self.fee_bps<=100 and 0<=self.slippage_bps<=100 and 0<self.max_drawdown<1):
            raise ValueError('Risk settings outside allowed limits')

def plan(cash, entry, atr, cfg):
    if not all(math.isfinite(v) and v>0 for v in [cash,entry,atr]): return None
    distance = atr*cfg.stop_atr
    stop = entry-distance
    if stop<=0: return None
    target = entry + distance*cfg.reward_risk
    fee = cfg.fee_bps/10000
    slip = cfg.slippage_bps/10000
    est_stop_fill = stop*(1-slip)
    per_share_risk = entry*(1+fee)-est_stop_fill*(1-fee)
    qty = min(math.floor(cash*cfg.risk_fraction/per_share_risk),math.floor(cash*cfg.max_allocation/(entry*(1+fee))))
    if qty<1: return None
    return {'qty':qty,'entry':entry,'stop':stop,'target':target,'entry_fee':qty*entry*fee}


def scenario(cash, opening, atr, cfg):
    """Projected cash flows under the same fill assumptions as the daily simulator."""
    slip = cfg.slippage_bps / 10000
    fee = cfg.fee_bps / 10000
    proposal = plan(cash, opening * (1 + slip), atr, cfg)
    if not proposal:
        return None
    qty = proposal['qty']
    cost = qty * proposal['entry'] + proposal['entry_fee']

    def net(exit_price):
        return qty * exit_price * (1 - slip) * (1 - fee) - cost

    loss = -net(proposal['stop'])
    profit = net(proposal['target'])
    return dict(proposal, cost=cost, loss=loss, profit=profit, net_rr=profit/loss,
                gap_loss=-net(proposal['stop'] * .95),
                break_even=cost / (qty * (1 - slip) * (1 - fee)))
