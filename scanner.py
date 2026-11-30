import os, time, io, warnings, requests, pandas as pd, numpy as np, yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
warnings.filterwarnings('ignore')

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
sent_alerts = set()

def get_ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)

def send_telegram(msg):
    if not BOT_TOKEN or not CHAT_ID: return
    try: requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"}, timeout=10)
    except: pass

def get_news(sym):
    try:
        items = ET.fromstring(requests.get(f"https://news.google.com/rss/search?q={sym}+stock+NSE&hl=en-IN&gl=IN&ceid=IN:en", timeout=4).content).findall('.//item')[:2]
        return " | ".join([i.find('title').text.split(' - ')[0][:50] for i in items]) or "Order Block Liquidity Bounce"
    except: return "SMC Order Block Reversal"

def get_universe():
    try:
        r = requests.get("https://archives.nseindia.com/content/indices/ind_nifty500list.csv", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return [f"{s}.NS" for s in pd.read_csv(io.StringIO(r.text))['Symbol'].dropna() if "DUMMY" not in s and "BAGMANE" not in s]
    except: return ["STYLEBAAZA.NS", "J&KBANK.NS", "GREAVESCOT.NS", "WELSPUNLIV.NS", "HDFCBANK.NS", "INDUSINDBK.NS", "SGMART.NS"]

def evaluate_apex_v4_1(df):
    if len(df) < 120: return None
    # 1. Resample 1H for exact htfBullish (non-repainting closed 1H bar)
    htf_c = df['Close'].resample('1h', origin='start').last().dropna()
    if len(htf_c) >= 50:
        htf_e50 = htf_c.ewm(span=50, adjust=False).mean()
        htf_bull = (htf_c > htf_e50).shift(1).fillna(True).reindex(df.index, method='ffill').fillna(True).values
    else:
        htf_bull = np.ones(len(df), dtype=bool)

    closes = df['Close'].values.astype(float)
    opens = df['Open'].values.astype(float)
    highs = df['High'].values.astype(float)
    lows = df['Low'].values.astype(float)
    vols = df['Volume'].values.astype(float)

    e20 = df['Close'].ewm(span=20, adjust=False).mean().values
    e50 = df['Close'].ewm(span=50, adjust=False).mean().values
    v_sma = df['Volume'].rolling(20).mean().values

    hl = df['High'] - df['Low']
    hc = (df['High'] - df['Close'].shift(1)).abs()
    lc = (df['Low'] - df['Close'].shift(1)).abs()
    atr = pd.concat([hl, hc, lc], axis=1).max(axis=1).ewm(alpha=1/14, adjust=False).mean().values

    # Check liquidity (avg 15m turnover >= 15L)
    if not (40 < closes[-1] < 15000) or np.mean(vols[-20:] * closes[-20:]) < 1500000:
        return None

    # Exact Bar-by-Bar Apex V4.1 State Machine
    ob_top, ob_bot = np.nan, np.nan
    state, last_exit, entry_p, trail_sl = 0, -100, 0.0, 0.0
    is_be, profit_locked = False, False

    # Evaluate up to just-closed 15m candle (len-2) or latest candle if market just closed
    target_idx = len(df) - 2 if len(df) >= 2 else len(df) - 1
    triggered_now = False
    trigger_data = None

    for i in range(55, target_idx + 1):
        c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
        c1, o1, h1, l1 = closes[i-1], opens[i-1], highs[i-1], lows[i-1]
        if np.isnan(v_sma[i]) or v_sma[i] == 0: continue

        if (c1 < o1) and (c > h1) and (v > v_sma[i] * 1.35):
            ob_top, ob_bot = h1, l1
        elif not np.isnan(ob_bot) and c < ob_bot:
            ob_top, ob_bot = np.nan, np.nan

        inside_ob = (not np.isnan(ob_top)) and (not np.isnan(ob_bot)) and (l <= ob_top) and (c >= ob_bot)
        rev_bar = (c > o) and (c > c1)
        trend_15 = (c > e50[i]) and (e20[i] > e50[i])
        vol_ok = v > (v_sma[i] * 1.15)

        s_low = lows[i-7] if (i >= 14 and lows[i-7] == np.min(lows[i-14:i+1])) else np.nan
        cur_atr = atr[i]
        min_risk = max(1.8 * cur_atr, c * 0.022)
        calc_sl = max(min(ob_bot * 0.99, c - min_risk) if not np.isnan(ob_bot) else (c - min_risk), c * 0.962)

        be_reached = (state == 1) and (not is_be) and (h >= entry_p * 1.022)
        new_hl = (state == 1) and (not np.isnan(s_low)) and (s_low * 0.995 > trail_sl) and (s_low > entry_p * 1.01)
        in_runner = (state == 1) and (h >= entry_p * 1.055)
        wide_floor = np.max(highs[max(0, i-14):i+1]) - (3.5 * cur_atr)

        bear_disp = (c < o) and (c < l1) and (v > v_sma[i] * 1.3)
        in_prof = is_be or profit_locked
        conf_down = (state == 1) and ((c < trail_sl and c < e20[i]) or (c < entry_p and l <= trail_sl) or (in_prof and c < e50[i] and bear_disp))

        can_enter = (state == 0) and (i - last_exit >= 12)
        smc_entry = can_enter and htf_bull[i] and trend_15 and inside_ob and rev_bar and vol_ok and (not np.isnan(ob_bot))

        cand_floor = max(trail_sl, entry_p * 1.003 if be_reached else 0.0, s_low * 0.995 if new_hl else 0.0, wide_floor if in_runner else 0.0)

        if smc_entry:
            state, entry_p, is_be, profit_locked, trail_sl = 1, c, False, False, calc_sl
            if i == target_idx:
                triggered_now = True
                trigger_data = (c, calc_sl, v / v_sma[i], ob_bot, ob_top, str(df.index[i]))
        elif conf_down:
            state, last_exit, entry_p, is_be, profit_locked, trail_sl = 0, i, 0.0, False, False, 0.0
        else:
            if be_reached: is_be = True
            if new_hl or in_runner: profit_locked = True
            if state == 1: trail_sl = cand_floor

    return trigger_data if triggered_now else None

def scan_cycle(stocks):
    for k in range(0, len(stocks), 50):
        batch = stocks[k:k+50]
        try:
            data = yf.download(tickers=batch, period="25d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=20)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch)>1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    res = evaluate_apex_v4_1(df)
                    if res:
                        c, sl, vx, ob_b, ob_t, ts = res
                        alert_key = f"{sym}_{ts}"
                        if alert_key in sent_alerts: continue
                        sent_alerts.add(alert_key)
                        clean_s = sym.replace(".NS", "")
                        msg = (
                            f"💎 *APEX SMC V4.1 LIVE BUY* 💎\n\n"
                            f"📌 *Stock:* `{clean_s}`\n"
                            f"💰 *Entry CMP:* `₹{round(c,2)}`\n"
                            f"🟦 *Order Block:* `₹{round(ob_b,1)} - ₹{round(ob_t,1)}`\n"
                            f"🛑 *Initial Red SL:* `₹{round(sl,2)}` (-{round((c-sl)/c*100,1)}%)\n"
                            f"🔵 *Blue Breakeven:* `₹{round(c*1.022,2)}` (+2.2%)\n"
                            f"📊 *Volume:* `{round(vx,1)}x` | ⏱️ *Candle:* `{ts[11:16]}`\n"
                            f"📰 *News:* {get_news(clean_s)}"
                        )
                        send_telegram(msg)
                except: continue
        except: continue

if __name__ == "__main__":
    stocks = get_universe()
    send_telegram(f"🚀 *Apex V4.1 Cloud Scanner LIVE!*\n{len(stocks)} stocks har minute cloud par scan honge (No browser needed!).")
    while True:
        ist = get_ist_now()
        if (ist.hour > 15) or (ist.hour == 15 and ist.minute >= 32):
            send_telegram("🔔 *Market Closed (3:30 PM).* Scanner aaj ke liye band ho raha hai.")
            break
        scan_cycle(stocks)
        time.sleep(40) # Full 500-stock scan ~every 60 seconds!
