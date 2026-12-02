import os, time, io, warnings, requests, pandas as pd, numpy as np, yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
warnings.filterwarnings('ignore')

# ==========================================
# ⚙️ USER CAPITAL & RISK SETTINGS (DHAN)
# ==========================================
BOT_TOKEN     = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID       = os.getenv("TELEGRAM_CHAT_ID")
CAPITAL_INR   = 15000     # Per trade max capital
MAX_RISK_INR  = 400       # Max loss per trade in Rupees
TARGET_PCT    = 0.045     # +4.5% Quick Target
BE_PCT        = 0.022     # +2.2% Blue Breakeven Shield
MIN_15M_TURN  = 2500000   # ₹25 Lakh min 15m avg turnover (Anti-Turtle)
SEND_BLOCKED  = False     # False = Sirf ✅ PASS gems aayenge (Zero Spam)

sent_alerts = set()

# Negative / Bear Keywords (Auto-Block karega)
BEAR_WORDS = [
    "sebi", "penalty", "fine", "fraud", "raid", "probe", "default", "downgrade", 
    "slumps", "crash", "pledge", "notice", "arrest", "ban", "net loss", "q1 loss",
    "q2 loss", "q3 loss", "q4 loss", "posts loss", "stake cut", "promoter sells", 
    "plunge", "resign", "target cut"
]

# Positive / Blast Catalysts (Telegram par Highlight karega!)
BLAST_CATALYSTS = {
    "order": "📦 BIG ORDER WIN",
    "crore": "💰 MEGA DEAL/CONTRACT",
    "contract": "📦 NEW CONTRACT",
    "acquir": "🤝 ACQUISITION",
    "acquisition": "🤝 ACQUISITION",
    "demerger": "💎 DEMERGER UNLOCK",
    "merger": "💎 MERGER DEAL",
    "qip": "🏦 INSTITUTIONAL QIP",
    "block deal": "🐳 BLOCK DEAL",
    "bulk deal": "🐳 BULK DEAL",
    "promoter buys": "🐳 PROMOTER BUYING",
    "stake": "🐳 STAKE BUY/INCREASE",
    "hike": "📈 PRICE HIKE",
    "profit jumps": "🚀 PROFIT SURGE",
    "profit surges": "🚀 PROFIT SURGE",
    "pat ": "🚀 PAT GROWTH",
    "surge": "🔥 MOMENTUM SURGE",
    "approv": "✅ GOVT/REG APPROVAL",
    "nod": "✅ CLEARANCE/NOD",
    "expansion": "🏭 CAPEX EXPANSION",
    "capex": "🏭 CAPEX EXPANSION",
    "buyback": "💵 BUYBACK",
    "bonus": "🎁 BONUS/SPLIT",
    "upgrade": "⭐ BROKER UPGRADE"
}

BONUS_GEMS = [
    "CUPID.NS", "INDOMIM.NS", "GOLDIAM.NS", "TARIL.NS", "PARASHLTH.NS", 
    "SHALPAINTS.NS", "CONFIPET.NS", "CYIENTDLM.NS", "HUBTOWN.NS", "SANGHVIMOV.NS"
]

def get_ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)

def send_telegram(msg):
    if not BOT_TOKEN or not CHAT_ID: return
    try:
        requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"}, timeout=10)
    except: pass

def get_smart_news(sym):
    try:
        # Sirf pichle 3 dino ki fresh news fetch karega (when:3d)
        url = f"https://news.google.com/rss/search?q={sym}+stock+NSE+when:3d&hl=en-IN&gl=IN&ceid=IN:en"
        items = ET.fromstring(requests.get(url, timeout=4).content).findall('.//item')[:4]
        titles = [i.find('title').text.split(' - ')[0][:65] for i in items if i.find('title') is not None]
        combined = " ".join(titles).lower()
        
        # 1. Bear Check
        has_bear = any(w in combined for w in BEAR_WORDS)
        
        # 2. Blast Catalyst Check (Sirf tab jab bear news na ho)
        blast_tags = []
        if not has_bear:
            for kw, badge in BLAST_CATALYSTS.items():
                if kw in combined and badge not in blast_tags:
                    blast_tags.append(badge)
        
        blast_banner = " | ".join(blast_tags[:3]) if blast_tags else "Clean Technical Setup (No Red Flags)"
        news_summary = " | ".join(titles[:2]) if titles else "No Major News in Last 3 Days"
        return news_summary, blast_banner, has_bear, (len(blast_tags) > 0)
    except:
        return "Technical Order Block Setup", "Clean Setup", False, False

def get_universe():
    try:
        r = requests.get("https://archives.nseindia.com/content/indices/ind_nifty500list.csv", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        n500 = [f"{s}.NS" for s in pd.read_csv(io.StringIO(r.text))['Symbol'].dropna() if "DUMMY" not in s and "BAGMANE" not in s]
        return list(set(n500 + BONUS_GEMS))
    except:
        return list(set(["KALYANKJIL.NS", "ESCORTS.NS", "BEL.NS", "MAHABANK.NS", "RAYMOND.NS", "CRAFTSMAN.NS"] + BONUS_GEMS))

def run_time_machine_and_risk(closes, opens, highs, lows, vols, e20, e50, v_sma, c_entry, sl_price, clean_s):
    stop_pct = max(0.015, (c_entry - sl_price) / c_entry)
    target_p = c_entry * (1 + TARGET_PCT)
    be_p     = c_entry * (1 + BE_PCT)
    
    rets = pd.Series(closes).pct_change().dropna().values
    if len(rets) < 40: return None

    np.random.seed(42)
    sim_rets = np.random.choice(rets, size=(10000, 35), replace=True)
    paths = c_entry * np.cumprod(1 + sim_rets, axis=1)

    mc_win, mc_loss, mc_be = 0, 0, 0
    for row in paths:
        t_idx = np.where(row >= target_p)[0]
        s_idx = np.where(row <= sl_price)[0]
        b_idx = np.where(row >= be_p)[0]
        tf = t_idx[0] if len(t_idx) > 0 else 999
        sf = s_idx[0] if len(s_idx) > 0 else 999
        bf = b_idx[0] if len(b_idx) > 0 else 999
        if bf < sf: mc_be += 1
        if tf < sf and tf < 999: mc_win += 1
        elif sf < tf and sf < 999: mc_loss += 1

    mc_win_pct  = round((mc_win / 10000) * 100, 1)
    mc_loss_pct = round((mc_loss / 10000) * 100, 1)
    mc_be_pct   = round((mc_be / 10000) * 100, 1)

    h_tot, h_win, h_loss = 0, 0, 0
    ob_t, ob_b = np.nan, np.nan
    idx = 30
    while idx < len(closes) - 36:
        if (closes[idx-1] < opens[idx-1]) and (closes[idx] > highs[idx-1]) and (vols[idx] > v_sma[idx] * 1.35):
            ob_t, ob_b = highs[idx-1], lows[idx-1]
        elif not np.isnan(ob_b) and closes[idx] < ob_b:
            ob_t, ob_b = np.nan, np.nan
            
        in_ob = (not np.isnan(ob_t)) and (lows[idx] <= ob_t) and (closes[idx] >= ob_b)
        if in_ob and (closes[idx] > opens[idx]) and (closes[idx] > closes[idx-1]) and (closes[idx] > e50[idx]) and (e20[idx] > e50[idx]):
            h_tot += 1
            ep = closes[idx]
            fh = highs[idx+1 : idx+36]
            fl = lows[idx+1 : idx+36]
            wt = np.where(fh >= ep * (1 + BE_PCT))[0]
            ws = np.where(fl <= ep * (1 - stop_pct))[0]
            wi = wt[0] if len(wt) > 0 else 999
            li = ws[0] if len(ws) > 0 else 999
            if wi < li and wi < 999: h_win += 1
            elif li < wi and li < 999: h_loss += 1
            idx += 12
        idx += 1

    hist_wr = round((h_win / h_tot) * 100, 1) if h_tot > 0 else 100.0

    risk_per_share = max(0.05, c_entry - sl_price)
    qty_by_risk = int(MAX_RISK_INR / risk_per_share)
    qty_by_cap  = int(CAPITAL_INR / c_entry)
    final_qty   = min(qty_by_risk, qty_by_cap)
    if final_qty == 0 and c_entry <= CAPITAL_INR and risk_per_share <= MAX_RISK_INR:
        final_qty = 1
        
    deployed_cap = round(final_qty * c_entry, 2)
    max_loss_amt = round(final_qty * risk_per_share, 2)
    exp_profit   = round(final_qty * (target_p - c_entry), 2)
    rr_ratio     = round(TARGET_PCT / stop_pct, 2)

    news_txt, blast_banner, has_bear, has_blast = get_smart_news(clean_s)
    reasons = []
    if final_qty < 1: reasons.append("Budget < 1 share price")
    if has_bear: reasons.append("Negative Bear News Detected")
    if rr_ratio < 1.3: reasons.append(f"Poor R:R (1:{rr_ratio})")
    if mc_win_pct < mc_loss_pct: reasons.append(f"Bad Monte Carlo Odds ({mc_win_pct}% < {mc_loss_pct}%)")
    if mc_be_pct < 45.0: reasons.append(f"Low Breakeven Shield ({mc_be_pct}%)")
    if h_tot >= 3 and hist_wr < 45.0: reasons.append(f"Weak 55D Replay ({h_win}/{h_tot} Wins)")

    return {
        "passed": (len(reasons) == 0), "reasons": reasons, 
        "news": news_txt, "catalyst": blast_banner, "has_blast": has_blast,
        "mc_win": mc_win_pct, "mc_loss": mc_loss_pct, "mc_be": mc_be_pct,
        "h_tot": h_tot, "h_win": h_win, "h_loss": h_loss, "hist_wr": hist_wr,
        "qty": final_qty, "cap": deployed_cap, "risk_inr": max_loss_amt,
        "prof_inr": exp_profit, "rr": rr_ratio, "target_p": target_p, "be_p": be_p
    }

def evaluate_apex_v6(df, ist_naive, clean_s):
    if len(df) < 120: return None
    df_ist_idx = df.index.tz_convert('Asia/Kolkata').tz_localize(None) if df.index.tz is not None else df.index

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

    bb_basis  = df['Close'].rolling(20).mean().values
    bb_dev    = 2.0 * df['Close'].rolling(20).std().values
    bb_width  = (bb_dev * 2) / bb_basis
    bb_w_sma  = pd.Series(bb_width).rolling(30).mean().values
    is_sq_arr = bb_width < (bb_w_sma * 0.90)

    if not (40 < closes[-1] < 15000) or np.mean(vols[-20:] * closes[-20:]) < MIN_15M_TURN:
        return None

    ob_top, ob_bot = np.nan, np.nan
    fvg_roof, fvg_floor = np.nan, np.nan
    state, last_exit, entry_p, trail_sl = 0, -100, 0.0, 0.0
    last_sweep_bar, last_fvg_bar, last_sq_bar = -100, -100, -100
    is_be, profit_locked = False, False

    last_dt = df_ist_idx[-1]
    target_idx = (len(df) - 2) if (ist_naive - last_dt).total_seconds() < 880 else (len(df) - 1)
    if target_idx < 55: return None

    triggered_now, trigger_payload = False, None

    for i in range(55, target_idx + 1):
        c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
        c1, o1, h1, l1 = closes[i-1], opens[i-1], highs[i-1], lows[i-1]
        if np.isnan(v_sma[i]) or v_sma[i] == 0: continue

        if (c1 < o1) and (c > h1) and (v > v_sma[i] * 1.35):
            ob_top, ob_bot = h1, l1
        elif not np.isnan(ob_bot) and c < ob_bot:
            ob_top, ob_bot = np.nan, np.nan

        recent_low = np.min(lows[max(0, i-10):i])
        is_sweep = (l < recent_low) and (c > recent_low)
        if is_sweep: last_sweep_bar = i
        sweep_recent = (i - last_sweep_bar) <= 6

        fvg_gap = ((l - highs[i-2]) / c) * 100
        is_fvg = (l > highs[i-2]) and (fvg_gap >= 0.15) and (c1 > o1) and (vols[i-1] > v_sma[i-1] * 1.2)
        if is_fvg:
            fvg_roof, fvg_floor = l, highs[i-2]
            last_fvg_bar = i
        elif not np.isnan(fvg_floor) and c < fvg_floor:
            fvg_roof, fvg_floor = np.nan, np.nan
        fvg_defended = (not np.isnan(fvg_roof)) and (l <= fvg_roof) and (c >= fvg_floor)
        fvg_recent = ((i - last_fvg_bar) <= 6) or fvg_defended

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
        ultra_confl = (is_sweep or sweep_recent) and (is_fvg or fvg_recent)
        is_ultra = smc_entry and (ultra_confl or (v > v_sma[i] * 2.2 and squeeze_past))

        cand_floor = max(trail_sl, entry_p * 1.003 if be_reached else 0.0, s_low * 0.995 if new_hl else 0.0, wide_floor if in_runner else 0.0)

        if smc_entry:
            state, entry_p, is_be, profit_locked, trail_sl = 1, c, False, False, calc_sl
            if i == target_idx:
                candle_dt = df_ist_idx[i]
                if candle_dt.date() == ist_naive.date():
                    wick_ratio = (h - c) / (h - l) if (h - l) > 0 else 0
                    body_pct   = (c - o) / o
                    if wick_ratio <= 0.40 and body_pct <= 0.045:
                        vx = v / v_sma[i]
                        if is_ultra or vx >= 1.5:
                            tm = run_time_machine_and_risk(closes, opens, highs, lows, vols, e20, e50, v_sma, c, calc_sl, clean_s)
                            if tm:
                                tags = []
                                if is_sweep or sweep_recent: tags.append("Sweep✅")
                                if is_fvg or fvg_recent: tags.append("FVG✅")
                                if squeeze_past: tags.append("Squeeze✅")
                                tag_str = " | ".join(tags) if tags else "OB Retest"
                                triggered_now = True
                                trigger_payload = (is_ultra, c, calc_sl, vx, ob_bot, ob_top, candle_dt.strftime("%H:%M"), tag_str, tm)
        elif conf_down:
            state, last_exit, entry_p, is_be, profit_locked, trail_sl = 0, i, 0.0, False, False, 0.0
        else:
            if be_reached: is_be = True
            if new_hl or in_runner: profit_locked = True
            if state == 1: trail_sl = cand_floor

    return trigger_payload if triggered_now else None

def scan_cycle(stocks, ist_naive):
    for k in range(0, len(stocks), 50):
        batch = stocks[k:k+50]
        try:
            data = yf.download(tickers=batch, period="55d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=25)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch)>1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    clean_s = sym.replace(".NS", "")
                    res = evaluate_apex_v6(df, ist_naive, clean_s)
                    if res:
                        is_ultra, c, sl, vx, ob_b, ob_t, ts, tag_str, tm = res
                        alert_key = f"{sym}_{ts}_{ist_naive.date()}"
                        if alert_key in sent_alerts: continue
                        sent_alerts.add(alert_key)

                        if not tm["passed"] and not SEND_BLOCKED:
                            continue

                        status_badge = "✅ PASS (HIGH CONVICTION)" if tm["passed"] else f"🛑 BLOCKED ({', '.join(tm['reasons'])})"
                        if is_ultra and tm["has_blast"]:
                            header = "🔥🔥🚀🚀 *MEGA JACKPOT: ULTRA BLAST + NEWS* 🚀🚀🔥🔥"
                        elif is_ultra:
                            header = "🚀🚀 *APEX-INDIA V6.1 ULTRA BLAST* 🚀🚀"
                        else:
                            header = "💎 *APEX-INDIA V6.1 SMC BUY* 💎"

                        msg = (
                            f"{header}\n"
                            f"⚖️ *Verdict:* `{status_badge}`\n"
                            f"🗞️ *Catalyst:* `{tm['catalyst']}`\n\n"
                            f"📌 *Stock:* `{clean_s}` | ⏱️ *Candle:* `{ts}`\n"
                            f"⚡ *Weapons:* `{tag_str}` | 📊 *Vol:* `{round(vx,1)}x`\n"
                            f"───────────────────────\n"
                            f"⏳ *TIME MACHINE (10,000 Sims):*\n"
                            f"• Target (+4.5%) First: `{tm['mc_win']}%`\n"
                            f"• Stop-Loss Hit First: `{tm['mc_loss']}%`\n"
                            f"• Breakeven Shield (+2.2%): `{tm['mc_be']}%`\n"
                            f"📜 *55-Day SMC Replay:* `{tm['h_win']}/{tm['h_tot']} Wins ({tm['hist_wr']}%)`\n"
                            f"───────────────────────\n"
                            f"💼 *DHAN ORDER TICKET (₹{CAPITAL_INR} Cap):*\n"
                            f"• *Buy Qty:* `{tm['qty']} Shares` (`₹{tm['cap']}`)\n"
                            f"• *Entry CMP:* `₹{round(c,2)}` (OB: `₹{round(ob_b,1)}-{round(ob_t,1)}`)\n"
                            f"• *Red SL:* `₹{round(sl,2)}` (Max Risk: `₹{tm['risk_inr']}`)\n"
                            f"• *Blue Breakeven:* `₹{round(tm['be_p'],2)}` (+2.2%)\n"
                            f"• *Target:* `₹{round(tm['target_p'],2)}` (Profit: `₹{tm['prof_inr']}` | `1:{tm['rr']}`)\n"
                            f"───────────────────────\n"
                            f"📰 *Headlines:* {tm['news']}"
                        )
                        send_telegram(msg)
                except: continue
        except: continue

if __name__ == "__main__":
    stocks = get_universe()
    start_t = time.time()
    send_telegram(f"🔮 *Apex-India V6.1 (Time Machine + Blast News) LIVE!*\n{len(stocks)} stocks scan ho rahe hain. Sirf `✅ PASS` tickets aayenge!")
    while True:
        ist_now = get_ist_now()
        ist_naive = ist_now.replace(tzinfo=None)
        if (ist_naive.hour > 15) or (ist_naive.hour == 15 and ist_naive.minute >= 32) or (time.time() - start_t >= 11700):
            print("Session complete cleanly.")
            break
        scan_cycle(stocks, ist_naive)
        time.sleep(40)
