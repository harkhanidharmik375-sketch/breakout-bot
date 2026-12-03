import os, time, io, warnings, requests, pandas as pd, numpy as np, yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
warnings.filterwarnings('ignore')

# ==========================================
# ⚙️ USER CAPITAL & WICK-PROOF RISK SETTINGS
# ==========================================
BOT_TOKEN     = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID       = os.getenv("TELEGRAM_CHAT_ID")
CAPITAL_INR   = 15000     # Max capital per trade
MAX_RISK_INR  = 500       # Max loss per trade (Wide Swing SL ke sath safe qty)

sent_alerts = set()
last_update_id = 0

BEAR_WORDS = [
    "sebi", "penalty", "fine", "fraud", "raid", "probe", "default", "downgrade", 
    "slumps", "crash", "pledge", "notice", "arrest", "ban", "net loss", "q1 loss",
    "q2 loss", "q3 loss", "q4 loss", "posts loss", "stake cut", "promoter sells", 
    "plunge", "auditor resign", "resigns", "target cut"
]

BLAST_CATALYSTS = {
    "order": "📦 BIG ORDER WIN", "crore": "💰 MEGA DEAL", "contract": "📦 CONTRACT WIN",
    "acquir": "🤝 ACQUISITION", "demerger": "💎 DEMERGER", "merger": "💎 MERGER",
    "qip": "🏦 QIP FUNDRAISE", "block deal": "🐳 BLOCK DEAL", "bulk deal": "🐳 BULK DEAL",
    "promoter buys": "🐳 PROMOTER BUY", "hike": "📈 PRICE HIKE", "profit jump": "🚀 PROFIT SURGE",
    "profit surge": "🚀 PROFIT SURGE", "expansion": "🏭 CAPEX EXPANSION", "capex": "🏭 CAPEX",
    "buyback": "💵 BUYBACK", "bonus": "🎁 BONUS", "approv": "✅ APPROVAL/NOD"
}

VIP_GEMS = [
    "AUGMONT.NS", "INDOMIM.NS", "MILKYMIST.NS", "KANOHAR.NS", "ESDS.NS", 
    "DPABHUSHAN.NS", "SHAKTIPUMP.NS", "KALYANKJIL.NS", "CUPID.NS", "RAYMOND.NS", 
    "TECHM.NS", "CRAFTSMAN.NS", "GOLDIAM.NS", "TARIL.NS", "PARASHLTH.NS", 
    "SHALPAINTS.NS", "CONFIPET.NS", "CYIENTDLM.NS", "HUBTOWN.NS", "SANGHVIMOV.NS", "DEEDEV.NS"
]

def get_ist_now():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)

def send_telegram(msg):
    if not BOT_TOKEN or not CHAT_ID: return
    try:
        requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"}, timeout=10)
    except: pass

def get_universe():
    symbols = set(VIP_GEMS)
    headers = {"User-Agent": "Mozilla/5.0"}
    # 1. Nifty 500 + Microcap 250
    for url in [
        "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
        "https://archives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv"
    ]:
        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                df_i = pd.read_csv(io.StringIO(r.text))
                for s in df_i['Symbol'].dropna():
                    if "DUMMY" not in s: symbols.add(f"{s}.NS")
        except: pass
    # 2. All Recent NSE IPOs (2024-2026) from Official EQUITY_L.csv
    try:
        r = requests.get("https://archives.nseindia.com/content/equities/EQUITY_L.csv", headers=headers, timeout=12)
        if r.status_code == 200:
            df_eq = pd.read_csv(io.StringIO(r.text))
            df_eq.columns = [c.strip() for c in df_eq.columns]
            eq_only = df_eq[df_eq['SERIES'].astype(str).str.strip() == 'EQ']
            for _, row in eq_only.iterrows():
                dt_str = str(row.get('DATE OF LISTING', ''))
                if any(yr in dt_str for yr in ['2024', '2025', '2026']):
                    symbols.add(f"{str(row['SYMBOL']).strip()}.NS")
    except: pass
    return list(symbols)

def get_smart_news(sym):
    try:
        url = f"https://news.google.com/rss/search?q={sym}+stock+NSE+when:4d&hl=en-IN&gl=IN&ceid=IN:en"
        items = ET.fromstring(requests.get(url, timeout=4).content).findall('.//item')[:5]
        titles = [i.find('title').text.split(' - ')[0][:65] for i in items if i.find('title') is not None]
        combined = " ".join(titles).lower()
        has_bear = any(w in combined for w in BEAR_WORDS)
        blast_tags = []
        for kw, badge in BLAST_CATALYSTS.items():
            if kw in combined and badge not in blast_tags:
                blast_tags.append(badge)
        banner = " | ".join(blast_tags[:3]) if blast_tags else "Technical / Volume Move"
        summary = " | ".join(titles[:2]) if titles else "No Major News in Last 4 Days"
        return summary, banner, has_bear, (len(blast_tags) > 0)
    except:
        return "Technical Setup", "Clean Chart", False, False

def evaluate_goat_stock(ticker_raw):
    clean_s = ticker_raw.upper().replace(".NS", "").strip()
    sym = f"{clean_s}.NS"
    try:
        d_df = yf.download(sym, period="1y", interval="1d", progress=False).dropna()
        n_df = yf.download("^NSEI", period="1mo", interval="1d", progress=False).dropna()
        m_df = yf.download(sym, period="55d", interval="15m", progress=False).dropna()
        if len(d_df) < 25:
            return f"❌ *{clean_s}* ka data nahi mila. Sahi NSE symbol check karein!"

        for x in [d_df, n_df, m_df]:
            if isinstance(x.columns, pd.MultiIndex):
                x.columns = x.columns.get_level_values(0)

        c = d_df['Close'].values.astype(float)
        o = d_df['Open'].values.astype(float)
        h = d_df['High'].values.astype(float)
        l = d_df['Low'].values.astype(float)
        v = d_df['Volume'].values.astype(float)
        cmp = round(c[-1], 2)

        score = 0
        notes = []

        # 1. DARVAS BOX & UPTREND (25 pts)
        box_hi = np.max(h[max(0, len(h)-21):-1])
        sma50  = np.mean(c[-min(50, len(c)):])
        sma200 = np.mean(c[-min(200, len(c)):])
        above_50  = cmp > sma50
        above_200 = cmp > sma200
        darvas_bo = cmp >= box_hi * 0.99
        if above_50: score += 8
        if above_200: score += 7
        if darvas_bo: score += 10; notes.append("📦 Darvas Box Breakout ✅")
        else: notes.append(f"📦 Box High: ₹{round(box_hi,1)}")

        # 2. CUP & HANDLE / TIGHT BASE (20 pts)
        if len(c) >= 35:
            prior_r  = (np.max(h[-31:-11]) - np.min(l[-31:-11])) / c[-11]
            handle_r = (np.max(h[-11:-1]) - np.min(l[-11:-1])) / c[-2]
            hi_60    = np.max(h[-min(60, len(h)):])
            near_rim = cmp >= hi_60 * 0.88
            if handle_r <= prior_r or handle_r <= 0.10: score += 12; notes.append("☕ Tight Handle / Coil ✅")
            if near_rim: score += 8; notes.append("🏆 Near Cup Rim (Zero Overhead Sellers) ✅")
        else:
            score += 12; notes.append("🆕 Recent IPO Base")

        # 3. INSTITUTIONAL VOLUME BOOM (20 pts)
        v_avg20 = np.mean(v[-min(21, len(v)):-1]) if len(v) > 2 else v[-1]
        vol_x = round(v[-1] / max(1, v_avg20), 2)
        turn_cr = round((v[-1] * cmp) / 1e7, 2)
        if vol_x >= 3.0: score += 20; notes.append(f"🔥 Mega Vol {vol_x}x (₹{turn_cr}Cr) ✅")
        elif vol_x >= 1.6: score += 14; notes.append(f"📊 Strong Vol {vol_x}x (₹{turn_cr}Cr) ✅")
        elif vol_x >= 1.1: score += 6
        else: notes.append(f"🐢 Weak Vol {vol_x}x")

        # 4. NEWS & CATALYSTS (15 pts)
        news_txt, banner, has_bear, has_blast = get_smart_news(clean_s)
        if has_bear:
            score -= 35; notes.append("🚨 BEAR/NEGATIVE NEWS FLAG!")
        elif has_blast:
            score += 15; notes.append(f"📰 {banner} ✅")

        # 5. NIFTY ALPHA / SECTOR BOOM (10 pts)
        nc = n_df['Close'].values.astype(float)
        stk_1d = ((c[-1] / c[-2]) - 1) * 100
        nif_1d = ((nc[-1] / nc[-2]) - 1) * 100
        stk_5d = ((c[-1] / c[-min(6, len(c))]) - 1) * 100
        nif_5d = ((nc[-1] / nc[-min(6, len(nc))]) - 1) * 100
        alpha_1d = round(stk_1d - nif_1d, 2)
        alpha_5d = round(stk_5d - nif_5d, 2)
        if alpha_1d > 1.0 and alpha_5d > 2.0: score += 10; notes.append(f"⚡ Leader (+{alpha_5d}% vs Nifty 5D) ✅")
        elif alpha_1d > 0 or alpha_5d > 0: score += 5
        else: notes.append(f"📉 Lagging Nifty ({alpha_5d}% 5D)")

        # 6. CANDLE QUALITY & WICK-PROOF SWING SL (10 pts)
        rng = h[-1] - l[-1]
        wick_r = (h[-1] - c[-1]) / rng if rng > 0 else 0
        if wick_r <= 0.35 and stk_1d >= 0.8: score += 10
        elif wick_r > 0.48: score -= 10; notes.append("⚠️ Big Upper Wick Trap!")

        # Daily ATR for Wick-Proof Swing SL (Fixes 8/10 SL hits!)
        tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
        atr_d = np.mean(tr[-min(14, len(tr)):])
        handle_low = np.min(l[-min(5, len(l)):]) * 0.99
        raw_sl = max(cmp - (1.4 * atr_d), handle_low)
        swing_sl = round(max(raw_sl, cmp * 0.945), 2) # 3.5% to 5.5% swing cushion
        swing_sl = min(swing_sl, round(cmp * 0.972, 2)) # at least 2.8% room so intraday wicks don't hunt SL!
        sl_pct = round(((cmp - swing_sl) / cmp) * 100, 1)

        # Position Sizer
        rps = max(0.5, cmp - swing_sl)
        qty = min(int(MAX_RISK_INR / rps), int(CAPITAL_INR / cmp))
        if qty == 0 and cmp <= CAPITAL_INR: qty = 1
        dep_cap = round(qty * cmp, 2)
        max_rsk = round(qty * rps, 2)

        # 10,000-Sim Time Machine on 15m data
        mc_win, mc_loss = 0.0, 0.0
        if len(m_df) > 50:
            mc = m_df['Close'].values.astype(float)
            rets = pd.Series(mc).pct_change().dropna().values
            np.random.seed(42)
            paths = cmp * np.cumprod(1 + np.random.choice(rets, size=(10000, 50), replace=True), axis=1) # ~2 days
            tgt_p = cmp * 1.07
            w_cnt, l_cnt = 0, 0
            for row in paths:
                ti = np.where(row >= tgt_p)[0]
                si = np.where(row <= swing_sl)[0]
                tf = ti[0] if len(ti) > 0 else 999
                sf = si[0] if len(si) > 0 else 999
                if tf < sf and tf < 999: w_cnt += 1
                elif sf < tf and sf < 999: l_cnt += 1
            mc_win, mc_loss = round(w_cnt/100, 1), round(l_cnt/100, 1)

        if score >= 75 and not has_bear:
            verdict = "🏆 MUST BUY (GOAT SETUP)"
        elif score >= 55 and not has_bear:
            verdict = "⚠️ WATCHLIST / WAIT PULLBACK"
        else:
            verdict = "🛑 AVOID / TRAP (HIGH SL RISK)"

        if turn_cr < 1.5:
            verdict = "🛑 AVOID (LOW LIQUIDITY < ₹1.5Cr)"

        notes_str = "\n".join([f"• {n}" for n in notes])
        return (
            f"🐐 *GOAT STOCK EVALUATOR: {clean_s}* 🐐\n"
            f"🎯 *Score:* `{score}/100` | ⚖️ *Verdict:* `{verdict}`\n"
            f"───────────────────────\n"
            f"📊 *PATTERN & ALPHA AUDIT:*\n{notes_str}\n"
            f"⏳ *Time Machine (2D Odds +7% vs -{sl_pct}%):*\n"
            f"• Target First: `{mc_win}%` | SL First: `{mc_loss}%`\n"
            f"───────────────────────\n"
            f"🛡️ *WICK-PROOF DHAN PLAN:*\n"
            f"• *CMP:* `₹{cmp}` (`{round(stk_1d,2)}%` Today)\n"
            f"• *Qty:* `{qty} Shares` (`₹{dep_cap}`)\n"
            f"• *Swing SL:* `₹{swing_sl}` (`-{sl_pct}%` | Risk: `₹{max_rsk}`)\n"
            f"• *Blue Breakeven:* `₹{round(cmp*1.03,2)}` (+3.0%)\n"
            f"• *Swing Targets:* `₹{round(cmp*1.07,2)}` (+7%) / `₹{round(cmp*1.12,2)}` (+12%)\n"
            f"───────────────────────\n"
            f"📰 *News:* {news_txt}"
        )
    except Exception as e:
        return f"⚠️ Error evaluating {clean_s}: {e}"

def check_telegram_commands():
    global last_update_id
    if not BOT_TOKEN or not CHAT_ID: return
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", params={"offset": last_update_id + 1, "timeout": 1}, timeout=5).json()
        for u in r.get("result", []):
            last_update_id = u["update_id"]
            msg = u.get("message", {})
            if str(msg.get("chat", {}).get("id", "")) == str(CHAT_ID):
                txt = msg.get("text", "").strip().upper()
                if txt and not txt.startswith("/START"):
                    tkr = txt.replace("/CHECK", "").replace("/", "").strip().split()[0]
                    if len(tkr) >= 2 and tkr.isalnum():
                        send_telegram(f"⏳ Running GOAT Audit for `{tkr}` (Darvas + Cup + News + Time Machine)...")
                        send_telegram(evaluate_goat_stock(tkr))
    except: pass

def check_15m_ultra_blast(df, ist_naive, clean_s):
    if len(df) < 100: return False, None
    df_ist_idx = df.index.tz_convert('Asia/Kolkata').tz_localize(None) if df.index.tz is not None else df.index

    closes = df['Close'].values.astype(float)
    opens  = df['Open'].values.astype(float)
    highs  = df['High'].values.astype(float)
    lows   = df['Low'].values.astype(float)
    vols   = df['Volume'].values.astype(float)

    e20   = df['Close'].ewm(span=20, adjust=False).mean().values
    e50   = df['Close'].ewm(span=50, adjust=False).mean().values
    e200  = df['Close'].ewm(span=200, adjust=False).mean().values
    v_sma = df['Volume'].rolling(20).mean().values

    if not (40 < closes[-1] < 15000) or np.mean(vols[-20:] * closes[-20:]) < 1500000:
        return False, None

    last_dt = df_ist_idx[-1]
    target_idx = (len(df) - 2) if (ist_naive - last_dt).total_seconds() < 880 else (len(df) - 1)
    if target_idx < 55: return False, None

    c, o, h, l, v = closes[target_idx], opens[target_idx], highs[target_idx], lows[target_idx], vols[target_idx]
    if np.isnan(v_sma[target_idx]) or v_sma[target_idx] == 0: return False, None

    candle_dt = df_ist_idx[target_idx]
    if candle_dt.date() != ist_naive.date(): return False, None

    # Trigger 1: 15m Ultra Blast (Trend + Squeeze/Sweep + Volume >= 2.0x)
    trend_ok = (c > e200[target_idx]) and (c > e50[target_idx]) and (e20[target_idx] > e50[target_idx])
    vx = v / v_sma[target_idx]
    recent_low = np.min(lows[max(0, target_idx-10):target_idx])
    sweep = (l < recent_low) and (c > recent_low)
    fvg   = (l > highs[target_idx-2]) and (closes[target_idx-1] > opens[target_idx-1])
    box10_hi = np.max(highs[max(0, target_idx-11):target_idx])
    bo_ok = (c > box10_hi) and (c > o)
    
    # Trigger 2: Mega Order / News Volume Bomb (Even if below 200 EMA like SHAKTIPUMP +5x Vol!)
    mega_bomb = (vx >= 4.0) and (c > o * 1.015) and (c > e20[target_idx])

    wick_r = (h - c) / (h - l) if (h - l) > 0 else 0
    if wick_r > 0.38 or ((c - o) / o) > 0.055: return False, None

    is_ultra = (trend_ok and bo_ok and vx >= 2.0 and (sweep or fvg or vx >= 2.8)) or mega_bomb
    if is_ultra:
        return True, (c, vx, candle_dt.strftime("%H:%M"))
    return False, None

def scan_cycle(stocks, ist_naive):
    for k in range(0, len(stocks), 80):
        check_telegram_commands() # Har batch ke beech user commands check karega!
        batch = stocks[k:k+80]
        try:
            data = yf.download(tickers=batch, period="25d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=25)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch)>1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    clean_s = sym.replace(".NS", "")
                    hit, info = check_15m_ultra_blast(df, ist_naive, clean_s)
                    if hit:
                        c, vx, ts = info
                        alert_key = f"{sym}_{ts}_{ist_naive.date()}"
                        if alert_key in sent_alerts: continue
                        sent_alerts.add(alert_key)
                        
                        # Automatically run full GOAT Audit on Ultra Blast hit!
                        report = evaluate_goat_stock(clean_s)
                        if "🏆 MUST BUY" in report or "⚠️ WATCHLIST" in report:
                            send_telegram(f"🚨 *ULTRA BLAST SCANNER TRIGGERED ({ts}) | Vol: {round(vx,1)}x*\n\n" + report)
                except: continue
        except: continue

if __name__ == "__main__":
    # Purge old telegram updates on startup
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", params={"offset": -1}, timeout=5).json()
        if r.get("result"): last_update_id = r["result"][-1]["update_id"]
    except: pass

    stocks = get_universe()
    start_t = time.time()
    send_telegram(
        f"🐐 *APEX GOAT V7.0 (ALL-NSE + INTERACTIVE) LIVE!*\n"
        f"🌐 Scanning *{len(stocks)} Stocks* (Nifty 500 + Microcap 250 + ALL 2024–26 IPOs)!\n"
        f"💬 *Tip:* Kisi bhi stock ka audit karne ke liye seedha yahan uska naam type karke bhejein (e.g. `SHAKTIPUMP` ya `KANOHAR`)!"
    )
    while True:
        ist_now = get_ist_now()
        ist_naive = ist_now.replace(tzinfo=None)
        if (ist_naive.hour > 15) or (ist_naive.hour == 15 and ist_naive.minute >= 32) or (time.time() - start_t >= 11700):
            print("Session complete cleanly.")
            break
        scan_cycle(stocks, ist_naive)
        check_telegram_commands()
        time.sleep(20)y.")
            break
        scan_cycle(stocks, ist_naive)
        time.sleep(40)
