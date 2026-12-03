import os, time, io, warnings, requests, pandas as pd, numpy as np, yfinance as yf
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
warnings.filterwarnings('ignore')

BOT_TOKEN     = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID       = os.getenv("TELEGRAM_CHAT_ID")
CAPITAL_INR   = 15000
MAX_RISK_INR  = 500

sent_alerts    = set()
scanned_bars   = set()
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
    "SHALPAINTS.NS", "CONFIPET.NS", "CYIENTDLM.NS", "HUBTOWN.NS", "SANGHVIMOV.NS", 
    "DEEDEV.NS", "MAHABANK.NS", "KTKBANK.NS", "DHOOTTRAN.NS"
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
        banner = " | ".join(blast_tags[:3]) if blast_tags else "Technical / Volume Setup"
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
        if len(d_df) < 25: return f"❌ *{clean_s}* ka data nahi mila."

        for x in [d_df, n_df, m_df]:
            if isinstance(x.columns, pd.MultiIndex):
                x.columns = x.columns.get_level_values(0)

        c = d_df['Close'].values.astype(float)
        h = d_df['High'].values.astype(float)
        l = d_df['Low'].values.astype(float)
        v = d_df['Volume'].values.astype(float)
        cmp = round(c[-1], 2)

        score, notes = 0, []

        box_hi = np.max(h[max(0, len(h)-21):-1])
        sma50  = np.mean(c[-min(50, len(c)):])
        sma200 = np.mean(c[-min(200, len(c)):])
        if cmp > sma50: score += 8
        if cmp > sma200: score += 7
        if cmp >= box_hi * 0.99: score += 10; notes.append("📦 Darvas Box Breakout ✅")
        else: notes.append(f"📦 Box High: ₹{round(box_hi,1)}")

        if len(c) >= 35:
            prior_r  = (np.max(h[-31:-11]) - np.min(l[-31:-11])) / c[-11]
            handle_r = (np.max(h[-11:-1]) - np.min(l[-11:-1])) / c[-2]
            near_rim = cmp >= np.max(h[-min(60, len(h)):]) * 0.88
            if handle_r <= prior_r or handle_r <= 0.10: score += 12; notes.append("☕ Tight Handle / Coil ✅")
            if near_rim: score += 8; notes.append("🏆 Near Cup Rim (Clean Runway) ✅")
        else:
            score += 12; notes.append("🆕 Recent IPO Base")

        v_avg20 = np.mean(v[-min(21, len(v)):-1]) if len(v) > 2 else v[-1]
        vol_x   = round(v[-1] / max(1, v_avg20), 2)
        turn_cr = round((v[-1] * cmp) / 1e7, 2)
        if vol_x >= 3.0: score += 20; notes.append(f"🔥 Mega Vol {vol_x}x (₹{turn_cr}Cr) ✅")
        elif vol_x >= 1.6: score += 14; notes.append(f"📊 Strong Vol {vol_x}x (₹{turn_cr}Cr) ✅")
        elif vol_x >= 1.1: score += 6
        else: notes.append(f"🐢 Weak Vol {vol_x}x")

        news_txt, banner, has_bear, has_blast = get_smart_news(clean_s)
        if has_bear: score -= 35; notes.append("🚨 BEAR/NEGATIVE NEWS FLAG!")
        elif has_blast: score += 15; notes.append(f"📰 {banner} ✅")

        nc = n_df['Close'].values.astype(float)
        stk_1d = ((c[-1] / c[-2]) - 1) * 100
        nif_1d = ((nc[-1] / nc[-2]) - 1) * 100
        stk_5d = ((c[-1] / c[-min(6, len(c))]) - 1) * 100
        nif_5d = ((nc[-1] / nc[-min(6, len(nc))]) - 1) * 100
        alpha_5d = round(stk_5d - nif_5d, 2)
        if (stk_1d - nif_1d) > 1.0 and alpha_5d > 2.0: score += 10; notes.append(f"⚡ Leader (+{alpha_5d}% vs Nifty 5D) ✅")
        elif (stk_1d - nif_1d) > 0 or alpha_5d > 0: score += 5
        else: notes.append(f"📉 Lagging Nifty ({alpha_5d}% 5D)")

        rng = h[-1] - l[-1]
        wick_r = (h[-1] - c[-1]) / rng if rng > 0 else 0
        if wick_r <= 0.35 and stk_1d >= 0.8: score += 10
        elif wick_r > 0.48: score -= 10; notes.append("⚠️ Big Upper Wick Trap!")

        tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
        atr_d = np.mean(tr[-min(14, len(tr)):])
        handle_low = np.min(l[-min(5, len(l)):]) * 0.99
        swing_sl = min(round(max(cmp - (1.4 * atr_d), handle_low, cmp * 0.945), 2), round(cmp * 0.972, 2))
        sl_pct = round(((cmp - swing_sl) / cmp) * 100, 1)

        rps = max(0.5, cmp - swing_sl)
        qty = min(int(MAX_RISK_INR / rps), int(CAPITAL_INR / cmp))
        if qty == 0 and cmp <= CAPITAL_INR: qty = 1
        dep_cap = round(qty * cmp, 2)
        max_rsk = round(qty * rps, 2)

        mc_win, mc_loss = 0.0, 0.0
        if len(m_df) > 50:
            mc = m_df['Close'].values.astype(float)
            rets = pd.Series(mc).pct_change().dropna().values
            np.random.seed(42)
            paths = cmp * np.cumprod(1 + np.random.choice(rets, size=(10000, 50), replace=True), axis=1)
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

        if score >= 75 and not has_bear: verdict = "🏆 MUST BUY (GOAT SETUP)"
        elif score >= 55 and not has_bear: verdict = "⚠️ WATCHLIST / WAIT PULLBACK"
        else: verdict = "🛑 AVOID / TRAP (HIGH SL RISK)"
        if turn_cr < 1.5: verdict = "🛑 AVOID (LOW LIQUIDITY < ₹1.5Cr)"

        notes_str = "\n".join([f"• {n}" for n in notes])
        return (
            f"🐐 *GOAT ANALYSIS: {clean_s}* 🐐\n"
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
            f"• *Targets:* `₹{round(cmp*1.07,2)}` (+7%) / `₹{round(cmp*1.12,2)}` (+12%)\n"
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
                        send_telegram(f"⏳ Running GOAT Audit for `{tkr}`...")
                        send_telegram(evaluate_goat_stock(tkr))
    except: pass

def check_exact_tv_v5_ultra(df, expected_closed_start):
    if len(df) < 120: return False, None
    df_ist_idx = df.index.tz_convert('Asia/Kolkata').tz_localize(None) if df.index.tz is not None else df.index
    df_c = df.copy()
    df_c.index = df_ist_idx
    current_bar_start = expected_closed_start + timedelta(minutes=15)
    df_c = df_c[df_c.index < current_bar_start]
    if len(df_c) < 120 or df_c.index[-1] != expected_closed_start:
        return False, None

    # Exact NSE 09:15 1-Hour Boundaries (100% TradingView Match!)
    htf_c = df_c['Close'].resample('1h', offset='15min').last().dropna()
    if len(htf_c) >= 50:
        htf_e50  = htf_c.ewm(span=50, adjust=False).mean()
        htf_bull = (htf_c > htf_e50).shift(1).fillna(True).reindex(df_c.index, method='ffill').fillna(True).values
    else:
        htf_bull = np.ones(len(df_c), dtype=bool)

    closes = df_c['Close'].values.astype(float)
    opens  = df_c['Open'].values.astype(float)
    highs  = df_c['High'].values.astype(float)
    lows   = df_c['Low'].values.astype(float)
    vols   = df_c['Volume'].values.astype(float)

    e20   = df_c['Close'].ewm(span=20, adjust=False).mean().values
    e50   = df_c['Close'].ewm(span=50, adjust=False).mean().values
    v_sma = df_c['Volume'].rolling(20).mean().values

    hl  = df_c['High'] - df_c['Low']
    hc  = (df_c['High'] - df_c['Close'].shift(1)).abs()
    lc  = (df_c['Low'] - df_c['Close'].shift(1)).abs()
    atr = pd.concat([hl, hc, lc], axis=1).max(axis=1).ewm(alpha=1/14, adjust=False).mean().values

    # Exact TradingView Population Std (ddof=0)
    bb_basis  = df_c['Close'].rolling(20).mean().values
    bb_dev    = 2.0 * df_c['Close'].rolling(20).std(ddof=0).values
    bb_width  = (bb_dev * 2) / bb_basis
    bb_w_sma  = pd.Series(bb_width).rolling(30).mean().values
    is_sq_arr = bb_width < (bb_w_sma * 0.90)

    if not (40 < closes[-1] < 15000) or np.mean(vols[-20:] * closes[-20:]) < 1500000:
        return False, None

    ob_top, ob_bot = np.nan, np.nan
    fvg_roof, fvg_floor = np.nan, np.nan
    state, last_exit, entry_p, trail_sl = 0, -100, 0.0, 0.0
    last_sweep_bar, last_fvg_bar, last_sq_bar = -100, -100, -100
    is_be, profit_locked = False, False

    target_idx = len(df_c) - 1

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
        base_buy  = can_enter and htf_bull[i] and trend_15 and inside_ob and rev_bar and vol_ok and (not np.isnan(ob_bot))
        ultra_confl = (is_sweep or sweep_recent) and (is_fvg or fvg_recent)
        is_ultra = base_buy and (ultra_confl or (v > v_sma[i] * 2.2 and squeeze_past))

        cand_floor = max(trail_sl, entry_p * 1.003 if be_reached else 0.0, s_low * 0.995 if new_hl else 0.0, wide_floor if in_runner else 0.0)

        if base_buy:
            state, entry_p, is_be, profit_locked, trail_sl = 1, c, False, False, calc_sl
            if i == target_idx and is_ultra:
                tags = []
                if is_sweep or sweep_recent: tags.append("Sweep✅")
                if is_fvg or fvg_recent: tags.append("FVG✅")
                if squeeze_past: tags.append("Squeeze✅")
                return True, (c, v / v_sma[i], expected_closed_start.strftime("%H:%M"), " | ".join(tags))
        elif conf_down:
            state, last_exit, entry_p, is_be, profit_locked, trail_sl = 0, i, 0.0, False, False, 0.0
        else:
            if be_reached: is_be = True
            if new_hl or in_runner: profit_locked = True
            if state == 1: trail_sl = cand_floor

    return False, None

def scan_cycle(stocks, expected_closed):
    for k in range(0, len(stocks), 80):
        check_telegram_commands()
        batch = stocks[k:k+80]
        try:
            data = yf.download(tickers=batch, period="55d", interval="15m", group_by="ticker", threads=True, progress=False, timeout=25)
            for sym in batch:
                try:
                    df = (data[sym] if len(batch)>1 and sym in data.columns.get_level_values(0) else data.xs(sym, level=1, axis=1) if isinstance(data.columns, pd.MultiIndex) else data).dropna()
                    clean_s = sym.replace(".NS", "")
                    hit, info = check_exact_tv_v5_ultra(df, expected_closed)
                    if hit:
                        c, vx, ts, tag_str = info
                        alert_key = f"{sym}_{ts}_{expected_closed.date()}"
                        if alert_key in sent_alerts: continue
                        sent_alerts.add(alert_key)
                        
                        report = evaluate_goat_stock(clean_s)
                        send_telegram(
                            f"🚨🚀 *TRADINGVIEW EXACT ULTRA BLAST ({ts})* 🚀🚨\n"
                            f"🔥 *Confluence:* `{tag_str}` | 📊 *Vol:* `{round(vx,1)}x`\n\n" + report
                        )
                except: continue
        except: continue

if __name__ == "__main__":
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", params={"offset": -1}, timeout=5).json()
        if r.get("result"): last_update_id = r["result"][-1]["update_id"]
    except: pass

    stocks = get_universe()
    start_t = time.time()
    send_telegram(
        f"🎯 *EXACT TV V7.2 (CLOCK-SYNCED ULTRA BLAST + GOAT) LIVE!*\n"
        f"🌐 Scanning *{len(stocks)} Stocks* at exact `:00`, `:15`, `:30`, `:45` candle closes!\n"
        f"💬 Koi bhi stock check karne ke liye yahan naam bhejein (e.g. `CUPID`)."
    )
    while True:
        ist_now = get_ist_now()
        ist_naive = ist_now.replace(tzinfo=None)
        if (ist_naive.hour > 15) or (ist_naive.hour == 15 and ist_naive.minute >= 32) or (time.time() - start_t >= 11700):
            print("Session complete cleanly.")
            break
            
        current_bar_start = ist_naive.replace(minute=(ist_naive.minute // 15) * 15, second=0, microsecond=0)
        expected_closed   = current_bar_start - timedelta(minutes=15)
        secs_into_bar     = (ist_naive - current_bar_start).total_seconds()
        
        if secs_into_bar >= 25 and current_bar_start not in scanned_bars:
            if (ist_naive.hour > 9 or (ist_naive.hour == 9 and ist_naive.minute >= 30)):
                scan_cycle(stocks, expected_closed)
            scanned_bars.add(current_bar_start)
            
        check_telegram_commands()
        time.sleep(10)
