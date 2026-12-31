"""Dashboard-only observer. Each update retains the preceding signed-off state."""
import json
import threading
from desk.service import Monitor
from desk.v67_feed import publish
from desk.v67_reviews import eligible
from desk.v70_forward import DIR,INITIAL,advance,verify,ist_now,historical_many

LOCK = threading.RLock()
PREF = DIR/'v70-review.json'
START_RECEIPT = '407f2db8996d84412240a4ed7c1f0e0892a2ce12ba58a4b031324ef74a930f32'


def read(folder=DIR):
    with LOCK:
        x = json.loads((folder/INITIAL.name).read_text())
        verify(x)
        if x['receipt']!=START_RECEIPT:
            raise ValueError('Incorrect V7.0 starting state.')
        for path in sorted(folder.glob('close-*.json')):
            new = json.loads(path.read_text())
            verify(new)
            if (path.name!='close-'+new['last']+'.json' or new['last']<=x['last']
                or new['observations'][-1]['prior']!=x['receipt']
                or new['observations'][:-1]!=x['observations']
                or new['curve'][:len(x['curve'])]!=x['curve']):
                raise ValueError('Broken V7.0 observation sequence.')
            x = new
        return x


def enabled():
    return not PREF.exists() or json.loads(PREF.read_text()).get('enabled') is True


class Observer(Monitor):
    def __init__(self):
        super().__init__(db=object())
        self.review_lock = threading.Lock()
        self.audit_error = ''
        self.last_check = None

    def resume(self):
        # Streamlit AppTest provides a mock runtime. Never launch a live observer there.
        from streamlit.runtime import Runtime
        if not Runtime.exists() or not issubclass(type(Runtime.instance()),Runtime):
            return
        if enabled() and not self.active() and len(read()['curve'])<252:
            self.start(None)

    def toggle(self,on):
        with LOCK:
            publish(PREF,dict(enabled=on))
            if not on:
                self.stop()
            else:
                self.resume()

    def tick(self,cfg):
        if not self.review_lock.acquire(blocking=False):
            return 'A paper review is already running.'
        try:
            return self._review()
        finally:
            self.review_lock.release()

    def _audit(self,state,data,stamp,outcome,reason='',recorded=None):
        # A missing secondary report must never change a primary decision.
        self.last_check = stamp
        try:
            from desk.v76 import capture
            capture(state,data,stamp,outcome,reason,recorded)
            self.audit_error = ''
        except Exception as exc:
            self.audit_error = 'Reconciliation history unavailable ('+type(exc).__name__+').'

    def _review(self):
        if not enabled() or self.done.is_set():
            self.stop()
            return 'Paused'
        now = ist_now()
        if not eligible(now):
            return 'Waiting for a trading close after 5 PM IST'
        x = read()
        if len(x['curve'])==252:
            self.stop()
            return 'Observation complete'
        if x['last']==str(now.date()):
            return 'Recorded '+x['last']
        data = {}
        stamp = now
        try:
            data,errors = historical_many(list(x['ids']),'2y',now=now)
            stamp = ist_now()
            if stamp.date()!=now.date():
                raise ValueError('Date changed while fetching prices.')
            if errors:
                raise ValueError('A V7.0 quote is unavailable. Retrying in 15 minutes.')
            new = advance(x,data,stamp)
        except Exception as exc:
            if stamp.date()==now.date() and not self.done.is_set() and enabled():
                reason = str(exc) if isinstance(exc,ValueError) else type(exc).__name__
                self._audit(x,data,stamp,'Blocked',reason)
            raise
        with LOCK:
            if self.done.is_set() or not enabled():
                return 'Paused'
            if read()['receipt']!=x['receipt']:
                return 'Another review already recorded this close.'
            path = DIR/('close-'+new['last']+'.json')
            if path.exists():
                raise ValueError('Duplicate date. Check existing evidence.')
            publish(path,new)
        self._audit(x,data,stamp,'Recorded',recorded=new['receipt'])
        return 'Recorded '+new['last']
