"""Small, auditable nearest-neighbour model for daily price histories."""
import numpy as np
import pandas as pd

HORIZON = 5
K = 20
MIN_HISTORY = 150
TEST_WINDOWS = 52


def samples(x, cfg):
    """Features available at bar close and separate labels ending five bars later."""
    features = pd.DataFrame({
        'trend': x.EMA20 / x.EMA50 - 1,
        'distance': (x.Close - x.EMA20) / x.ATR,
        'momentum': x.Return20,
        'rsi': x.RSI,
        'range': x.ATR / x.Close,
        'volume': np.log1p(x.VolumeRatio),
    }).replace([np.inf, -np.inf], np.nan)
    fee = cfg.fee_bps / 10000
    slip = cfg.slippage_bps / 10000
    cost = x.Open.shift(-1) * (1 + slip) * (1 + fee)
    proceeds = x.Close.shift(-HORIZON) * (1 - slip) * (1 - fee)
    return features.to_numpy(dtype=float), (proceeds / cost - 1).to_numpy(dtype=float)


def neighbors(features, returns, at):
    # An example's exit must already be observed at query time. Fit scaling here,
    # on that training prefix only, including during walk-forward evaluation.
    valid = np.isfinite(features).all(axis=1)
    train = np.flatnonzero(valid & np.isfinite(returns) & (np.arange(len(valid)) + HORIZON <= at))
    if len(train) < MIN_HISTORY or not valid[at]:
        return None
    scale = features[train].std(axis=0)
    scale[scale < 1e-10] = 1
    distances = np.square((features[train] - features[at]) / scale).sum(axis=1)
    chosen = []
    for idx in train[np.argsort(distances, kind='stable')]:
        if all(abs(idx - prev) >= HORIZON for prev in chosen):
            chosen.append(int(idx))
            if len(chosen) == K:
                break
    if len(chosen) < K:
        return None
    return {
        'indices': chosen,
        'frequency': float((returns[chosen] > 0).mean()),
        'baseline': float((returns[train] > 0).mean()),
        'median': float(np.median(returns[chosen])),
    }


def analyze(x, cfg):
    features, returns = samples(x, cfg)
    latest = len(x) - 1
    result = neighbors(features, returns, latest)
    if result is None:
        return None
    result['matches'] = [
        {'Pattern date': x.index[i].date(), 'Entry': x.index[i+1].date(),
         'Exit': x.index[i+HORIZON].date(), 'Net return (%)': round(100 * returns[i], 3)}
        for i in result.pop('indices')
    ]
    tests = []
    for at in range(latest - HORIZON, max(-1, latest - (TEST_WINDOWS + 1) * HORIZON), -HORIZON):
        guess = neighbors(features, returns, at)
        if guess is None or not np.isfinite(returns[at]):
            continue
        outcome = int(returns[at] > 0)
        tests.append({'Session': x.index[at].date(), 'Model': guess['frequency'],
                      'Baseline': guess['baseline'], 'Positive': outcome})
    result['tests'] = tests
    for key in ('Model', 'Baseline'):
        result[key.lower() + '_brier'] = (
            float(np.mean([(t[key] - t['Positive']) ** 2 for t in tests])) if tests else None
        )
    return result
