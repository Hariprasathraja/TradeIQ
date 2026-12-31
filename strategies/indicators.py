import numpy as np
import pandas as pd

def enrich(frame):
    x = frame.copy()
    c = x.Close
    x['EMA20'] = c.ewm(span=20, adjust=False, min_periods=20).mean()
    x['EMA50'] = c.ewm(span=50, adjust=False, min_periods=50).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    x['RSI'] = (100-100/(1+gain/loss.replace(0,np.nan))).mask((loss==0)&(gain>0),100).mask((loss==0)&(gain==0),50)
    tr = pd.concat([x.High-x.Low,(x.High-c.shift()).abs(),(x.Low-c.shift()).abs()],axis=1).max(axis=1)
    x['ATR'] = tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    x['VolumeRatio'] = x.Volume / x.Volume.shift(1).rolling(20).mean().replace(0,np.nan)
    x['PriorHigh20'] = x.High.shift(1).rolling(20).max()
    x['Return20'] = c / c.shift(20) - 1
    return x
