"""Last good Yahoo responses for offline reading. Never consumed by the worker."""
import sqlite3
from contextlib import closing
from config import ROOT
from data.market import from_csv, historical_many, ist_now

PATH = ROOT / 'database' / 'prices.db'


def quotes(symbols, period, path=PATH):
    now = ist_now()
    stamp = now.strftime('%d %b %Y, %H:%M IST')
    try:
        frames, errors = historical_many(symbols, period, now)
    except Exception as exc:
        frames, errors = {}, dict.fromkeys(symbols, f'Yahoo request failed ({type(exc).__name__}).')
    saved = {}
    try:
        with closing(sqlite3.connect(path, timeout=3)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS prices (
                symbol TEXT, period TEXT, fetched TEXT, data BLOB, PRIMARY KEY(symbol, period))''')
            for name in symbols:
                if name in frames:
                    blob = frames[name].to_csv(index_label='Date').encode()
                    db.execute('INSERT OR REPLACE INTO prices VALUES (?,?,?,?)', (name, period, stamp, blob))
                else:
                    row = db.execute('SELECT fetched,data FROM prices WHERE symbol=? AND period=?',
                                     (name, period)).fetchone()
                    if row:
                        try:
                            frames[name] = from_csv(row[1], now)
                            saved[name] = row[0]
                        except (ValueError, TypeError, UnicodeError):
                            continue
    except sqlite3.Error:
        errors['Cache'] = 'Local price cache unavailable. Only new quotes can be displayed.'
    return frames, errors, saved, stamp
