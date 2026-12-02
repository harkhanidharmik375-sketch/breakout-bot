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
        return " | ".join([i.find('title').text.split(' - ')[0][:50] for i in items]) or "Institutional Order Block Bounce"
    except: return "SMC V5.0 Institutional Setup"

def get_universe():
    try:
        r = requests.get("https://archives.nseindia.com/content/indices/ind_nifty500list.csv", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        return [f"{s}.NS" for s in pd.read_csv(io.StringIO(r.text))['Symbol'].dropna() if "DUMMY" not in s and "BAGMANE" not in s]
    except: return ["KALYANKJIL.NS", "CUPID.NS", "INDOMIM.NS", "ESCORTS.NS", "BEL.NS", "MAHABANK.NS", "RAYMOND.NS", "TARIL.NS"]

def evaluate_apex_v5_0(df, ist_naive):
    if len(df) < 120: return None
    
    # Convert timestamps cleanly to IST
    if df.index.tz is not None:
        df_ist_idx = df.index.tz_convert('Asia/Kolkata').tz_localize(None)
    else:
        df_ist_idx = df.index

    # 1-Hour HTF Anchor
    htf_c = df['Close'].resample('1h', origin='start').last().dropna()
    if len(htf_c) >= 50:
        htf_e50 = htf_c.ewm(span=50, adjust=False).mean()
        htf_bull = (htf_c > htf_e50).shift(1).fillna(True).reindex(df.index, method='ffill').fillna(True).values
    else:
        htf_bull = np.ones(len(df), dtype=bool)

    closes = df['Close'].values.astype(float)
    opens  = df['Open'].values.astype(float)
    highs  = df['High'].values.astype(float)
    lows   = df['Low'].values.astype(float)
    vols   = df['Volume'].values.astype(float)

    e20   = df['Close'].ewm(span=20, adjust=False).mean().values
    e50   = df['Close'].ewm(span=50, adjust=False).mean().values
    v_sma = df['Volume'].rolling(20).mean().values

    hl  = df['High'] - df['Low']
    hc  = (df['High'] - df['Close'].shift(1)).abs()
    lc  = (df['Low'] - df['Close'].shift(1)).abs()
    atr = pd.concat([hl, hc, lc], axis=1).max(axis=1).ewm(alpha=1/14, adjust=False).mean().values

    # Squeeze Check (Bollinger Width)
    bb_basis   = df['Close'].rolling(20).mean().values
    bb_dev     = 2.0 * df['Close'].rolling(20).std().values
    bb_width   = (bb_dev * 2) / bb_basis
    bb_w_sma   = pd.Series(bb_width).rolling(30).mean().values
    is_sq_arr  = bb_width < (bb_w_sma * 0.90)

    # Anti-Turtle Filter: Minimum ₹25 Lakh average 15m turnover & Price Range
    if not (40 < closes[-1] < 15000) or np.mean(vols[-20:] * closes[-20:]) < 2500000:
        return None

    ob_top, ob_bot = np.nan, np.nan
    fvg_roof, fvg_floor = np.nan, np.nan
    state, last_exit, entry_p, trail_sl = 0, -100, 0.0, 0.0
    last_sweep_bar, last_fvg_bar, last_sq_bar = -100, -100, -100
    is_be, profit_locked = False, False

    # Smart Closed-Candle Target Selection
    last_dt = df_ist_idx[-1]
    if (ist_naive - last_dt).total_seconds() < 880:
        target_idx = len(df) - 2
    else:
        target_idx = len(df) - 1
        
    if target_idx < 55: return None

    triggered_now, trigger_data = False, None

    for i in range(55, target_idx + 1):
        c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
        c1, o1, h1, l1 = closes[i-1], opens[i-1], highs[i-1], lows[i-1]
        if np.isnan(v_sma[i]) or v_sma[i] == 0: continue

        # Order Block
        if (c1 < o1) and (c > h1) and (v > v_sma[i] * 1.35):
            ob_top, ob_bot = h1, l1
        elif not np.isnan(ob_bot) and c < ob_bot:
            ob_top, ob_bot = np.nan, np.nan

        # Weapon 1: Liquidity Sweep
        recent_low = np.min(lows[max(0, i-10):i])
        is_sweep = (l < recent_low) and (c > recent_low)
        if is_sweep: last_sweep_bar = i
        sweep_recent = (i - last_sweep_bar) <= 6

        # Weapon 2: Bullish FVG (Zero Memory Leak)
        fvg_gap = ((l - highs[i-2]) / c) * 100
        is_fvg = (l > highs[i-2]) and (fvg_gap >= 0.15) and (c1 > o1) and (vols[i-1] > v_sma[i-1] * 1.2)
        if is_fvg:
            fvg_roof, fvg_floor = l, highs[i-2]
            last_fvg_bar = i
        elif not np.isnan(fvg_floor) and c < fvg_floor:
            fvg_roof, fvg_floor = np.nan, np.nan
        fvg_defended = (not np.isnan(fvg_roof)) and (l <= fvg_roof) and (c >= fvg_floor)
        fvg_recent = ((i - last_fvg_bar) <= 6) or fvg_defended

        # Weapon 3: Volatility Squeeze
        if not np.isnan(is_sq_arr[i]) and is_sq_arr[i]:
            last_sq_bar = i
        squeeze_past = (i - last_sq_bar) <= 10

        inside_ob = (not np.isnan(ob_top)) and (not np.isnan(ob_bot)) and (l <= ob_top) and (c >= ob_bot)
        rev_bar   = (c > o) and (c > c1)
        trend_15  = (c > e50[i]) and (e20[i] > e50[i])
        vol_ok    = v > (v_sma[i] * 1.15)

        s_low = lows[i-7] if (i >= 14 and lows[i-7] == np.min(lows[i-14:i+1])) else np.nan
        cur_atr = atr[i]
        min_risk = max(1.8 * cur_atr, c * 0.022)
        calc_sl = max(min(ob_bot * 0.99, c - min_risk) if not np.isnan(ob_bot) else (c - min_risk), c * 0.962)

        be_reached = (state == 1) and (not is_be) and (h >= entry_p * 1.022)
        new_hl     = (state == 1) and (not np.isnan(s_low)) and (s_low * 0.995 > trail_sl) and (s_low > entry_p * 1.01)
        in_runner  = (state == 1) and (h >= entry_p * 1.055)
        wide_floor = np.max(highs[max(0, i-14):i+1]) - (3.5 * cur_atr)

        bear_disp = (c < o) and (c < l1) and (v > v_sma[i] * 1.3)
        in_prof   = is_be or profit_locked
        conf_down = (state == 1) and ((c < trail_sl and c < e20[i]) or (c < entry_p and l <= trail_sl) or (in_prof and c < e50[i] and bear_disp))

        can_enter = (state == 0) and (i - last_exit >= 12)
        smc_entry = can_enter and htf_bull[i] and trend_15 and inside_ob and rev_bar and vol_ok and (not np.isnan(ob_bot))

        # Ultra Confluence Calculation
        ultra_confl = (is_sweep or sweep_recent) and (is_fvg or fvg_recent)
        is_ultra = smc_entry and (ultra_confl or (v > v_sma[i] * 2.2 and squeeze_past))

        cand_floor = max(trail_sl, entry_p * 1.003 if be_reached else 0.0, s_low * 0.995 if new_hl else 0.0, wide_floor if in_runner else 0.0)

        if smc_entry:
            state, entry_p, is_be, profit_locked, trail_sl = 1, c, False, False, calc_sl
            if i == target_idx:
                # 1. Verify Candle is from TODAY (Kills 9:18 AM yesterday noise!)
                candle_dt = df_ist_idx[i]
                if candle_dt.date() == ist_naive.date():
                    # 2. Candle Quality Anti-Trap Check (No >40% upper wick, No >4.5% bloated spike)
                    wick_ratio = (h - c) / (h - l) if (h - l) > 0 else 0
                    body_pct   = (c - o) / o
                    if wick_ratio <= 0.40 and body_pct <= 0.045:
                        triggered_now = True
                        tags = []
                        if is_sweep or sweep_recent: tags.append("Sweep✅")
                        if is_fvg or fvg_recent: tags.append("FVG✅")
                        if squeeze_past: tags.append("Squeeze✅")
                        tag_str = " | ".join(tags) if tags else "OB Retest"
                        trigger_data = (is_ultra, c, calc_sl, v / v_sma[i], ob_bot, ob_top, candle_dt.strftime("%H:%M"), tag_str)
        elif conf_down:
            state, last_exit, entry_p, is_be, profit_locked, trail_sl = 0, i, 0.0, False, False, 0.0
        else:
            if be_reached: is_be = True
            if new_hl or in_runner: profit_locked = True
            if state == 1: trail_sl = cand_floor

    return trigger_data if triggered_now else None

def scan_cycle(stocks, ist_naive):
    for k in range(0, len(stocks), 50):
        batch = stocks[k:k+50]
        try:
            data = yf.download(tickers=batch, period="25d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=20)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch)>1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    res = evaluate_apex_v5_0(df, ist_naive)
                    if res:
                        is_ultra, c, sl, vx, ob_b, ob_t, ts, tag_str = res
                        alert_key = f"{sym}_{ts}_{ist_naive.date()}"
                        if alert_key in sent_alerts: continue
                        sent_alerts.add(alert_key)
                        clean_s = sym.replace(".NS", "")
                        
                        if is_ultra:
                            header = "🚀🚀 *APEX V5.0 ULTRA BLAST GEM* 🚀🚀"
                        else:
                            # Standard buy sirf tab bhejega jab volume >= 1.5x ho
                            if vx < 1.5: continue
                            header = "💎 *APEX SMC V5.0 BUY* 💎"

                        msg = (
                            f"{header}\n\n"
                            f"📌 *Stock:* `{clean_s}`\n"
                            f"🔥 *Weapons:* `{tag_str}`\n"
                            f"💰 *Entry CMP:* `₹{round(c,2)}`\n"
                            f"🟦 *Order Block:* `₹{round(ob_b,1)} - ₹{round(ob_t,1)}`\n"
                            f"🛑 *Initial Red SL:* `₹{round(sl,2)}` (-{round((c-sl)/c*100,1)}%)\n"
                            f"🔵 *Blue Breakeven:* `₹{round(c*1.022,2)}` (+2.2%)\n"
                            f"📊 *Volume:* `{round(vx,1)}x` | ⏱️ *Candle:* `{ts}`\n"
                            f"📰 *News:* {get_news(clean_s)}"
                        )
                        send_telegram(msg)
                except: continue
        except: continue

if __name__ == "__main__":
    stocks = get_universe()
    start_t = time.time()
    send_telegram(f"🚀 *Apex V5.0 ULTRA BLAST Cloud Scanner LIVE!*\n{len(stocks)} stocks har minute scan honge (Sweep + FVG + Squeeze Active)!")
    while True:
        ist_now = get_ist_now()
        ist_naive = ist_now.replace(tzinfo=None)
        if (ist_naive.hour > 15) or (ist_naive.hour == 15 and ist_naive.minute >= 32) or (time.time() - start_t >= 11700):
            print("Session complete cleanly.")
            break
        scan_cycle(stocks, ist_naive)
        time.sleep(40)
