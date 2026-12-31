"""Smoke test without Streamlit, Yahoo or Ollama."""
import json
from data.market import demo_data
from backtesting.engine import simulate
from risk.manager import Settings
from strategies.indicators import enrich
from strategies.signals import evaluate

if __name__=='__main__':
    frame=demo_data('RELIANCE.NS')
    print('SYNTHETIC DEMO ONLY — not real market results')
    print(json.dumps(evaluate(enrich(frame).iloc[-1]),indent=2))
    print(json.dumps(simulate(frame,Settings(),start_after=frame.index[59])['metrics'],indent=2))
