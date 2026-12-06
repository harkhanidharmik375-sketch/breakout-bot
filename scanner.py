import os, time, io, warnings, requests
import pandas as pd
import numpy as np
import yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

warnings.filterwarnings('ignore')

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
sent_alerts = set()

# Aapke high-conviction gems (Jo Nifty 500 ke bahar bhi ho sakte hain)
CUSTOM_GEMS = [
    "SYNCOMF.NS", "CUPID.NS", "GREAVESCOT.NS", "DPABHUSHAN.NS",
    "RATNAVEER.NS", "IGIL.NS", "PCJEWELLER.NS", "LEMONTREE.NS",
    "KITEX.NS", "HDFCBANK.NS", "STYLEBAAZA.NS", "J&KBANK.NS",
    "THOMASCOOK.NS", "ZENTEC.NS", "TDPOWERSYS.NS", "BSE.NS",
    "INDOMIM.NS", "AUGMONT.NS", "ZETWERK.NS"
]

def get_ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)

def send_telegram(msg):
    if not BOT_TOKEN or not CHAT_ID:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"},
            timeout=10
        )
    except Exception:
        pass

def get_news(sym):
    try:
        url = f"https://news.google.com/rss/search?q={sym}+stock+NSE&hl=en-IN&gl=IN&ceid=IN:en"
        items = ET.fromstring(requests.get(url, timeout=4).content).findall('.//item')[:2]
        return " | ".join([i.find('title').text.split(' - ')[0][:55] for i in items]) or "Order Block FVG Bounce"
    except Exception:
        return "SMC FVG + OB Reversal"

def get_universe():
    base_list = []
    try:
        r = requests.get(
            "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10
        )
        base_list = [f"{s}.NS" for s in pd.read_csv(io.StringIO(r.text))['Symbol'].dropna() if "DUMMY" not in s and "BAGMANE" not in s]
    except Exception:
        base_list = []
    # Merge Nifty 500 + Custom Gems without duplicates
    return list(dict.fromkeys(CUSTOM_GEMS + base_list))

def build_daily_map(stocks):
    """Downloads 6 months Daily data once at startup to calculate exact 50 EMA & Stage-2 Bull Status"""
    daily_cache = {}
    for k in range(0, len(stocks), 80):
        batch = stocks[k:k+80]
        try:
            data = yf.download(tickers=batch, period="6mo", interval="1d", group_by="ticker", threads=True, progress=False, timeout=25)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch) > 1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    if len(df) < 55:
                        continue
                    df.index = pd.to_datetime(df.index).tz_localize(None).date
                    e20 = df['Close'].ewm(span=20, adjust=False).mean()
                    e50 = df['Close'].ewm(span=50, adjust=False).mean()
                    c = df['Close']
                    
                    # Map each date to PREVIOUS completed day's indicators (Non-repainting [1] lookback)
                    d_map = {}
                    dates = list(df.index)
                    for idx in range(1, len(dates)):
                        d_close_prev = float(c.iloc[idx - 1])
                        d_e20_prev = float(e20.iloc[idx - 1])
                        d_e50_prev = float(e50.iloc[idx - 1])
                        is_s2 = (d_close_prev > d_e50_prev) and (d_e20_prev >= d_e50_prev * 0.995)
                        d_map[dates[idx]] = (is_s2, d_e50_prev)
                    
                    # Also store latest completed daily bar for today's live trading date
                    last_c = float(c.iloc[-1])
                    last_e20 = float(e20.iloc[-1])
                    last_e50 = float(e50.iloc[-1])
                    today_s2 = (last_c > last_e50) and (last_e20 >= last_e50 * 0.995)
                    d_map["TODAY_LIVE"] = (today_s2, last_e50)
                    daily_cache[sym] = d_map
                except Exception:
                    continue
        except Exception:
            continue
    return daily_cache

def evaluate_apex_titan_master(df, d_map):
    if len(df) < 60 or not d_map:
        return None

    closes = df['Close'].values.astype(float)
    opens = df['Open'].values.astype(float)
    highs = df['High'].values.astype(float)
    lows = df['Low'].values.astype(float)
    vols = df['Volume'].values.astype(float)

    if not (8 <= closes[-1] <= 10000) or np.mean(vols[-20:] * closes[-20:]) < 1000000:
        return None

    e20 = df['Close'].ewm(span=20, adjust=False).mean().values
    e50 = df['Close'].ewm(span=50, adjust=False).mean().values
    v_sma = df['Volume'].rolling(20).mean().values

    hl = df['High'] - df['Low']
    hc = (df['High'] - df['Close'].shift(1)).abs()
    lc = (df['Low'] - df['Close'].shift(1)).abs()
    atr = pd.concat([hl, hc, lc], axis=1).max(axis=1).ewm(alpha=1/14, adjust=False).mean().values

    fvg_top, fvg_bot, ob_floor = np.nan, np.nan, np.nan
    pos_state, last_exit, entry_p, struct_sl, peak_high, profit_stage = 0, -100, 0.0, 0.0, 0.0, 0

    target_idx = len(df) - 2 if len(df) >= 2 else len(df) - 1
    triggered_now, trigger_data = False, None

    today_ist = get_ist_now().date()
    dates_idx = pd.to_datetime(df.index).tz_localize(None).date

    for i in range(52, target_idx + 1):
        c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
        c1, o1, h1, l1, v1 = closes[i-1], opens[i-1], highs[i-1], lows[i-1], vols[i-1]
        c2, o2, h2, l2 = closes[i-2], opens[i-2], highs[i-2], lows[i-2]

        if np.isnan(v_sma[i]) or np.isnan(v_sma[i-1]) or v_sma[i-1] == 0:
            continue

        # 1. Exact Daily Macro Shield Lookup
        bar_date = dates_idx[i]
        if bar_date in d_map:
            daily_s2, d_ema50 = d_map[bar_date]
        elif bar_date >= today_ist and "TODAY_LIVE" in d_map:
            daily_s2, d_ema50 = d_map["TODAY_LIVE"]
        else:
            daily_s2, d_ema50 = d_map.get("TODAY_LIVE", (True, c))

        daily_stretch = ((c - d_ema50) / d_ema50) * 100.0 if d_ema50 > 0 else 0.0
        macro_safe = daily_stretch <= 28.0

        # 2. True Macro Displacement & FVG (Min 1.35% Candle + 1.95x Vol)
        min_body_pct = ((c1 - o1) / o1) * 100.0 if o1 > 0 else 0.0
        is_disp = (c1 > o1) and (min_body_pct >= 1.35) and (v1 >= v_sma[i-1] * 1.95)
        has_fvg = (l > h2) and is_disp

        if has_fvg:
            fvg_top, fvg_bot = l, h2
            if c2 < o2:
                ob_floor = l2
        else:
            if not np.isnan(fvg_bot) and c < fvg_bot:
                fvg_top, fvg_bot = np.nan, np.nan
            if not np.isnan(ob_floor) and c < ob_floor:
                ob_floor = np.nan

        # 3. Rejection Wick Filter & Entry Check
        no_upper_wick = (h - c) <= ((h - l) * 0.35) if (h - l) > 0 else True
        inside_mit = (not np.isnan(fvg_top)) and (not np.isnan(ob_floor)) and (l <= fvg_top) and (c >= ob_floor)
        bull_bounce = (c > o) and (c > c1) and (c > e20[i]) and no_upper_wick
        can_enter = (i - last_exit >= 20)

        master_buy = daily_s2 and macro_safe and can_enter and inside_mit and bull_bounce and (not np.isnan(ob_floor))
        titan_buy = master_buy and (pos_state == 0)

        # 4. Risk Management & Trailing State Machine
        cur_atr = atr[i]
        raw_ob_floor = ob_floor - (0.2 * cur_atr) if not np.isnan(ob_floor) else (l - (0.2 * cur_atr))
        hard_capped_sl = max(raw_ob_floor, c * 0.975)

        cur_high = max(peak_high, h) if pos_state == 1 else h
        trade_gain = ((cur_high - entry_p) / entry_p) * 100.0 if (pos_state == 1 and entry_p > 0) else 0.0

        calc_tier = 3 if trade_gain >= 12.0 else (2 if trade_gain >= 7.0 else (1 if trade_gain >= 3.5 else 0))
        next_tier = max(profit_stage, calc_tier) if pos_state == 1 else 0

        be_cand = entry_p * 1.008 if next_tier == 1 else (entry_p * 1.040 if next_tier == 2 else (entry_p * 1.080 if next_tier >= 3 else struct_sl))
        struct_trail = np.min(lows[max(0, i-5):i+1]) - (0.2 * cur_atr)
        valid_trail = struct_trail if (struct_trail > struct_sl and struct_trail < c) else struct_sl
        next_sl = max(struct_sl, max(be_cand, valid_trail)) if pos_state == 1 else hard_capped_sl

        trend_dead = (pos_state == 1) and (c < struct_sl) and (c < e50[i])
        sl_breached = (pos_state == 1) and (l <= struct_sl)
        is_exit = (pos_state == 1) and (trend_dead or sl_breached)

        if titan_buy:
            pos_state, entry_p, peak_high, profit_stage, struct_sl = 1, c, h, 0, hard_capped_sl
            fvg_top = np.nan
            if i == target_idx:
                triggered_now = True
                proj_target = c + (3.2 * (c - hard_capped_sl))
                trigger_data = (c, hard_capped_sl, ob_floor, fvg_bot, v / v_sma[i], proj_target, str(df.index[i]))
        elif is_exit:
            pos_state, last_exit, entry_p, peak_high, profit_stage, struct_sl = 0, i, 0.0, 0.0, 0, 0.0
        else:
            if pos_state == 1:
                peak_high = cur_high
                profit_stage = next_tier
                struct_sl = next_sl

    return trigger_data if triggered_now else None

def scan_cycle(active_stocks, daily_cache):
    for k in range(0, len(active_stocks), 50):
        batch = active_stocks[k:k+50]
        try:
            data = yf.download(tickers=batch, period="25d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=20)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch) > 1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    res = evaluate_apex_titan_master(df, daily_cache.get(sym))
                    if res:
                        c, sl, ob_f, fvg_b, vx, tgt, ts = res
                        alert_key = f"{sym}_{ts}"
                        if alert_key in sent_alerts:
                            continue
                        sent_alerts.add(alert_key)
                        clean_s = sym.replace(".NS", "")
                        risk_pct = round(((c - sl) / c) * 100, 2)
                        msg = (
                            f"💎 *APEX TITAN MASTER BUY* 💎\n\n"
                            f"📌 *Stock:* `{clean_s}`\n"
                            f"💰 *Entry CMP:* ₹{round(c, 2)}\n"
                            f"🟦 *Order Block Floor:* ₹{round(ob_f, 2)}\n"
                            f"🛑 *Hard Capped SL:* ₹{round(sl, 2)} (-{risk_pct}%)\n"
                            f"🔵 *+3.5% Profit Shield:* ₹{round(c * 1.035, 2)}\n"
                            f"🎯 *Projected Blast Box:* ₹{round(tgt, 2)}\n"
                            f"📊 *Volume:* {round(vx, 1)}x | ⏱️ *Candle:* {ts[11:16]}\n"
                            f"📰 *News:* {get_news(clean_s)}"
                        )
                        send_telegram(msg)
                except Exception:
                    continue
        except Exception:
            continue

if __name__ == "__main__":
    all_stocks = get_universe()
    daily_cache = build_daily_map(all_stocks)
    
    # Filter live scan strictly to stocks passing TODAY's Stage-2 Bull & Macro Safe filter (3x Faster!)
    active_stocks = [
        sym for sym in all_stocks
        if sym in daily_cache and daily_cache[sym].get("TODAY_LIVE", (False, 0))[0]
    ]
    
    start_t = time.time()
    send_telegram(
        f"🚀 *Apex Titan Master Bot LIVE!*\n"
        f"Total Universe: {len(all_stocks)} | Today Stage-2 Qualified: *{len(active_stocks)} stocks*\n"
        f"Har 15m candle close par 1:1 exact alert milega!"
    )

    while True:
        ist = get_ist_now()
        if (ist.hour > 15) or (ist.hour == 15 and ist.minute >= 32) or (time.time() - start_t >= 12000):
            print("Session complete cleanly.")
            break
        # Active Market Hours Check (09:15 AM to 03:30 PM IST)
        if (ist.hour > 9) or (ist.hour == 9 and ist.minute >= 16):
            scan_cycle(active_stocks, daily_cache)
        time.sleep(35)
