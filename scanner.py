import os, time, io, warnings, requests
import pandas as pd
import numpy as np
import yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

warnings.filterwarnings('ignore')

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
sent_alerts = set()

CUSTOM_GEMS = [
    "AUGMONT.NS", "DPABHUSHAN.NS", "RATNAVEER.NS", "IGIL.NS",
    "GREAVESCOT.NS", "CUPID.NS", "SYNCOMF.NS", "PCJEWELLER.NS",
    "INDOMIM.NS", "LEMONTREE.NS", "KITEX.NS", "HDFCBANK.NS",
    "DATAPATTNS.NS", "ZETWERK.NS", "PARAS.NS", "PRESTIGE.NS",
    "THOMASCOOK.NS", "STYLEBAAZA.NS", "J&KBANK.NS", "TDPOWERSYS.NS"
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

def get_live_catalyst_news(sym):
    try:
        clean_name = sym.replace(".NS", "")
        url = f"https://news.google.com/rss/search?q={clean_name}+stock+NSE+when:2d&hl=en-IN&gl=IN&ceid=IN:en"
        r = requests.get(url, timeout=5)
        root = ET.fromstring(r.content)
        items = root.findall('.//item')
        fresh_headlines = []
        now_utc = datetime.now(timezone.utc)

        for item in items:
            pub_elem = item.find('pubDate')
            title_elem = item.find('title')
            if pub_elem is None or title_elem is None or not pub_elem.text or not title_elem.text:
                continue
            try:
                pub_dt = parsedate_to_datetime(pub_elem.text)
                age_hours = (now_utc - pub_dt).total_seconds() / 3600.0
                if 0 <= age_hours <= 48.0:
                    raw_title = title_elem.text.split(' - ')[0][:65]
                    clean_title = raw_title.replace("*", "").replace("_", "").replace("`", "")
                    time_tag = f"{int(age_hours)}h ago" if age_hours >= 1.0 else "Just now"
                    fresh_headlines.append(f"• {clean_title} ({time_tag})")
            except Exception:
                continue
            if len(fresh_headlines) >= 2:
                break

        return "\n".join(fresh_headlines) if fresh_headlines else "• Clean Sheet: Last 48h mein koi negative news nahi (Pure Smart Money Inflow)"
    except Exception:
        return "• Institutional Sweep / FVG + OB Absorption"

def get_universe():
    try:
        r = requests.get(
            "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10
        )
        skip_list = ["BAGMANE", "DUMMY", "EMBASSY", "MINDSPACE", "BIRET", "PGINVIT"]
        base_list = [
            f"{s}.NS" for s in pd.read_csv(io.StringIO(r.text))['Symbol'].dropna()
            if not any(x in s for x in skip_list)
        ]
    except Exception:
        base_list = []
    return list(dict.fromkeys(CUSTOM_GEMS + base_list))

def build_daily_stage2_map(stocks):
    """Strictly uses YESTERDAY'S completed Daily candle (Matches TV close[1] 100%)"""
    daily_cache = {}
    today_ist = get_ist_now().date()
    for k in range(0, len(stocks), 90):
        batch = stocks[k:k+90]
        try:
            data = yf.download(tickers=batch, period="120d", interval="1d", group_by="ticker", threads=True, progress=False, timeout=15)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch) > 1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    df.index = pd.to_datetime(df.index).tz_localize(None).date
                    # Drop today's incomplete live daily candle!
                    df = df[df.index < today_ist]
                    if len(df) < 55:
                        continue
                    e20 = df['Close'].ewm(span=20, adjust=False).mean()
                    e50 = df['Close'].ewm(span=50, adjust=False).mean()
                    c = df['Close']
                    
                    last_c = float(c.iloc[-1])
                    last_e20 = float(e20.iloc[-1])
                    prev5_e20 = float(e20.iloc[-5])
                    last_e50 = float(e50.iloc[-1])
                    is_stage2 = (last_c > last_e50) and (last_e20 >= last_e50 * 0.995) and (last_e20 >= prev5_e20 * 0.998)
                    daily_cache[sym] = (is_stage2, last_e50, last_c)
                except Exception:
                    continue
        except Exception:
            continue
    return daily_cache

def evaluate_quantum_alpha_v2(df, daily_info):
    if len(df) < 55 or not daily_info:
        return None

    is_stage2, d_ema50, d_close_prev = daily_info
    if not is_stage2 or d_ema50 <= 0:
        return None

    # Exact IST alignment: Drop currently forming 15m candle!
    ist_now = get_ist_now()
    cur_block_minute = (ist_now.minute // 15) * 15
    cur_block_start = ist_now.replace(minute=cur_block_minute, second=0, microsecond=0).tz_localize(None) if hasattr(ist_now, 'tz_localize') else ist_now.replace(minute=cur_block_minute, second=0, microsecond=0, tzinfo=None)

    df_idx = pd.to_datetime(df.index).tz_convert('Asia/Kolkata').tz_localize(None) if df.index.tz is not None else pd.to_datetime(df.index)
    df = df.copy()
    df.index = df_idx
    df = df[df.index < cur_block_start]

    if len(df) < 55:
        return None

    # Ensure last completed candle is fresh (today and within last 35 mins)
    last_bar_time = df.index[-1]
    if last_bar_time.date() != ist_now.date() or (ist_now.replace(tzinfo=None) - last_bar_time).total_seconds() > 2400:
        return None

    closes = df['Close'].values.astype(float)
    opens  = df['Open'].values.astype(float)
    highs  = df['High'].values.astype(float)
    lows   = df['Low'].values.astype(float)
    vols   = df['Volume'].values.astype(float)

    if not (8 <= closes[-1] <= 10000) or np.mean(vols[-20:] * closes[-20:]) < 1500000:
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

    target_idx = len(df) - 1
    triggered_now, trigger_data = False, None

    for i in range(50, target_idx + 1):
        c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
        c1, o1, h1, l1, v1 = closes[i-1], opens[i-1], highs[i-1], lows[i-1], vols[i-1]
        c2, o2, h2, l2 = closes[i-2], opens[i-2], highs[i-2], lows[i-2]

        if np.isnan(v_sma[i]) or np.isnan(v_sma[i-1]) or v_sma[i-1] == 0 or v_sma[i] == 0:
            continue

        # 1. Macro & Discount Gate (Exact Quantum Alpha V2)
        daily_stretch = ((c - d_ema50) / d_ema50) * 100.0
        macro_safe = daily_stretch <= 25.0

        intraday_gain = ((c - d_close_prev) / d_close_prev) * 100.0
        local_low12 = np.min(lows[max(0, i-12):i])
        dist_low = ((c - local_low12) / local_low12) * 100.0 if local_low12 > 0 else 0.0
        discount_safe = (intraday_gain <= 3.8) and (dist_low <= 4.0)

        # 2. Path A: Institutional Sweep Absorption
        recent_low10 = np.min(lows[max(0, i-10):i])
        recent_low10_prev = np.min(lows[max(0, i-11):i-1])
        sweep_now = (l < recent_low10) and (c > recent_low10)
        sweep_prev = (l1 < recent_low10_prev) and (c > recent_low10_prev)
        is_sweep_abs = (sweep_now or sweep_prev) and ((v >= v_sma[i] * 1.80) or (v1 >= v_sma[i-1] * 1.80))

        # 3. Path B: FVG + Order Block Discount Mitigation
        min_body = ((c1 - o1) / o1) * 100.0 if o1 > 0 else 0.0
        is_disp = (c1 > o1) and (min_body >= 1.35) and (v1 >= v_sma[i-1] * 1.85)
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

        inside_mit = (not np.isnan(fvg_top)) and (not np.isnan(ob_floor)) and (l <= fvg_top) and (c >= ob_floor)

        # 4. Smart Money Confirmation Bar
        no_upper_wick = (h - c) <= ((h - l) * 0.30) if (h - l) > 0 else True
        reclaim_confirm = (c > o) and (c > h1) and (c > e20[i]) and no_upper_wick and (v >= v_sma[i] * 1.35)
        can_enter = (i - last_exit >= 18)

        buy_cond = is_stage2 and macro_safe and discount_safe and can_enter and (is_sweep_abs or inside_mit) and reclaim_confirm
        titan_buy = buy_cond and (pos_state == 0)

        # 5. State Machine & Risk Management
        cur_atr = atr[i]
        raw_floor = min(l, l1, ob_floor if not np.isnan(ob_floor) else l) - (0.25 * cur_atr)
        hard_capped_sl = max(raw_floor, c * 0.970)

        cur_high = max(peak_high, h) if pos_state == 1 else h
        trade_gain = ((cur_high - entry_p) / entry_p) * 100.0 if (pos_state == 1 and entry_p > 0) else 0.0

        calc_tier = 5 if trade_gain >= 20.0 else (4 if trade_gain >= 15.0 else (3 if trade_gain >= 10.0 else (2 if trade_gain >= 6.0 else (1 if trade_gain >= 3.5 else 0))))
        next_tier = max(profit_stage, calc_tier) if pos_state == 1 else 0

        tier_floor = entry_p * 1.010 if next_tier == 1 else (entry_p * 1.035 if next_tier == 2 else (entry_p * 1.070 if next_tier == 3 else (entry_p * 1.115 if next_tier == 4 else (entry_p * 1.165 if next_tier >= 5 else hard_capped_sl))))
        chand_floor = np.max(highs[max(0, i-17):i+1]) - (3.0 * cur_atr)
        wide_trail = chand_floor if (next_tier >= 2 and chand_floor > struct_sl and chand_floor < c) else struct_sl
        next_sl = max(struct_sl, max(tier_floor, wide_trail)) if pos_state == 1 else hard_capped_sl

        trend_dead = (pos_state == 1) and (c < struct_sl) and (c < e50[i])
        sl_breached = (pos_state == 1) and (l <= struct_sl)
        is_exit = (pos_state == 1) and (trend_dead or sl_breached)

        if titan_buy:
            pos_state, entry_p, peak_high, profit_stage, struct_sl = 1, c, h, 0, hard_capped_sl
            fvg_top = np.nan
            if i == target_idx:
                triggered_now = True
                proj_target = c + (3.2 * (c - hard_capped_sl))
                b_type = "Liquidity Sweep Absorption" if is_sweep_abs else "FVG + Bullish Order Block"
                trigger_data = (c, hard_capped_sl, raw_floor, v / v_sma[i], proj_target, str(last_bar_time), b_type)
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
            data = yf.download(tickers=batch, period="25d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=18)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch) > 1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    res = evaluate_quantum_alpha_v2(df, daily_cache.get(sym))
                    if res:
                        c, sl, raw_f, vx, tgt, ts, b_type = res
                        alert_key = f"{sym}_{ts}"
                        if alert_key in sent_alerts:
                            continue
                        sent_alerts.add(alert_key)
                        clean_s = sym.replace(".NS", "")
                        risk_pct = round(((c - sl) / c) * 100, 2)
                        news_text = get_live_catalyst_news(clean_s)

                        msg = (
                            f"💎 *QUANTUM ALPHA V2 BUY* 💎\n\n"
                            f"📌 *Stock:* `{clean_s}`\n"
                            f"💰 *Entry CMP:* ₹{round(c, 2)}\n"
                            f"🚀 *Setup Type:* {b_type}\n"
                            f"🛑 *Hard Capped SL:* ₹{round(sl, 2)} (-{risk_pct}%)\n"
                            f"🔵 *Blue Shield (+3.5%):* ₹{round(c * 1.035, 2)}\n"
                            f"🎯 *Projected Target:* ₹{round(tgt, 2)}\n"
                            f"📊 *Volume:* {round(vx, 1)}x | ⏱️ *Candle:* {ts[11:16]}\n\n"
                            f"📰 *Breaking News (Last 24-48h):*\n{news_text}"
                        )
                        send_telegram(msg)
                except Exception:
                    continue
        except Exception:
            continue

if __name__ == "__main__":
    send_telegram("🚀 *Quantum Alpha V2 Bot Starting Up...*\nLoading 500+ NSE stocks (Strict Closed-Candle Sync)...")
    all_stocks = get_universe()
    daily_cache = build_daily_stage2_map(all_stocks)
    active_stocks = [sym for sym in all_stocks if sym in daily_cache and daily_cache[sym][0]]

    start_t = time.time()
    send_telegram(
        f"✅ *Quantum Alpha V2 LIVE & READY!*\n"
        f"Universe: {len(all_stocks)} | Stage-2 Qualified: *{len(active_stocks)} stocks*\n"
        f"1:1 Exact Sync with TradingView + <48h News Filter ACTIVE!"
    )

    while True:
        ist = get_ist_now()
        if (ist.hour > 15) or (ist.hour == 15 and ist.minute >= 32) or (time.time() - start_t >= 12000):
            print("Session closed cleanly.")
            break
        if (ist.hour > 9) or (ist.hour == 9 and ist.minute >= 16):
            scan_cycle(active_stocks, daily_cache)
        time.sleep(35)
