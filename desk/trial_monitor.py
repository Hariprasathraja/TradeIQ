"""Persist the opt-in for the local Streamlit worker, scoped to one trial."""
from pathlib import Path
import json
import os
from uuid import uuid4

from desk.v52 import Limits
from desk.v52_forward import CoreMonitor,KEY
from desk.forward_evidence import verify


class TrialMonitor(CoreMonitor):
    @property
    def preference(self):
        return Path(self.db.path).with_suffix('.v52-review.json')

    def enabled(self,book):
        if not book or not self.preference.exists():
            return False
        try:
            config=json.loads(self.preference.read_text(encoding='utf8'))
            return config.get('enabled') is True and config.get('trial_id')==book.get('trial_id') and bool(book.get('trial_id'))
        except (OSError,ValueError,AttributeError):
            return False

    def remember(self,book,enabled):
        setting=dict(trial_id=book.get('trial_id') if book else None,enabled=enabled)
        tmp=self.preference.with_suffix('.'+uuid4().hex+'.tmp')
        tmp.write_text(json.dumps(setting),encoding='utf8')
        os.replace(tmp,self.preference)

    def resume(self):
        _,book=self.db.read(KEY)
        if self.enabled(book) and not self.active():
            verify(book)
            self.start(Limits(**book['limits']))

    def enable(self,cfg):
        _,book=self.db.read(KEY)
        if book:
            verify(book)
            cfg=Limits(**book['limits'])
            self.remember(book,True)
        self.start(cfg)

    def disable(self):
        self.stop()
        _,book=self.db.read(KEY)
        self.remember(book,False)

    def tick(self,cfg):
        _,prior=self.db.read(KEY)
        if prior and not self.enabled(prior):
            self.stop()
            return 'Stopped'
        msg=super().tick(cfg)
        if prior is None and not self.done.is_set():
            _,book=self.db.read(KEY)
            if book:
                with self.lock:
                    if not self.done.is_set():
                        self.remember(book,True)
        return msg
