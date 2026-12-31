"""Beginner view. Reading or adjusting the example never changes any paper account."""
from html import escape
from dashboard.ui import svg_image, HOME, goto
import streamlit as st
from desk import recommendations as rec

CSS = """<style>
.rec-panel {border:1px solid #294058;border-radius:16px;padding:22px 24px;background:linear-gradient(105deg,#112030,#101a28);display:flex;align-items:center;justify-content:space-between;gap:24px}
.rec-panel .rec-sum {padding-left:24px;border-left:1px solid #31455a;min-width:165px}
.rec-kicker {font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.3px;color:#a6bdd3}
.rec-head {font-size:clamp(24px,2.25vw,32px);font-weight:680;line-height:1.3;letter-spacing:-.7px;margin:5px 0 7px}
.rec-copy {font-size:15px;line-height:1.55;color:#dbe5ef}
.rec-next {font-size:14px;color:#84e8d3;margin-top:9px;font-weight:550}
.rec-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:0 0 14px}
.rec-fund {border:1px solid #26384b;border-radius:13px;background:#101b2a;padding:15px 18px}
.rec-top,.rec-row {display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.rec-top b {font-size:16px;letter-spacing:.3px}
.rec-icon {display:inline-flex;width:31px;height:31px;border-radius:9px;align-items:center;justify-content:center;margin-right:9px;background:#153731;color:#5ce2bf;vertical-align:middle}
.rec-gold .rec-icon {background:#392e21;color:#ffcf71}
.rec-tag {padding:4px 9px;border-radius:6px;font-size:12px;background:#203147;color:#b9cde6;font-weight:600}
.rec-hint {color:#acbfd5;font-size:13px;line-height:1.55;margin:7px 0}
.rec-row {margin-top:13px;padding-top:12px;border-top:1px solid #243449}
.rec-row strong {font-size:20px;letter-spacing:-.35px}
.rec-total {display:flex;flex-wrap:wrap;gap:10px 32px;justify-content:space-between;background:#0f1b29;border:1px solid #233549;padding:13px 18px;border-radius:12px}
.rec-total span {color:#a8b9cd;font-size:13px;display:block}
.rec-total b {font-size:16px}
@media(max-width:780px){.rec-grid{grid-template-columns:1fr}.rec-panel{align-items:stretch;flex-direction:column;gap:14px;padding:16px}.rec-panel .rec-sum{border:0;border-top:1px solid #31455a;padding:12px 0 0;display:flex;align-items:center;justify-content:space-between}.rec-sum .rec-head{margin:0}}
.rec-broker {padding:15px 19px 5px;background:#101b2a;border:1px solid #293b50;border-radius:14px}
.rec-broker a {color:#73e4c6;font-size:14px;font-weight:600;text-decoration:none}
.rec-broker a:hover,.rec-broker a:focus {text-decoration:underline}
.rec-instrument {padding:12px 0;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px 12px;border-top:1px solid #29394c}
.rec-instrument a {font-size:16px;letter-spacing:.25px;font-weight:700}
.rec-exchange {margin-left:10px;font-size:11px;color:#b5c8dd;letter-spacing:.8px}
.rec-fullname {color:#cedaeb;font-size:13px;line-height:1.5;margin-top:2px}
</style>"""
SYMBOLS = rec.NAMES
FUNDS = {'NIFTYBEES':'Nippon India ETF Nifty 50 BeES','GOLDBEES':'Nippon India ETF Gold BeES'}
DESCRIPTIONS = ('Tracks the Nifty 50 index of Indian shares.','Tracks the domestic price of gold.')
ICONS = ('<path d="M3 17l6-6 4 4 8-9M14 6h7v7"/>',
         '<path d="M4 13h7l2 6H2zM14 13h6l2 6h-7zM9 5h6l2 6H7z"/>')


def rupees(value):
    whole,dot,part=f'{abs(value):.2f}'.partition('.')
    prefix,tail=whole[:-3],whole[-3:]
    while prefix:
        tail=prefix[-2:]+','+tail
        prefix=prefix[:-2]
    return ('−' if value<0 else '')+'₹'+tail+(dot+part if part!='00' else '')


def headline(x):
    orders=x.get('orders')
    titles={'Wait':'Wait for the next update','Hold':'Hold your paper positions',
            'Buy':'Plan a paper purchase','Sell':'Plan a paper sale','Rebalance':'Adjust the paper portfolio'}
    cash=orders['buys']+orders['sales'] if orders else 0
    tone='#ffd180' if x['status']=='Wait' else '#64e1bf'
    st.html(CSS+f"""<div class="rec-panel"><div>
    <div class="rec-kicker">Your next step · Paper only</div>
    <div class="rec-head" style="color:{tone}">{titles[x['status']]}</div>
    <div class="rec-copy">{escape(x['reason'])}</div>
    <div class="rec-next">{escape(x['when'])}</div></div>
    <div class="rec-sum"><div class="rec-kicker">Trade value</div><div class="rec-head">{rupees(cash)}</div>
    <div class="rec-hint">{'Before fees' if orders else 'No new order'}</div></div></div>""")


def instrument_rows(data):
    """Use each order's symbol, since sales can appear before purchases."""
    units = {line['symbol']:line['units'] for line in data.get('orders',{}).get('lines',[])}
    for j,symbol in enumerate(SYMBOLS):
        q = units.get(symbol,0)
        if data['status']=='Wait':
            label = 'Watch only'
        elif data['status']=='Hold':
            label = 'Hold' if data['held'][j] else 'No order'
        elif q:
            label = f"Paper {'buy' if q>0 else 'sell'} · {abs(q)} {'unit' if abs(q)==1 else 'units'}"
        else:
            label = 'No order'
        yield symbol,FUNDS[symbol],label


def platform(data):
    entries = []
    for symbol,name,label in instrument_rows(data):
        url = 'https://zerodha.com/markets/etf/NSE/'+symbol+'/'
        entries.append(f"""<div class="rec-instrument">
        <div><a href="{url}" target="_blank" rel="noopener noreferrer" aria-label="{symbol} on Zerodha">{symbol} ↗</a>
        <span class="rec-exchange">NSE · ETF</span>
        <div class="rec-fullname">{name}</div></div>
        <span class="rec-tag">{label}</span></div>""")
    st.html(f"""<div class="rec-broker">
    <div class="rec-top"><b>Which funds are we tracking?</b><a href="https://kite.zerodha.com/" target="_blank" rel="noopener noreferrer">Zerodha Kite ↗</a></div>
    <div class="rec-hint">Search the bold symbol in Kite and select the NSE listing. Both are exchange-traded funds (ETFs).</div>
    {''.join(entries)}</div>""")


def fund_icon(index):
    color='#5ce2bf' if index==0 else '#ffcf71'
    icon=f'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round">{ICONS[index]}</svg>'
    return svg_image(icon,'fund-symbol')


def cards(orders,example=False):
    html='<div class="rec-grid">'
    for line in orders['lines']:
        j=line['index']
        q=line['units']
        action='Example' if example else ('Buy' if q>0 else 'Sell' if q<0 else 'No order')
        extra='' if example else f" · Held in simulation {line['held']}"
        html+=f"""<div class="rec-fund {'rec-gold' if j else ''}"><div class="rec-top">
        <b><span class="rec-icon">{fund_icon(j)}</span>{SYMBOLS[j]}</b>
        <span class="rec-tag">{action}</span></div>
        <div class="rec-hint">{DESCRIPTIONS[j]}</div>
        <div class="rec-row"><strong>{abs(q)} {'unit' if abs(q)==1 else 'units'}</strong>
        <strong>{rupees(line['amount'])}</strong></div>
        <div class="rec-hint">{rupees(line['price'])} per unit{extra}</div></div>"""
    items=[('Purchases',orders['buys'])]
    if orders['sales']:
        items.insert(0,('Sales',orders['sales']))
    items.extend([('Estimated charges',orders['fees']),('Cash left',orders['cash'])])
    html+='</div><div class="rec-total">'+''.join(f'<div><span>{label}</span><b>{rupees(value)}</b></div>' for label,value in items)+'</div>'
    st.html(html)
    if orders.get('capped') or any(line['limited'] for line in orders['lines']):
        st.caption('Cash or trading volume limits the number of units shown.')


def calculator(info):
    st.markdown('**Practice with a budget**')
    st.caption('Example only. Start with cash and no holdings. Changing this amount never places an order or changes the paper account.')
    w=info['weights']
    a,b=st.columns([2,3],vertical_alignment='bottom')
    budget=a.number_input('Practice budget (₹)',min_value=1,max_value=10000000,value=10000,
                          step=1000,key='practice_budget')
    b.caption(f"Example split · {w[0]:.0%} shares · {w[1]:.0%} gold · {1-sum(w):.0%} cash. Whole units and fees can leave extra cash.")
    orders=rec.practice(info['prices'],info['med'],budget,w)
    cards(orders,True)
    if any(not r['units'] for r in orders['lines']):
        st.caption('The example cannot fit both funds at this budget. Unused money stays in cash.')
    loss=(orders['buys']*.10)+orders['fees']
    st.caption(f"If both funds fell 10%, this example would lose about {rupees(loss)} including purchase charges, before selling costs. Losses can be larger.")


@st.fragment(run_every='30s')
def panel():
    default = 'Individual stocks' if st.query_params.get('asset')=='stocks' else 'ETFs'
    choice = st.segmented_control('What to review', ['ETFs','Individual stocks'], default=default,
                                  required=True, key='recommend_kind', label_visibility='collapsed')
    if choice=='Individual stocks':
        from desk.stock_plan_view import show
        show()
        st.button('Back to Portfolio desk',icon=':material/arrow_back:',key='rec_back',on_click=goto,args=(HOME,))
        return
    from desk.v81_view import watch
    try:
        worker=watch()
        data=rec.current(worker.allowed() and worker.active())
    except (OSError,ValueError,TypeError,IndexError,KeyError,ArithmeticError):
        data=dict(status='Wait',reason='The latest prices or strategy records could not be verified.',
                  when='Wait for verification. See Market data checks in Portfolio desk → Results.')
    headline(data)
    platform(data)
    if 'day' in data:
        st.caption('Verified NSE close · '+rec.date_label(data['day'])+' · Prices can change at the next open. No live quotes or broker orders.')
        if 'orders' in data:
            st.markdown('**Next paper orders**')
            st.caption('The ₹1,00,000 simulation sells first. Quantities are estimates at the last close. Actual simulated fills and charges depend on the opening price.')
            cards(data['orders'])
        if data['fills']:
            st.markdown('**Last simulated trades**')
            for item in data['fills']:
                st.write(f"{'Bought' if item['units']>0 else 'Sold'} {abs(item['units'])} units of {item['symbol'].split('.')[0]} at {rupees(item['price'])} per unit on {rec.date_label(item['day'])}.")
        if any(data['held']) and 'orders' not in data:
            st.caption('Paper holdings at the verified close · '+ ' · '.join(f"{v} {s}" for v,s in zip(data['held'],SYMBOLS)))
        if data['status']=='Wait' and not any(data['held']):
            calculator(data)
        else:
            with st.expander('Try a practice budget'):
                calculator(data)
    from desk.v92_view import show as v92_research
    v92_research()
    with st.expander('How to find these funds in Zerodha Kite'):
        st.write('1. Open [Zerodha Kite](https://kite.zerodha.com/) and find the search box in your watchlist.')
        st.write('2. Search for NIFTYBEES or GOLDBEES. Match the NSE exchange and fund name shown above. You can add both to your watchlist.')
        st.write('3. Read the action beside each fund. Watch only means no trade. Practice units are examples. The links open fund information and do not send orders.')
        st.markdown('[Kite search guide](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-mw/articles/search-for-stocks-mf-ipo-gsec) · [Broker charges](https://zerodha.com/charges/)')
    with st.expander('How to read this plan'):
        st.write('An ETF is a fund traded in units like a share. NIFTYBEES follows Indian shares and GOLDBEES follows gold. Both can lose value.')
        st.write('Wait means no new order. Hold means the paper portfolio keeps what it owns. Buy and sell show estimated changes to the simulated holdings.')
        st.write('Shock Defense usually targets 70% shares and 30% gold. During a severe market decline it can move to 40% shares, 40% gold and 20% cash. More gold and cash can reduce some losses and also miss gains.')
        st.write('After 5 PM IST on trading days the dashboard checks closing prices. A plan is shown until 9 AM IST on the next scheduled trading day. After that, wait for the verified result. Keep the computer awake and the dashboard running.')
        st.caption('Research only. Consistent profits are unproven. Examples exclude personal taxes. Actual broker charges may differ.')
        st.markdown('[NSE calendar](https://www.nseindia.com/resources/exchange-communication-holidays) · [Nifty fund](https://mf.nipponindiaim.com/FundsAndPerformance/Pages/NipponIndia-ETF-Nifty-50-BeES.aspx) · [Gold fund](https://mf.nipponindiaim.com/FundsAndPerformance/Pages/NipponIndia-ETF-Gold-BeES.aspx)')
    st.button('Back to Portfolio desk',icon=':material/arrow_back:',key='rec_back',on_click=goto,args=(HOME,))
