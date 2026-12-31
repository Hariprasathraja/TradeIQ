"""Atomic, revision-checked state. Separate database from the V1 journal."""
import sqlite3,json
from contextlib import closing
from config import ROOT
PATH=ROOT/'database'/'autonomous.db'
class Conflict(RuntimeError): pass
class PortfolioStore:
    def __init__(self,path=PATH):
        self.path=path
        with closing(sqlite3.connect(path,timeout=10)) as c,c:
            c.execute('CREATE TABLE IF NOT EXISTS portfolios (name TEXT PRIMARY KEY, revision INTEGER NOT NULL, body TEXT NOT NULL)')
    def read(self,name):
        with closing(sqlite3.connect(self.path,timeout=10)) as c:
            row=c.execute('SELECT revision,body FROM portfolios WHERE name=?',(name,)).fetchone()
        return (row[0],json.loads(row[1])) if row else (None,None)
    def names(self):
        with closing(sqlite3.connect(self.path,timeout=10)) as c:
            return [row[0] for row in c.execute('SELECT name FROM portfolios ORDER BY name')]
    def save(self,name,revision,state):
        body=json.dumps(state,allow_nan=False,default=str)
        with closing(sqlite3.connect(self.path,timeout=10)) as c,c:
            if revision is None:
                cur=c.execute('INSERT OR IGNORE INTO portfolios VALUES (?,0,?)',(name,body))
            else:
                cur=c.execute('UPDATE portfolios SET revision=revision+1,body=? WHERE name=? AND revision=?',(body,name,revision))
            if cur.rowcount!=1: raise Conflict('Portfolio changed by another process; discarded cycle. Refresh and retry.')
