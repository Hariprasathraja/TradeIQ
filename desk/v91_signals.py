"""Conservative resizing of V9.0 forecasts using past, completed months only."""
import numpy as np
import pandas as pd

from desk.v90_models import ENSEMBLE, ranking

BASE = 'V9.0'
SCALE = 'Calibration only'
STABLE = 'Confirmation only'
COMBINED = 'V9.1'
METHODS = (BASE, SCALE, STABLE, COMBINED)
MIN_MONTHS = 4
LOOKBACK = 12
TOP = 10


def adjacent(first, last):
    return pd.Period(last, freq='M') == pd.Period(first, freq='M') + 1


def resize(samples, day):
    """Fit a slope through zero with equal weight per scored month, never amplify."""
    past = [s for s in samples if s['end'] < day]
    if any(a['end'] >= b['end'] for a, b in zip(past, past[1:])):
        raise ValueError('Duplicate or unordered calibration months.')
    history = past[-LOOKBACK:]
    xx = sum(r['xx'] for r in history)
    xy = sum(r['xy'] for r in history)
    if not (np.isfinite([xx, xy]).all() and xx >= 0):
        raise ValueError('Invalid calibration statistics.')
    slope = float(np.clip(xy / xx, 0, 1)) if len(history) >= MIN_MONTHS and xx else 0.
    return dict(scale=slope, months=len(history), through=history[-1]['end'] if history else None)


def make_signal(item, previous, samples):
    """Separate the statistical prediction from the test for persistent leadership."""
    frame, predictions, meta = item
    if frame.empty or frame.day.nunique() != 1 or frame.name.duplicated().any():
        raise ValueError('Invalid V9.0 company panel.')
    day = frame.day.iloc[0]
    if any(frame.published.str[:10] >= day) or (meta.get('through') and meta['through'] >= day):
        raise ValueError('Information arrived after the decision cutoff.')
    fit = resize(samples, day)
    top = [row['name'] for row in ranking(item)[:TOP]]
    active = ENSEMBLE in predictions
    raw = np.asarray(predictions.get(ENSEMBLE, np.zeros(len(frame))), dtype=float)
    if raw.shape != (len(frame),) or not np.isfinite(raw).all():
        raise ValueError('Invalid forecast vector.')
    prior = previous['top'] if previous and adjacent(previous['day'], day) else []
    confirmed = frame.name.isin(prior).to_numpy()
    calibrated = raw * fit['scale']
    # Positive signals for new entrants wait for a second review. Negative signals
    # still count in the rank. No changes to stop, allocation or trading costs.
    decisions = {BASE: raw, SCALE: calibrated,
                 STABLE: np.where(confirmed, raw, np.minimum(raw, 0.)),
                 COMBINED: np.where(confirmed, calibrated, np.minimum(calibrated, 0.))}
    state = dict(day=day, top=top, active=active, names=frame.name.tolist(),
                 confirmed=confirmed.tolist(), raw=raw.tolist(), calibrated=calibrated.tolist(),
                 decision=decisions[COMBINED].tolist(), **fit)
    return {method: (frame, {ENSEMBLE: vector}, meta)
            for method, vector in decisions.items()}, state


def observe(market, state, end):
    """One complete next-open to month-end stock return minus the ETF return."""
    if not state or not state['active'] or not adjacent(state['day'], end):
        return None
    p = market.p
    i = p.dates.get_loc(pd.Timestamp(state['day']))
    j = p.dates.get_loc(pd.Timestamp(end))
    if (p.dates[i + 1] - p.dates[i]).days > 5:
        return None
    if hasattr(market, 'gaps') and np.any(market.gaps[i:j]):
        return None
    columns = [p.names.index(n) for n in state['names']]
    y = p.c[j, columns] / p.o[i + 1, columns] - market.close[j] / market.op[i + 1]
    x, adjusted = np.asarray(state['raw']), np.asarray(state['calibrated'])
    if not np.isfinite(y).all() or x.shape != y.shape or adjusted.shape != y.shape:
        raise ValueError('Incomplete month outcome.')
    best = np.argsort(-x, kind='stable')[:4]
    return dict(day=state['day'], end=end, n=len(x), xx=float(np.mean(x*x)),
                xy=float(np.mean(x*y)), raw_mae=float(np.mean(abs(x-y))),
                calibrated_mae=float(np.mean(abs(adjusted-y))), zero_mae=float(np.mean(abs(y))),
                raw_top=float(x[best].mean()), calibrated_top=float(adjusted[best].mean()),
                actual_top=float(y[best].mean()), scale=state['scale'], months=state['months'])
