"""Expanding monthly experiments. No dependency on ML packages in the dashboard."""
import sys
import numpy as np
import pandas as pd
from desk import v90_features as f
from desk.core_stock import fee,CORE

LIBS=f.src.ROOT/'data/private/v90-models'
MODELS=['Ridge','Elastic Net','LightGBM','CatBoost']
ENSEMBLE='Ensemble'
HURDLE=sum(fee(n,5000,s,1) for n in (CORE,'stock') for s in (False,True))/5000


def estimate(x,y,xnow):
    if str(LIBS) not in sys.path:
        sys.path.insert(0,str(LIBS))
    from sklearn.linear_model import ElasticNet,Ridge
    from lightgbm import LGBMRegressor
    from catboost import CatBoostRegressor
    # Fix tree size, regularization, seed and iterations before scoring.
    models=[Ridge(alpha=.08*len(x)),ElasticNet(alpha=.0015,l1_ratio=.3,max_iter=5000),
            LGBMRegressor(n_estimators=50,num_leaves=7,learning_rate=.04,min_child_samples=30,
                          reg_lambda=5,random_state=90,n_jobs=1,verbosity=-1,deterministic=True,force_col_wise=True),
            CatBoostRegressor(iterations=50,depth=3,learning_rate=.04,l2_leaf_reg=5,random_seed=90,
                              thread_count=1,verbose=False,allow_writing_files=False)]
    output={}
    for name,model in zip(MODELS,models):
        model.fit(x,y)
        pred=model.predict(xnow) if name!='LightGBM' else model.booster_.predict(xnow,num_threads=1)
        if not np.isfinite(pred).all():
            raise ValueError('Bad forecast')
        output[name]=np.clip(pred,-.20,.20)
    return output


def matrix(frame):
    # Contemporaneous percentiles reduce the effect of reporting scale.
    a=frame[f.FEATURES].rank(pct=True).fillna(.5)
    return (a.to_numpy(dtype=float)-.5)*3.46


def ic(pred,actual):
    if len(pred)<2 or np.ptp(pred)<1e-10 or np.ptp(actual)<1e-10:
        return 0.
    return float(pd.Series(pred).rank().corr(pd.Series(actual).rank()))


def evaluate_predictions(forecast,actual):
    best=np.argsort(-forecast,kind='stable')[:4]
    return dict(ic=ic(forecast,actual),top=float(actual[best].mean()),
                prediction=float(forecast[best].mean()),error=float(np.mean(abs(forecast-actual))))


def walk(m,screens):
    completed=[]
    pending=None
    audits=[]
    output={}
    for i,a in screens.items():
        # One-month embargo. Only mature earlier labels before using the new signal.
        if pending is not None:
            prev,end,frame,pred=pending
            if end>=i:
                raise ValueError('Future outcome')
            j=frame.j.to_numpy(dtype=int)
            y=m.p.c[end,j]/m.p.o[prev+1,j]-m.close[end]/m.op[prev+1]
            completed.append((matrix(frame),np.clip(y,-.30,.30),end))
            if pred:
                audits.append(dict(day=str(m.p.dates[prev].date()),end=str(m.p.dates[end].date()),
                    scores={k:evaluate_predictions(v,y) for k,v in pred.items()}))
        pending=None
        if output:
            prev=next(reversed(output))
            frame,pred,_=output[prev]
            if not frame.empty and not m.gaps[prev]:
                pending=(prev,i,frame,pred)
        if a.empty:
            output[i]=(a,{},dict(active=[]))
            continue
        # The interval ending at this close is still pending, never a training sample.
        pred={}
        active=[]
        if len(completed)>=6:
            x,y,ends=zip(*completed)
            pred=estimate(np.vstack(x),np.concatenate(y),matrix(a))
            last=audits[-12:]
            if len(last)>=4:
                for name in MODELS:
                    prior=[r['scores'][name] for r in last]
                    if np.mean([r['ic'] for r in prior])>0 and np.mean([r['top'] for r in prior])>HURDLE:
                        active.append(name)
            if active:
                pred[ENSEMBLE]=np.mean([pred[n] for n in active],axis=0)
        output[i]=(a,pred,dict(active=active,through=str(m.p.dates[completed[-1][2]].date()) if completed else None,
                                months=len(completed)))
    return output,audits


def ranking(item,method=ENSEMBLE):
    frame,pred,meta=item
    if frame.empty:
        return []
    a=frame.copy()
    a['forecast']=pred.get(method,np.zeros(len(a)))
    a['score']=a.base+f.WEIGHTS['forecast']*f.rank(a.forecast)
    return a.sort_values(['score','name'],ascending=[False,True]).to_dict('records')
