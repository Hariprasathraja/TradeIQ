import sqlite3
from contextlib import closing
import json
from datetime import datetime, timezone
from config import DB_PATH


class Preferences:
    def __init__(self, path=DB_PATH):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, body TEXT NOT NULL)')

    def read(self, key, default):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute('SELECT body FROM preferences WHERE name=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def save(self, key, value):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT OR REPLACE INTO preferences VALUES (?,?)',(key,json.dumps(value,allow_nan=False)))


class Journal:
    def __init__(self,path=DB_PATH):
        self.path=path
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY, created TEXT NOT NULL, kind TEXT NOT NULL, symbol TEXT NOT NULL, payload TEXT NOT NULL)')
    def record(self,kind,symbol,payload):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute('INSERT INTO journal(created,kind,symbol,payload) VALUES(?,?,?,?)',(datetime.now(timezone.utc).isoformat(),kind,symbol,json.dumps(payload,default=str,allow_nan=False)))
    def recent(self,limit=100):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.row_factory=sqlite3.Row
            return [dict(r) for r in con.execute('SELECT * FROM journal ORDER BY id DESC LIMIT ?', (int(limit),))]
