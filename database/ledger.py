"""Manual long-only fill ledger, isolated from research and simulated positions."""
from contextlib import closing
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import sqlite3

from config import DB_PATH
from data.market import ticker, ist_now


def paise(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or not 0 <= amount <= 1_000_000_000:
        raise ValueError('Enter a finite, nonnegative amount.')
    return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def summarize(rows):
    """Chronological moving-average cost. Assign all residual paise to the final sale."""
    positions, sales = {}, []
    realized = 0
    for row in rows:
        sym = row['symbol']
        pos = positions.setdefault(sym, {'qty': 0, 'cost': 0, 'last': row['day']})
        pos['last'] = row['day']
        qty = row['qty']
        value = row['price'] * qty
        if row['side'] == 'Buy':
            pos['qty'] += qty
            pos['cost'] += value + row['charges']
        else:
            if qty > pos['qty']:
                raise ValueError(f'{sym} has only {pos["qty"]} shares available on {row["day"]}. Check fill order.')
            basis = (pos['cost'] * qty + pos['qty'] // 2) // pos['qty']
            pnl = value - row['charges'] - basis
            realized += pnl
            sales.append({'id': row['id'], 'pnl': pnl})
            pos['qty'] -= qty
            pos['cost'] -= basis
    return {s: p for s, p in positions.items() if p['qty']}, realized, sales


def charge_audit(rows, costs):
    """Recorded rupees versus the rotation fee estimate on actual filled values.

    A fill row cannot identify the unobserved reference price for slippage.
    """
    summary = []
    for side in ('Buy','Sell'):
        fills = [r for r in rows if r['side']==side]
        if not fills:
            continue
        turnover = sum(r['price']*r['qty'] for r in fills)/100
        entered = sum(r['charges'] for r in fills)/100
        modeled = turnover*costs.fee + (len(fills)*costs.sale if side=='Sell' else 0)
        summary.append(dict(side=side,rows=len(fills),turnover=round(turnover,2),
                            entered=round(entered,2),modeled=round(modeled,2),
                            difference=round(entered-modeled,2),bps=round(entered*10000/turnover,2),
                            zero_rows=sum(r['charges']==0 for r in fills)))
    return summary


class Ledger:
    def __init__(self, path=DB_PATH):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS fills (
                id INTEGER PRIMARY KEY, day TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
                qty INTEGER NOT NULL, price INTEGER NOT NULL, charges INTEGER NOT NULL,
                note TEXT NOT NULL, void INTEGER NOT NULL DEFAULT 0)''')

    @staticmethod
    def _rows(db):
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute('SELECT * FROM fills WHERE void=0 ORDER BY day,id')]

    def rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return self._rows(db)

    def record(self, day, symbol, side, qty, price, charges=0, note=''):
        day = date.fromisoformat(str(day))
        if day > ist_now().date():
            raise ValueError('Fill date cannot be in the future.')
        if side not in ('Buy', 'Sell') or type(qty) is not int or not 1 <= qty <= 10_000_000:
            raise ValueError('Enter a buy or sell with a positive whole share count.')
        price, charges = paise(price), paise(charges)
        if not price:
            raise ValueError('Fill price must be positive.')
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''INSERT INTO fills (day,symbol,side,qty,price,charges,note)
                          VALUES (?,?,?,?,?,?,?)''',
                       (day.isoformat(), ticker(symbol), side, qty, price, charges, note.strip()[:500]))
            summarize(self._rows(db))  # rollback even if a backdated fill invalidates a later sale

    def void(self, fill_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute('UPDATE fills SET void=1 WHERE id=? AND void=0', (fill_id,))
            if not changed.rowcount:
                raise ValueError('Fill no longer active. Refresh the ledger.')
            summarize(self._rows(db))
