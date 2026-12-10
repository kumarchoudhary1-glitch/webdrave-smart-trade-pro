"""Live NSE (110+ stocks), NSE Sector Indices, and Global Market data fetcher with caching & fallback."""

from __future__ import annotations

import io
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from typing import Any
import zipfile

import numpy as np
import pandas as pd
import requests
from curl_cffi import requests as creq

from backend.universe import NSE_STOCKS, SECTOR_INDICES, WORLD_TICKERS

IST = timezone(timedelta(hours=5, minutes=30))
YAHOO_HOSTS = (
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
)

_CACHE_LOCK = threading.Lock()
_CHART_CACHE: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
_WORLD_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_GIFT_CACHE: tuple[float, dict[str, Any]] | None = None
_FUND_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SECTOR_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_SCAN_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_MWPL_CACHE: tuple[float, dict[str, dict[str, Any]]] | None = None

CACHE_TTL_SECONDS = 3.0
GIFT_TTL_SECONDS = 15.0
FUND_TTL_SECONDS = 3600.0
MWPL_CACHE_TTL_SECONDS = 900.0  # 15 minutes


def is_nse_market_open(now_ist: datetime | None = None) -> dict[str, Any]:
    """Return current NSE + Global session status in IST."""
    now = now_ist or datetime.now(IST)
    weekday = now.weekday()  # 0=Mon .. 6=Sun
    hhmm = now.hour * 100 + now.minute
    is_weekday = weekday < 5
    is_preopen = is_weekday and 900 <= hhmm < 915
    is_live = is_weekday and 915 <= hhmm <= 1530
    is_late_theta = is_live and hhmm >= 1430
    is_expiry_day = weekday in (1, 3)  # Tue/Thu NSE index expiries
    # US market hours ~ 19:00 to 01:30 IST (Mon-Fri)
    is_us_live = (is_weekday and hhmm >= 1900) or (weekday in (1, 2, 3, 4, 5) and hhmm <= 130)

    if is_live:
        label = "NSE LIVE"
        hindi = "NSE Market Abhi LIVE Chal Raha Hai (Har 5s Real-Time Auto-Update)"
    elif is_preopen:
        label = "PRE-OPEN"
        hindi = "Pre-Open Session Chal Raha Hai (09:15 AM Par Live Hoga)"
    elif is_us_live:
        label = "NSE CLOSED • US LIVE"
        hindi = "NSE Band Hai (9:15 AM Khulega) • US/NASDAQ & Crude Oil Abhi LIVE Chal Rahe Hain"
    else:
        label = "AFTER HOURS"
        hindi = "NSE Band Hai (9:15 AM–3:30 PM IST Live) — Last Session Ke Real Data Par Top Picks"

    return {
        "is_open": is_live,
        "is_preopen": is_preopen,
        "is_us_live": is_us_live,
        "is_late_theta": is_late_theta,
        "is_expiry_day": is_expiry_day,
        "hhmm": hhmm,
        "label": label,
        "hindi_status": hindi,
        "ist_time": now.strftime("%d %b %Y, %I:%M:%S %p IST"),
    }


def _fetch_yahoo_chart_raw(symbol: str, range_str: str, interval: str, timeout: float = 8.0) -> dict[str, Any] | None:
    """Fetch raw Yahoo Finance v8 chart JSON with query1/query2 + requests fallback and TTL cache."""
    cache_key = (symbol, range_str, interval)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CHART_CACHE.get(cache_key)
        if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1]

    url_path = f"/v8/finance/chart/{symbol}?range={range_str}&interval={interval}&includePrePost=false"

    for host in YAHOO_HOSTS:
        try:
            resp = creq.get(host + url_path, impersonate="chrome", timeout=timeout)
            if resp.status_code == 200:
                payload = resp.json()
                result = (payload.get("chart") or {}).get("result")
                if result:
                    with _CACHE_LOCK:
                        _CHART_CACHE[cache_key] = (time.monotonic(), result[0])
                    return result[0]
        except Exception:
            continue

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    for host in YAHOO_HOSTS:
        try:
            resp = requests.get(host + url_path, headers=headers, timeout=timeout)
            if resp.status_code == 200:
                payload = resp.json()
                result = (payload.get("chart") or {}).get("result")
                if result:
                    with _CACHE_LOCK:
                        _CHART_CACHE[cache_key] = (time.monotonic(), result[0])
                    return result[0]
        except Exception:
            continue

    return None


def _chart_to_dataframe(chart_obj: dict[str, Any] | None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Convert Yahoo v8 chart JSON object into a clean OHLCV DataFrame (IST indexed) + meta."""
    if not chart_obj:
        return pd.DataFrame(), {}

    meta = chart_obj.get("meta") or {}
    timestamps = chart_obj.get("timestamp") or []
    indicators = chart_obj.get("indicators") or {}
    quote_list = indicators.get("quote") or []
    if not timestamps or not quote_list:
        return pd.DataFrame(), meta

    q = quote_list[0]
    df = pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": q.get("open", []),
            "high": q.get("high", []),
            "low": q.get("low", []),
            "close": q.get("close", []),
            "volume": q.get("volume", []),
        }
    )
    df["dt"] = pd.to_datetime(df["timestamp"], unit="s", utc=True).dt.tz_convert(IST)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["volume"] = df["volume"].fillna(0.0)
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    return df, meta


def fetch_stock_bundle(meta_info: dict[str, Any]) -> dict[str, Any]:
    """Fetch 15m intraday (5d) + 1d historical (1y for 200 EMA) data for one NSE symbol."""
    symbol = meta_info["symbol"]
    chart_15m = _fetch_yahoo_chart_raw(symbol, "5d", "15m")
    chart_1d = _fetch_yahoo_chart_raw(symbol, "1y", "1d")

    df_15m, m15 = _chart_to_dataframe(chart_15m)
    df_1d, m1d = _chart_to_dataframe(chart_1d)
    meta = m15 or m1d or {}

    return {
        "info": meta_info,
        "meta": meta,
        "df_15m": df_15m,
        "df_1d": df_1d,
    }


def fetch_all_nse_bundles(force: bool = False) -> list[dict[str, Any]]:
    """Fetch all 110+ NSE stock OHLCV bundles in parallel with TTL cache."""
    global _SCAN_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _SCAN_CACHE and (now - _SCAN_CACHE[0]) < CACHE_TTL_SECONDS:
            return _SCAN_CACHE[1]

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(fetch_stock_bundle, stock): stock["symbol"] for stock in NSE_STOCKS}
        for fut in as_completed(futures):
            try:
                bundle = fut.result()
                results.append(bundle)
            except Exception:
                continue

    order_map = {s["symbol"]: idx for idx, s in enumerate(NSE_STOCKS)}
    results.sort(key=lambda b: order_map.get(b["info"]["symbol"], 999))

    with _CACHE_LOCK:
        _SCAN_CACHE = (time.monotonic(), results)
    return results


def fetch_index_bundle(symbol: str, name: str) -> dict[str, Any]:
    """Fetch 15m + 1y daily bundle for an NSE index (^NSEI or ^NSEBANK)."""
    return fetch_stock_bundle({"symbol": symbol, "name": name, "category": "index", "fno": True, "sector": "Index"})


def _fetch_quote_list(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _one(item: dict[str, Any]) -> dict[str, Any]:
        chart = _fetch_yahoo_chart_raw(item["symbol"], "5d", "1d")
        df, meta = _chart_to_dataframe(chart)

        price = meta.get("regularMarketPrice")
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")

        if (price is None or np.isnan(price)) and not df.empty:
            price = float(df["close"].iloc[-1])

        if len(df) >= 2:
            last_close = float(df["close"].iloc[-1])
            prev_day_close = float(df["close"].iloc[-2])
            if price is not None and abs(float(price) - last_close) / max(last_close, 1e-6) < 0.15:
                prev_close = prev_day_close
        elif prev_close is None and not df.empty:
            prev_close = float(df["open"].iloc[-1])

        price_f = round(float(price), 2) if price is not None else 0.0
        prev_f = round(float(prev_close), 2) if prev_close is not None else price_f
        chg = round(price_f - prev_f, 2)
        chg_pct = round((chg / prev_f) * 100.0, 2) if prev_f else 0.0

        return {
            **item,
            "price": price_f,
            "prev_close": prev_f,
            "change": chg,
            "change_pct": chg_pct,
            "ok": price_f > 0,
        }

    out: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=len(tickers) or 4) as pool:
        futures = {pool.submit(_one, item): idx for idx, item in enumerate(tickers)}
        indexed: list[tuple[int, dict[str, Any]]] = []
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                indexed.append((idx, fut.result()))
            except Exception:
                item = tickers[idx]
                indexed.append((idx, {**item, "price": 0.0, "prev_close": 0.0, "change": 0.0, "change_pct": 0.0, "ok": False}))
        indexed.sort(key=lambda x: x[0])
        out = [x[1] for x in indexed]
    return out


def _to_float_clean(raw: str) -> float | None:
    try:
        s = re.sub(r"[^0-9.\-]", "", str(raw or ""))
        if not s or s in ("-", ".", "-."):
            return None
        return float(s)
    except Exception:
        return None


def fetch_stock_fundamentals(symbol: str, live_price: float = 0.0) -> dict[str, Any]:
    """Fetch real Valuation (P/E, Book Value, P/B), ROE/ROCE, Debt/Equity & Quarterly trend from Screener.in."""
    ticker = symbol.strip().upper().replace(".NS", "")
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _FUND_CACHE.get(ticker)
        if cached and (now - cached[0]) < FUND_TTL_SECONDS:
            res = dict(cached[1])
            if live_price > 0 and res.get("book_value") and res["book_value"] > 0:
                res["pb_ratio"] = round(live_price / res["book_value"], 2)
            return res

    def _fetch_screener():
        for suffix in (f"{ticker}/consolidated/", f"{ticker}/"):
            try:
                url = f"https://www.screener.in/company/{suffix}"
                resp = creq.get(url, impersonate="chrome", timeout=7)
                if resp.status_code == 200 and "Stock P/E" in resp.text:
                    return resp.text, url
            except Exception:
                continue
        return "", ""

    def _fetch_nse_meta():
        try:
            from nsepython import nse_quote
            q = nse_quote(ticker)
            er = (q or {}).get("equityResponse") or q
            if isinstance(er, list) and er:
                er = er[0]
            return er if isinstance(er, dict) else {}
        except Exception:
            return {}

    html, source_url = "", ""
    nse_er: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_sc = pool.submit(_fetch_screener)
        f_ns = pool.submit(_fetch_nse_meta)
        try:
            html, source_url = f_sc.result(timeout=8)
        except Exception:
            pass
        try:
            nse_er = f_ns.result(timeout=6)
        except Exception:
            pass

    sec_info = (nse_er.get("secInfo") or {}) if isinstance(nse_er, dict) else {}
    meta_info = (nse_er.get("metaData") or {}) if isinstance(nse_er, dict) else {}
    p_info = (nse_er.get("priceInfo") or {}) if isinstance(nse_er, dict) else {}

    out: dict[str, Any] = {
        "source": "Screener.in + NSE Live Meta" if (html or nse_er) else "Fundamentals Unavailable",
        "source_url": source_url,
        "available": bool(html or nse_er),
        "market_cap": None,
        "stock_pe": _to_float_clean(sec_info.get("pdSymbolPe", "")),
        "sector_pe": _to_float_clean(sec_info.get("pdSectorPe", "")),
        "delivery_pct": _to_float_clean(sec_info.get("deliveryTotradedQuantity", "")),
        "price_band": p_info.get("priceBand") or p_info.get("pPriceBand"),
        "symbol_status": meta_info.get("symbolStatus") or sec_info.get("secStatus") or "NM",
        "industry": sec_info.get("basicIndustry") or sec_info.get("industryInfo"),
        "book_value": None,
        "pb_ratio": None,
        "roce_pct": None,
        "roe_pct": None,
        "dividend_yield_pct": None,
        "debt_to_equity": None,
        "latest_quarter": None,
        "q_sales": None,
        "q_sales_yoy": None,
        "q_profit": None,
        "q_profit_yoy": None,
        "valuation_note": "Data unavailable right now",
        "health_flags": [],
    }

    if html:
        items = re.findall(
            r'<li[^>]*>\s*<span class="name">\s*(.*?)\s*</span>\s*<span class="nowrap value">(.*?)</span>\s*</li>',
            html,
            re.S,
        )
        ratios: dict[str, str] = {}
        for k, v in items:
            key = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", k)).strip()
            val = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", v)).strip()
            ratios[key] = val

        out["market_cap"] = ratios.get("Market Cap")
        out["stock_pe"] = _to_float_clean(ratios.get("Stock P/E", "")) or out["stock_pe"]
        out["book_value"] = _to_float_clean(ratios.get("Book Value", ""))
        out["roce_pct"] = _to_float_clean(ratios.get("ROCE", ""))
        out["roe_pct"] = _to_float_clean(ratios.get("ROE", ""))
        out["dividend_yield_pct"] = _to_float_clean(ratios.get("Dividend Yield", ""))

        ref_px = live_price or _to_float_clean(ratios.get("Current Price", "")) or 0.0
        if ref_px > 0 and out["book_value"] and out["book_value"] > 0:
            out["pb_ratio"] = round(ref_px / out["book_value"], 2)

        # Balance sheet Debt-to-Equity = Borrowings / (Equity Capital + Reserves)
        bs_pos = html.find('id="balance-sheet"')
        if bs_pos != -1:
            bs_end = html.find('id="cash-flow"', bs_pos)
            bs_chunk = html[bs_pos : bs_end if bs_end != -1 else bs_pos + 16000]
            eq_cap = reserves = borrowings = None
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", bs_chunk, re.S):
                cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
                if len(cells) < 2:
                    continue
                lbl = cells[0].replace("&nbsp;", " ").lower()
                last_num = _to_float_clean(cells[-1])
                if "equity capital" in lbl:
                    eq_cap = last_num
                elif "reserves" in lbl:
                    reserves = last_num
                elif "borrowing" in lbl:
                    borrowings = last_num
            if borrowings is not None and eq_cap is not None and reserves is not None:
                net_worth = eq_cap + reserves
                if net_worth > 0:
                    out["debt_to_equity"] = round(borrowings / net_worth, 2)

        # Latest Quarter Sales / Net Profit YoY Growth
        q_pos = html.find('id="quarters"')
        if q_pos != -1:
            q_end = html.find('id="profit-loss"', q_pos)
            q_chunk = html[q_pos : q_end if q_end != -1 else q_pos + 24000]
            prev_lbl = ""
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", q_chunk, re.S):
                cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
                if len(cells) < 2:
                    continue
                lbl = cells[0].replace("&nbsp;", " ").strip()
                if not lbl and len(cells[-1]) >= 5:
                    out["latest_quarter"] = cells[-1]
                elif lbl.lower().startswith("sales"):
                    out["q_sales"] = cells[-1]
                elif "yoy sales" in lbl.lower():
                    out["q_sales_yoy"] = cells[-1]
                elif lbl.lower().startswith("net profit"):
                    out["q_profit"] = cells[-1]
                elif "yoy" in lbl.lower() and ("profit" in lbl.lower() or "net profit" in prev_lbl.lower()):
                    out["q_profit_yoy"] = cells[-1]
                prev_lbl = lbl

        flags: list[str] = []
        pe = out["stock_pe"]
        pb = out["pb_ratio"]
        roe = out["roe_pct"]
        de = out["debt_to_equity"]
        if pe is not None and pe > 45:
            flags.append(f"High P/E ({pe}x) — Valuation mehanga/stretched ho sakta hai")
        elif pe is not None and pe <= 20:
            flags.append(f"Reasonable/Low P/E ({pe}x)")
        if pb is not None and pb < 1.2:
            flags.append(f"Low P/B ({pb}x) — Par sirf low P/B se quality prove nahi hoti (ROE {roe or 'N/A'}% check karein)")
        elif pb is not None and pb > 8.0:
            flags.append(f"High P/B ({pb}x) — Price book value se kaafi upar")
        if roe is not None and roe < 10.0:
            flags.append(f"Kamzor ROE ({roe}% < 10%)")
        if de is not None and de > 1.5:
            flags.append(f"High Debt/Equity ({de}x) — Karz zyada hai (Bank/NBFC ko chhodkar savdhani rakhein)")
        if not flags:
            flags.append("Healthy valuation & return ratios")
        out["health_flags"] = flags
        out["valuation_note"] = flags[0]

    with _CACHE_LOCK:
        _FUND_CACHE[ticker] = (time.monotonic(), out)
    return out


def fetch_gift_nifty(force: bool = False) -> dict[str, Any]:
    """Fetch live GIFT NIFTY quote from 5paisa public page (100% real data, zero fake fallback)."""
    global _GIFT_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _GIFT_CACHE and (now - _GIFT_CACHE[0]) < GIFT_TTL_SECONDS:
            return _GIFT_CACHE[1]

    base = {
        "symbol": "GIFTNIFTY",
        "name": "GIFT Nifty",
        "short": "GIFT NIFTY",
        "region": "Gift City",
        "weight": 1.3,
        "unit": "",
        "price": 0.0,
        "prev_close": 0.0,
        "change": 0.0,
        "change_pct": 0.0,
        "ok": False,
        "updated_at": "",
    }
    try:
        resp = creq.get("https://www.5paisa.com/share-market-today/gift-nifty", impersonate="chrome", timeout=6)
        if resp.status_code == 200:
            plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", resp.text))
            m = re.search(
                r"Gift Nifty\s+([0-9,]+\.?[0-9]*)\s+([+\-]?[0-9,]+\.?[0-9]*)\s+\(([+\-]?[0-9.]+)%\)(?:\s+Updated as on\s+([A-Za-z0-9,: ]+IST))?",
                plain,
                re.I,
            )
            if m:
                px = float(m.group(1).replace(",", ""))
                chg = float(m.group(2).replace(",", ""))
                chg_pct = float(m.group(3))
                base.update(
                    {
                        "price": round(px, 2),
                        "prev_close": round(px - chg, 2),
                        "change": round(chg, 2),
                        "change_pct": round(chg_pct, 2),
                        "ok": px > 0,
                        "updated_at": (m.group(4) or "").strip(),
                    }
                )
    except Exception:
        pass

    with _CACHE_LOCK:
        _GIFT_CACHE = (time.monotonic(), base)
    return base


def fetch_world_quotes(force: bool = False) -> list[dict[str, Any]]:
    """Fetch live quotes and % change for GIFT Nifty + Indian & Global market indicators."""
    global _WORLD_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _WORLD_CACHE and (now - _WORLD_CACHE[0]) < CACHE_TTL_SECONDS:
            return _WORLD_CACHE[1]

    gift_quote = fetch_gift_nifty(force=force)
    quotes = [gift_quote] + _fetch_quote_list(WORLD_TICKERS)
    with _CACHE_LOCK:
        _WORLD_CACHE = (time.monotonic(), quotes)
    return quotes


def fetch_sector_performance(force: bool = False) -> list[dict[str, Any]]:
    """Fetch live performance of all 9 NSE Sector Indices sorted strongest first."""
    global _SECTOR_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _SECTOR_CACHE and (now - _SECTOR_CACHE[0]) < CACHE_TTL_SECONDS:
            return _SECTOR_CACHE[1]

    sectors = _fetch_quote_list(SECTOR_INDICES)
    sectors.sort(key=lambda s: s.get("change_pct", 0.0), reverse=True)
    for rank, s in enumerate(sectors, start=1):
        s["rank"] = rank
    with _CACHE_LOCK:
        _SECTOR_CACHE = (time.monotonic(), sectors)
    return sectors


def fetch_nse_mwpl_data(force: bool = False) -> dict[str, dict[str, Any]]:
    """Fetch real NSE F&O Ban list & MWPL % from official NSE archive CSV/ZIP (100% free, 15m cached)."""
    global _MWPL_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _MWPL_CACHE and (now - _MWPL_CACHE[0]) < MWPL_CACHE_TTL_SECONDS:
            return _MWPL_CACHE[1]

    mwpl_map: dict[str, dict[str, Any]] = {}
    ban_set: set[str] = set()

    # 1. Fetch official fo_secban.csv
    for url in (
        "https://nsearchives.nseindia.com/content/fo/fo_secban.csv",
        "https://archives.nseindia.com/content/fo/fo_secban.csv",
    ):
        try:
            r = creq.get(url, impersonate="chrome", timeout=6.0)
            if r.status_code == 200 and "," in r.text:
                for line in r.text.splitlines():
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 2 and parts[0].isdigit():
                        ban_set.add(parts[1].upper())
                break
        except Exception:
            continue

    # 2. Fetch latest combineoi_DDMMYYYY.zip (try today back up to 5 days for weekends/holidays)
    now_ist = datetime.now(IST)
    for days_back in range(0, 5):
        dt_try = now_ist - timedelta(days=days_back)
        ddmmyyyy = dt_try.strftime("%d%m%Y")
        found = False
        for host in ("https://nsearchives.nseindia.com", "https://archives.nseindia.com"):
            url = f"{host}/archives/nsccl/mwpl/combineoi_{ddmmyyyy}.zip"
            try:
                resp = creq.get(url, impersonate="chrome", timeout=8.0)
                if resp.status_code == 200 and len(resp.content) > 500:
                    zf = zipfile.ZipFile(io.BytesIO(resp.content))
                    csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                    if csv_names:
                        df_m = pd.read_csv(zf.open(csv_names[0]))
                        df_m.columns = [c.strip() for c in df_m.columns]
                        sym_col = next((c for c in df_m.columns if "NSE Symbol" in c), None)
                        mwpl_col = next((c for c in df_m.columns if c == "MWPL"), None)
                        oi_col = next((c for c in df_m.columns if c == "Open Interest"), None)
                        lim_col = next((c for c in df_m.columns if "Limit" in c), None)
                        if sym_col and mwpl_col and oi_col:
                            for _, row in df_m.iterrows():
                                sym = str(row[sym_col]).strip().upper()
                                try:
                                    mwpl_val = float(row[mwpl_col])
                                    oi_val = float(row[oi_col])
                                except Exception:
                                    continue
                                if mwpl_val <= 0:
                                    continue
                                pct = round((oi_val / mwpl_val) * 100.0, 2)
                                lim_str = str(row[lim_col]).strip() if lim_col else ""
                                in_ban = sym in ban_set or ("no fresh" in lim_str.lower())
                                mwpl_map[sym] = {
                                    "mwpl_pct": pct,
                                    "mwpl": int(mwpl_val),
                                    "oi": int(oi_val),
                                    "in_ban": in_ban,
                                    "limit_note": lim_str,
                                    "date": str(row.get("Date", ddmmyyyy)).strip(),
                                }
                            found = True
                            break
            except Exception:
                continue
        if found:
            break

    # Ensure any ban_set symbol not in combineoi is still marked
    for sym in ban_set:
        if sym not in mwpl_map:
            mwpl_map[sym] = {"mwpl_pct": 95.0, "mwpl": 0, "oi": 0, "in_ban": True, "limit_note": "In F&O Ban", "date": now_ist.strftime("%d-%b-%Y")}

    with _CACHE_LOCK:
        _MWPL_CACHE = (time.monotonic(), mwpl_map)
    return mwpl_map


def search_nse_symbol(query: str, limit: int = 8) -> list[dict[str, str]]:
    """Search Yahoo Finance public symbol directory for NSE (.NS) stocks matching a query or company name."""
    q = (query or "").strip()
    if not q:
        return []
    url = f"https://query2.finance.yahoo.com/v1/finance/search?q={requests.utils.quote(q)}&quotesCount=15&newsCount=0"
    quotes: list[dict[str, Any]] = []
    try:
        resp = creq.get(url, impersonate="chrome", timeout=6)
        if resp.status_code == 200:
            quotes = (resp.json() or {}).get("quotes") or []
    except Exception:
        quotes = []

    if not quotes:
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            if resp.status_code == 200:
                quotes = (resp.json() or {}).get("quotes") or []
        except Exception:
            quotes = []

    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in quotes:
        sym = str(item.get("symbol") or "").upper()
        if not sym.endswith(".NS") or sym in seen:
            continue
        seen.add(sym)
        name = str(item.get("shortname") or item.get("longname") or sym.replace(".NS", "")).strip()
        out.append({"symbol": sym, "ticker": sym.replace(".NS", ""), "name": name})
        if len(out) >= limit:
            break
    return out


def _to_float_clean(raw: str) -> float | None:
    try:
        s = re.sub(r"[^0-9.\-]", "", str(raw or ""))
        if not s or s in ("-", ".", "-."):
            return None
        return float(s)
    except Exception:
        return None


def fetch_stock_fundamentals(symbol: str, live_price: float = 0.0) -> dict[str, Any]:
    """Fetch real Valuation (P/E, Book Value, P/B), ROE/ROCE, Debt/Equity & Quarterly trend from Screener.in."""
    ticker = symbol.strip().upper().replace(".NS", "")
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _FUND_CACHE.get(ticker)
        if cached and (now - cached[0]) < FUND_TTL_SECONDS:
            res = dict(cached[1])
            if live_price > 0 and res.get("book_value") and res["book_value"] > 0:
                res["pb_ratio"] = round(live_price / res["book_value"], 2)
            return res

    def _fetch_screener():
        for suffix in (f"{ticker}/consolidated/", f"{ticker}/"):
            try:
                url = f"https://www.screener.in/company/{suffix}"
                resp = creq.get(url, impersonate="chrome", timeout=7)
                if resp.status_code == 200 and "Stock P/E" in resp.text:
                    return resp.text, url
            except Exception:
                continue
        return "", ""

    def _fetch_nse_meta():
        try:
            from nsepython import nse_quote
            q = nse_quote(ticker)
            er = (q or {}).get("equityResponse") or q
            if isinstance(er, list) and er:
                er = er[0]
            return er if isinstance(er, dict) else {}
        except Exception:
            return {}

    html, source_url = "", ""
    nse_er: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_sc = pool.submit(_fetch_screener)
        f_ns = pool.submit(_fetch_nse_meta)
        try:
            html, source_url = f_sc.result(timeout=8)
        except Exception:
            pass
        try:
            nse_er = f_ns.result(timeout=6)
        except Exception:
            pass

    sec_info = (nse_er.get("secInfo") or {}) if isinstance(nse_er, dict) else {}
    meta_info = (nse_er.get("metaData") or {}) if isinstance(nse_er, dict) else {}
    p_info = (nse_er.get("priceInfo") or {}) if isinstance(nse_er, dict) else {}

    out: dict[str, Any] = {
        "source": "Screener.in + NSE Live Meta" if (html or nse_er) else "Fundamentals Unavailable",
        "source_url": source_url,
        "available": bool(html or nse_er),
        "market_cap": None,
        "stock_pe": _to_float_clean(sec_info.get("pdSymbolPe", "")),
        "sector_pe": _to_float_clean(sec_info.get("pdSectorPe", "")),
        "delivery_pct": _to_float_clean(sec_info.get("deliveryTotradedQuantity", "")),
        "price_band": p_info.get("priceBand") or p_info.get("pPriceBand"),
        "symbol_status": meta_info.get("symbolStatus") or sec_info.get("secStatus") or "NM",
        "industry": sec_info.get("basicIndustry") or sec_info.get("industryInfo"),
        "book_value": None,
        "pb_ratio": None,
        "roce_pct": None,
        "roe_pct": None,
        "dividend_yield_pct": None,
        "debt_to_equity": None,
        "latest_quarter": None,
        "q_sales": None,
        "q_sales_yoy": None,
        "q_profit": None,
        "q_profit_yoy": None,
        "valuation_note": "Data unavailable right now",
        "health_flags": [],
    }

    if html:
        items = re.findall(
            r'<li[^>]*>\s*<span class="name">\s*(.*?)\s*</span>\s*<span class="nowrap value">(.*?)</span>\s*</li>',
            html,
            re.S,
        )
        ratios: dict[str, str] = {}
        for k, v in items:
            key = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", k)).strip()
            val = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", v)).strip()
            ratios[key] = val

        out["market_cap"] = ratios.get("Market Cap")
        out["stock_pe"] = _to_float_clean(ratios.get("Stock P/E", "")) or out["stock_pe"]
        out["book_value"] = _to_float_clean(ratios.get("Book Value", ""))
        out["roce_pct"] = _to_float_clean(ratios.get("ROCE", ""))
        out["roe_pct"] = _to_float_clean(ratios.get("ROE", ""))
        out["dividend_yield_pct"] = _to_float_clean(ratios.get("Dividend Yield", ""))

        ref_px = live_price or _to_float_clean(ratios.get("Current Price", "")) or 0.0
        if ref_px > 0 and out["book_value"] and out["book_value"] > 0:
            out["pb_ratio"] = round(ref_px / out["book_value"], 2)

        # Balance sheet Debt-to-Equity = Borrowings / (Equity Capital + Reserves)
        bs_pos = html.find('id="balance-sheet"')
        if bs_pos != -1:
            bs_end = html.find('id="cash-flow"', bs_pos)
            bs_chunk = html[bs_pos : bs_end if bs_end != -1 else bs_pos + 16000]
            eq_cap = reserves = borrowings = None
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", bs_chunk, re.S):
                cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
                if len(cells) < 2:
                    continue
                lbl = cells[0].replace("&nbsp;", " ").lower()
                last_num = _to_float_clean(cells[-1])
                if "equity capital" in lbl:
                    eq_cap = last_num
                elif "reserves" in lbl:
                    reserves = last_num
                elif "borrowing" in lbl:
                    borrowings = last_num
            if borrowings is not None and eq_cap is not None and reserves is not None:
                net_worth = eq_cap + reserves
                if net_worth > 0:
                    out["debt_to_equity"] = round(borrowings / net_worth, 2)

        # Latest Quarter Sales / Net Profit YoY Growth
        q_pos = html.find('id="quarters"')
        if q_pos != -1:
            q_end = html.find('id="profit-loss"', q_pos)
            q_chunk = html[q_pos : q_end if q_end != -1 else q_pos + 24000]
            prev_lbl = ""
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", q_chunk, re.S):
                cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
                if len(cells) < 2:
                    continue
                lbl = cells[0].replace("&nbsp;", " ").strip()
                if not lbl and len(cells[-1]) >= 5:
                    out["latest_quarter"] = cells[-1]
                elif lbl.lower().startswith("sales"):
                    out["q_sales"] = cells[-1]
                elif "yoy sales" in lbl.lower():
                    out["q_sales_yoy"] = cells[-1]
                elif lbl.lower().startswith("net profit"):
                    out["q_profit"] = cells[-1]
                elif "yoy" in lbl.lower() and ("profit" in lbl.lower() or "net profit" in prev_lbl.lower()):
                    out["q_profit_yoy"] = cells[-1]
                prev_lbl = lbl

        flags: list[str] = []
        pe = out["stock_pe"]
        pb = out["pb_ratio"]
        roe = out["roe_pct"]
        de = out["debt_to_equity"]
        if pe is not None and pe > 45:
            flags.append(f"High P/E ({pe}x) — Valuation mehanga/stretched ho sakta hai")
        elif pe is not None and pe <= 20:
            flags.append(f"Reasonable/Low P/E ({pe}x)")
        if pb is not None and pb < 1.2:
            flags.append(f"Low P/B ({pb}x) — Par sirf low P/B se quality prove nahi hoti (ROE {roe or 'N/A'}% check karein)")
        elif pb is not None and pb > 8.0:
            flags.append(f"High P/B ({pb}x) — Price book value se kaafi upar")
        if roe is not None and roe < 10.0:
            flags.append(f"Kamzor ROE ({roe}% < 10%)")
        if de is not None and de > 1.5:
            flags.append(f"High Debt/Equity ({de}x) — Karz zyada hai (Bank/NBFC ko chhodkar savdhani rakhein)")
        if not flags:
            flags.append("Healthy valuation & return ratios")
        out["health_flags"] = flags
        out["valuation_note"] = flags[0]

    with _CACHE_LOCK:
        _FUND_CACHE[ticker] = (time.monotonic(), out)
    return out
