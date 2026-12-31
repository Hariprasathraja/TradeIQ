"""Sequential replay of frozen historical bars. No orders reach any broker."""
from backtesting.engine import simulate

class Replay:
    def __init__(self,frame,cfg,strategy,warmup=60):
        if not 50<=warmup<len(frame): raise ValueError('Not enough replay history.')
        self.frame=frame.copy()
        self.cfg=cfg
        self.strategy=strategy
        self.warmup=warmup
        self.cursor=warmup
    @property
    def visible(self): return self.frame.iloc[:self.cursor].copy()
    @property
    def complete(self): return self.cursor>=len(self.frame)
    def advance(self,steps=1):
        if not isinstance(steps,int) or steps<1: raise ValueError('Positive integer steps required.')
        self.cursor=min(len(self.frame),self.cursor+steps)
        return self.result()
    def result(self):
        return simulate(self.visible,self.cfg,self.strategy,start_after=self.frame.index[self.warmup-1])
