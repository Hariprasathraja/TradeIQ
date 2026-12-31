"""One scheduler per local Streamlit process. Explicit start on restart; no broker code."""
import threading
from datetime import datetime,timezone
from data.market import historical, historical_many, research_context, ist_now, cutoff, behind
from autonomous.rotation import advance_rotation
from strategies.rotation import ROTATIONS, SLOTS
from autonomous.evidence import normalize_context
from intelligence.research import reference_review
from autonomous.engine import new_state,prepare,scan_rows,advance
from autonomous.store import PortfolioStore

class Worker:
    def __init__(self,store=None):
        self.store=store or PortfolioStore(); self.lock=threading.RLock(); self.stop_event=threading.Event()
        self.thread=None; self.status='Stopped'; self.activity=[]; self.name=None
    def log(self,msg):
        with self.lock:
            self.status=msg; self.activity.append({'time':datetime.now(timezone.utc).isoformat(timespec='seconds'),'message':msg}); self.activity=self.activity[-100:]
    def info(self):
        with self.lock: return bool(self.thread and self.thread.is_alive()),self.name,self.status,list(self.activity)
    def start(self,name,cfg,symbols,strategy,max_positions,interval,model,ai,top):
        with self.lock:
            if self.thread and self.thread.is_alive(): raise ValueError('Stop the existing worker first.')
            if interval<15 or not 1<=top<=3 or not 1<=max_positions<=5 or not symbols or len(symbols)>50: raise ValueError('Invalid scheduler settings.')
            if strategy in ROTATIONS and (max_positions != SLOTS or len(set(symbols))<=SLOTS or ai):
                raise ValueError('Portfolio rotation needs five or more symbols, four slots and deterministic review.')
            revision,s=self.store.read(name); proposed=new_state(cfg,symbols,strategy,max_positions)
            if s is None: self.store.save(name,revision,proposed)
            elif s['config']!=proposed['config']: raise ValueError('Existing portfolio has frozen watchlist, strategy and risk settings. Match them or choose a new portfolio name.')
            self.stop_event.clear(); self.name=name; self.activity=[]
            self.thread=threading.Thread(target=self.loop,args=(name,interval,model,ai,top),daemon=True,name='paper-agent'); self.thread.start()
    def stop(self):
        with self.lock: self.stop_event.set(); self.log('Stop requested; waiting for current network request to finish.')
    def loop(self,name,interval,model,ai,top):
        try:
            while not self.stop_event.is_set():
                try: self.cycle(name,model,ai,top)
                except Exception as e: self.log(f'Cycle skipped: {type(e).__name__}: {e}')
                if self.stop_event.is_set(): break
                self.log(f'Idle — next scan in {interval} minutes. See activity for cycle result.')
                self.stop_event.wait(interval*60)
        finally: self.log('Stopped')
    def cycle(self,name,model,ai,top):
        rev,s=self.store.read(name)
        now = ist_now()
        today=now.date(); frames={}
        if s['config']['strategy'] in ROTATIONS:
            if self.stop_event.is_set():
                return
            self.log('Fetching aligned portfolio history.')
            frames, errors = historical_many(s['config']['symbols'],'5y',now=now)
            if errors:
                raise ValueError('Missing data for '+', '.join(errors))
            result = advance_rotation(s,frames,now)
            if result['last_date']==s['last_date']:
                self.log(f'Already processed {s["last_date"]}.')
                return
            self.commit_cycle(name,rev,result,now)
            return
        for i,sym in enumerate(s['config']['symbols'],1):
            if self.stop_event.is_set(): return
            self.log(f'Fetching {i}/{len(s["config"]["symbols"])}: {sym}')
            frames[sym]=historical(sym,'2y')
        x,latest,dates=prepare(s,frames,today,exclusive_end=cutoff(now))
        if s['last_date']==str(latest.date()): self.log(f'Already processed {latest.date()}; no duplicate trades or AI calls.'); return
        rows=scan_rows(x,latest,s['config']['strategy']); reviews={}
        fresh = not behind(latest, now)
        if ai and fresh:
            for r in rows[:top]:
                if self.stop_event.is_set(): return
                sym=r['symbol']; self.log(f'Researching {sym} (evidence reference selection)')
                try:
                    context=normalize_context(research_context(sym)); reviews[sym]={'context':context,'review':reference_review(model,sym,r,context)}
                except Exception as e: reviews[sym]={'error':f'{type(e).__name__}: {e}'}; self.log(f'{sym}: AI review failed; no new entry for this symbol.')
        result=advance(s,x,latest,dates,rows,reviews,today,require_review=ai,allow_new=fresh)
        self.commit_cycle(name,rev,result,now)

    def commit_cycle(self,name,rev,result,now):
        end = ist_now()
        if now.date() != end.date() or cutoff(now) != cutoff(end):
            raise ValueError('Daily cutoff changed during scan. Retry next cycle.')
        with self.lock:
            if self.stop_event.is_set(): return
            self.store.save(name,rev,result)
            self.log(f'Saved {result["last_date"]}: {len(result["positions"])} holdings, {len(result["pending"])} pending, {len(result["trades"])} closed trades.')
