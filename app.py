"""Floworx Smart Trade Pro (Hindi & English) — ₹0 Cost Local Server on 127.0.0.1:5000."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
import os
import sys
import threading
import time
from flask import Flask, Response, jsonify, render_template, request, send_from_directory
from flask_cors import CORS

from backend.database import (
    close_paper_trade_manual,
    get_alerts,
    get_paper_portfolio,
    get_pinned_stocks,
    init_db,
    mark_alerts_read,
    place_paper_trade,
    reset_paper_account,
    toggle_pinned_stock,
)
from backend.market_data import (
    fetch_all_nse_bundles,
    fetch_nse_mwpl_data,
    fetch_sector_performance,
    fetch_stock_bundle,
    fetch_stock_fundamentals,
    fetch_world_quotes,
    is_nse_market_open,
    search_nse_symbol,
)
from backend.notifier import get_cached_candles, get_cached_snapshot, run_full_scan_and_process, start_background_scanner
from backend.option_chain import fetch_option_chain_summary
from backend.strategy_engine import analyze_stock_bundle, compute_world_market_bias
from backend.universe import NSE_STOCKS

_CUSTOM_LOCK = threading.Lock()
_CUSTOM_CACHE: dict[str, tuple[float, dict]] = {}
_CUSTOM_TTL = 30.0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)
app.config["TEMPLATES_AUTO_RELOAD"] = True
CORS(app)


def _get_site_config() -> dict[str, str]:
    site_url = os.environ.get("SITE_URL", "https://floworx.in").strip().rstrip("/") or "https://floworx.in"
    return {
        "site_url": site_url,
        "adsense_client_id": os.environ.get("ADSENSE_CLIENT_ID", "").strip(),
        "partner_demat_url": os.environ.get("PARTNER_DEMAT_URL", "").strip(),
        "partner_broker_name": os.environ.get("PARTNER_BROKER_NAME", "SEBI-Registered Partner Broker").strip(),
    }


@app.route("/")
def index():
    cfg = _get_site_config()
    return render_template("index.html", **cfg)


@app.route("/robots.txt")
def robots_txt():
    cfg = _get_site_config()
    body = "\n".join([
        "User-agent: *",
        "Allow: /",
        "Disallow: /api/",
        "",
        f"Sitemap: {cfg['site_url']}/sitemap.xml",
        "",
    ])
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    cfg = _get_site_config()
    base = cfg["site_url"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = [
        (f"{base}/", "1.0", "always"),
        (f"{base}/about", "0.8", "weekly"),
        (f"{base}/privacy-policy", "0.5", "monthly"),
        (f"{base}/terms", "0.5", "monthly"),
    ]
    for item in NSE_STOCKS:
        tkr = item["symbol"].replace(".NS", "").upper()
        urls.append((f"{base}/stock/{tkr}", "0.8", "hourly"))
    items = "\n".join(
        f"  <url><loc>{u}</loc><lastmod>{today}</lastmod><changefreq>{cf}</changefreq><priority>{pr}</priority></url>"
        for u, pr, cf in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{items}\n"
        "</urlset>\n"
    )
    return Response(xml, mimetype="application/xml")


@app.route("/llms.txt")
def llms_txt():
    cfg = _get_site_config()
    base = cfg["site_url"]
    body = f"""# Floworx Smart Trade Pro

> Real-time NSE (National Stock Exchange of India) equity screener, intraday momentum scanner, option chain analyzer (Nifty 50, Bank Nifty & F&O), and multi-factor technical + fundamental audit platform.

## Coverage & Geography
- Primary Market: India (NSE Equities, Nifty 50, Bank Nifty, F&O Derivatives, Small/Mid/Large-Cap NSE stocks)
- Currency: INR (₹)
- Timezone: IST (Asia/Kolkata, 9:15 AM - 3:30 PM NSE market hours)
- Website: {base}/

## Core Analytical Capabilities
- Multi-Timeframe Technical Screening (Daily 200/50 EMA, 1H 20 EMA, 15m VWAP, RSI 14, ADX 14, Pivot Levels, ORB)
- Candlestick Structure & Volume Surge Detection (>= 1.8x 10-day average)
- Anti-Trap Risk Gates (Sideways ADX < 20 guard, chasing spike filter, upper-wick rejection, circuit safety)
- Corporate Fundamentals Snapshot (P/E, Sector P/E, Book Value, P/B, ROE, ROCE, Debt-to-Equity, Delivery %, Quarterly Sales/Profit)
- Derivatives Context (Put-Call Ratio, Max Pain, Call Resistance OI, Put Support OI, ITM/ATM Strike Mapping)

## Important Regulatory Disclaimer
Floworx Smart Trade Pro is an automated software analytics and screening tool for educational and informational purposes only. It is NOT a SEBI-registered investment advisor or research analyst and does not issue buy/sell tips or guaranteed return advice.

## Key Pages
- Terminal Home: {base}/
- About & Methodology: {base}/about
- Privacy Policy: {base}/privacy-policy
- Terms & SEBI Disclaimer: {base}/terms
"""
    return Response(body, mimetype="text/plain; charset=utf-8")


@app.route("/ads.txt")
def ads_txt():
    pub_line = os.environ.get("ADSENSE_PUBLISHER_LINE", "").strip()
    if pub_line:
        return Response(pub_line + "\n", mimetype="text/plain")
    return Response("# Configure ADSENSE_PUBLISHER_LINE env var once Google AdSense approves your custom domain.\n", mimetype="text/plain")


@app.route("/about")
def page_about():
    cfg = _get_site_config()
    body_html = """
    <p><strong>Floworx Smart Trade Pro</strong> is an automated Indian equity and derivatives market analytics terminal built for NSE traders and investors. It scans over 120 NSE equities alongside Nifty 50, Bank Nifty, GIFT Nifty, India VIX, and 9 NSE sector indices.</p>
    <h2 class="text-lg font-bold text-white pt-2">Multi-Factor Audit Methodology</h2>
    <ul class="list-disc pl-5 space-y-1.5">
      <li><strong>Multi-Timeframe Trend:</strong> Aligns Daily 200/50 EMA, 1-hour 20 EMA, and 15-minute VWAP intraday structure.</li>
      <li><strong>Momentum &amp; Trend Strength:</strong> Evaluates RSI(14), ADX(14), candlestick rejection patterns, and volume surge ratio against 10-day averages.</li>
      <li><strong>Anti-Trap Risk Filters:</strong> Automatically flags sideways low-ADX regimes, chasing spikes, upper-wick reversals, and circuit-locked illiquid counters.</li>
      <li><strong>Valuation &amp; Delivery Snapshot:</strong> Displays Stock P/E vs Sector P/E, P/B, Book Value, ROE, ROCE, Debt-to-Equity, Delivery %, and quarterly revenue trends.</li>
      <li><strong>Derivatives Context:</strong> Summarizes Put-Call Ratio (PCR), Max Pain, OI support/resistance walls, and ITM/ATM strike mapping.</li>
    </ul>
    <h2 class="text-lg font-bold text-white pt-2">Compliance Notice</h2>
    <p>Floworx Smart Trade Pro is strictly a software screening tool. We are not SEBI-registered investment advisors or research analysts. Consult a SEBI-registered financial advisor prior to placing any live trades.</p>
    """
    return render_template(
        "page.html",
        page_title="About Floworx Smart Trade Pro",
        eyebrow="Platform & Methodology",
        meta_desc="Automated NSE equity scanner, intraday momentum desk, and multi-factor fundamental audit methodology for Indian markets.",
        page_path="/about",
        body_html=body_html,
        **cfg,
    )


@app.route("/privacy-policy")
def page_privacy():
    cfg = _get_site_config()
    body_html = """
    <p><strong>Floworx Smart Trade Pro</strong> respects user privacy. Using this live market terminal does not require user registration or banking/broker credentials.</p>
    <h2 class="text-lg font-bold text-white pt-2">Information We Process</h2>
    <ul class="list-disc pl-5 space-y-1.5">
      <li><strong>Watchlist &amp; Journal Data:</strong> Pinned stock symbols and saved journal entries are stored strictly to power your watchlist and trade tracker views.</li>
      <li><strong>Market Feeds:</strong> Live quotes, option chains, and company ratios are retrieved from public financial data endpoints without collecting personal financial information.</li>
      <li><strong>Cookies &amp; Advertising:</strong> Third-party advertising partners (such as Google AdSense, if enabled on custom domains) may use cookies to serve relevant ads in accordance with standard Google publisher policies.</li>
    </ul>
    """
    return render_template(
        "page.html",
        page_title="Privacy Policy",
        eyebrow="Legal & Data Transparency",
        meta_desc="Privacy Policy for Floworx Smart Trade Pro NSE market analytics platform.",
        page_path="/privacy-policy",
        body_html=body_html,
        **cfg,
    )


@app.route("/terms")
def page_terms():
    cfg = _get_site_config()
    body_html = """
    <p>By accessing <strong>Floworx Smart Trade Pro</strong>, you acknowledge and agree that all price levels, technical scores, option strikes, and fundamental snapshots are generated purely by automated software algorithms for informational and educational study.</p>
    <h2 class="text-lg font-bold text-white pt-2">No SEBI Advisory &amp; No Profit Guarantee</h2>
    <p>We are <strong>NOT SEBI-registered investment advisors or research analysts</strong>. No content on this website constitutes a recommendation, solicitation, or tip to buy or sell any security or derivative on the NSE. Equity and F&amp;O markets carry substantial risk of capital loss. Always consult your SEBI-registered financial advisor before investing.</p>
    """
    return render_template(
        "page.html",
        page_title="Terms of Use & SEBI Disclaimer",
        eyebrow="Regulatory Disclosure",
        meta_desc="Terms of Use and SEBI non-advisory risk disclosure for Floworx Smart Trade Pro.",
        page_path="/terms",
        body_html=body_html,
        **cfg,
    )


@app.route("/stock/<ticker>")
def page_stock_seo(ticker: str):
    cfg = _get_site_config()
    clean_tkr = ticker.strip().upper().replace(".NS", "")
    sym = f"{clean_tkr}.NS"
    meta = next((x for x in NSE_STOCKS if x["symbol"].upper() == sym), None)
    company_name = meta["name"] if meta else clean_tkr
    sector = meta["sector"] if meta else "NSE India"
    fno = bool(meta.get("fno")) if meta else False
    stock_obj = None
    try:
        from backend.notifier import _SNAPSHOT_CACHE
        if _SNAPSHOT_CACHE and isinstance(_SNAPSHOT_CACHE, dict):
            stock_obj = next((s for s in _SNAPSHOT_CACHE.get("stocks", []) if s["ticker"].upper() == clean_tkr), None)
    except Exception:
        stock_obj = None
    return render_template(
        "stock.html",
        ticker=clean_tkr,
        company_name=company_name,
        sector=sector,
        fno=fno,
        stock=stock_obj,
        **cfg,
    )


@app.route("/manifest.json")
def manifest():
    return send_from_directory(
        os.path.join(BASE_DIR, "static"),
        "manifest.json",
        mimetype="application/manifest+json",
    )


@app.route("/sw.js")
def service_worker():
    resp = send_from_directory(
        os.path.join(BASE_DIR, "static"),
        "sw.js",
        mimetype="application/javascript",
    )
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.route("/api/health")
def api_health():
    return jsonify({"status": "ok", "app": "Floworx Smart Trade Pro", "session": is_nse_market_open()})


@app.route("/api/world-market")
def api_world_market():
    force = request.args.get("force") == "1"
    quotes = fetch_world_quotes(force=force)
    bias = compute_world_market_bias(quotes)
    bias["sectors"] = fetch_sector_performance(force=force)
    bias["session"] = is_nse_market_open()
    return jsonify(bias)


@app.route("/api/live-nse")
def api_live_nse():
    force = request.args.get("force") == "1"
    snap = get_cached_snapshot(force=force)
    return jsonify(snap)


@app.route("/api/options-radar")
def api_options_radar():
    force = request.args.get("force") == "1"
    snap = get_cached_snapshot(force=force)
    return jsonify(
        {
            "session": snap["session"],
            "world_market": snap["world_market"],
            "options_radar": snap["options_radar"],
        }
    )


def _analyze_custom_nse_symbol(sym_upper: str, snap: dict, custom_name: str | None = None) -> dict | None:
    """Fetch and run 12-point live analysis on ANY NSE symbol outside the default 120-stock scan."""
    now = time.monotonic()
    with _CUSTOM_LOCK:
        cached = _CUSTOM_CACHE.get(sym_upper)
        if cached and (now - cached[0]) < _CUSTOM_TTL:
            return cached[1]

    meta_info = {
        "symbol": sym_upper,
        "name": custom_name or sym_upper.replace(".NS", ""),
        "category": "custom",
        "fno": True,
        "sector": "NSE",
    }
    bundle = fetch_stock_bundle(meta_info)
    if bundle["df_15m"].empty and bundle["df_1d"].empty:
        return None

    sector_map = {s["sector_key"]: s for s in snap.get("sectors", [])}
    mwpl_map = fetch_nse_mwpl_data(force=False)
    mwpl_info = mwpl_map.get(sym_upper.replace(".NS", ""))
    oc_summary = fetch_option_chain_summary(sym_upper, 0.0, bias="SIDEWAYS")
    analyzed = analyze_stock_bundle(
        bundle,
        world_bias=snap.get("world_market", {"bias": "NEUTRAL"}),
        sector_map=sector_map,
        session_info=snap.get("session", is_nse_market_open()),
        option_chain_summary=oc_summary if oc_summary.get("is_live_oi") else None,
        mwpl_info=mwpl_info,
    )
    if not analyzed:
        return None

    df = bundle["df_15m"] if len(bundle["df_15m"]) >= 15 else bundle["df_1d"]
    analyzed["candles"] = [
        {
            "time": int(row["dt"].timestamp()),
            "open": round(float(row["open"]), 2),
            "high": round(float(row["high"]), 2),
            "low": round(float(row["low"]), 2),
            "close": round(float(row["close"]), 2),
            "volume": int(row["volume"]),
        }
        for _, row in df.tail(45).iterrows()
    ]
    with _CUSTOM_LOCK:
        _CUSTOM_CACHE[sym_upper] = (time.monotonic(), analyzed)
    return analyzed


@app.route("/api/search-nse")
def api_search_nse():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"ok": True, "results": []})
    return jsonify({"ok": True, "results": search_nse_symbol(q, limit=8)})


@app.route("/api/stock-xray/<symbol>")
def api_stock_xray(symbol: str):
    """Return full 12-point audit + live Option Chain for ANY NSE stock (exact, prefix/name, or Yahoo NSE directory)."""
    snap = get_cached_snapshot(force=False)
    raw_q = symbol.strip()
    raw_upper = raw_q.upper().replace(".NS", "")
    sym_upper = raw_q.upper()
    if not sym_upper.endswith(".NS") and not sym_upper.startswith("^"):
        sym_upper = sym_upper + ".NS"

    stocks = snap["stocks"]
    match = next((s for s in stocks if s["symbol"].upper() == sym_upper), None)
    if not match and len(raw_upper) >= 2:
        match = next((s for s in stocks if s["ticker"].upper().startswith(raw_upper)), None)
    if not match and len(raw_upper) >= 3:
        match = next((s for s in stocks if raw_upper in s["name"].upper()), None)

    if match:
        stock_payload = dict(match)
        resolved_sym = match["symbol"].upper()
        if "candles" not in stock_payload:
            cached_c = get_cached_candles(resolved_sym)
            if cached_c:
                stock_payload["candles"] = cached_c
            else:
                b = fetch_stock_bundle({
                    "symbol": resolved_sym,
                    "name": match.get("name", resolved_sym),
                    "category": match.get("category", "largecap"),
                    "fno": match.get("fno", False),
                    "sector": match.get("sector", "NSE"),
                })
                df = b["df_15m"] if len(b["df_15m"]) >= 15 else b["df_1d"]
                stock_payload["candles"] = [
                    {
                        "time": int(row["dt"].timestamp()),
                        "open": round(float(row["open"]), 2),
                        "high": round(float(row["high"]), 2),
                        "low": round(float(row["low"]), 2),
                        "close": round(float(row["close"]), 2),
                        "volume": int(row["volume"]),
                    }
                    for _, row in df.tail(45).iterrows()
                ]
    else:
        custom = _analyze_custom_nse_symbol(sym_upper, snap)
        if not custom:
            nse_hits = search_nse_symbol(raw_q.replace(".NS", ""), limit=5)
            for hit in nse_hits:
                custom = _analyze_custom_nse_symbol(hit["symbol"], snap, custom_name=hit["name"])
                if custom:
                    break
        if not custom:
            return jsonify({"ok": False, "error": f"'{raw_upper}' NSE par nahi mila. Sahi share naam ya symbol daalein (jaise RECLTD, RELIANCE, DMART)."}), 404
        stock_payload = dict(custom)

    oc = None
    fundamentals: dict = {"available": False, "source": "Fundamentals Unavailable"}
    xray_pool = ThreadPoolExecutor(max_workers=2)
    try:
        f_oc = xray_pool.submit(
            fetch_option_chain_summary,
            stock_payload["symbol"],
            stock_payload["price"],
            stock_payload.get("pivots"),
            stock_payload.get("direction", "BULLISH"),
        ) if stock_payload.get("fno") else None
        f_fn = xray_pool.submit(fetch_stock_fundamentals, stock_payload["symbol"], stock_payload["price"])
        if f_oc is not None:
            try:
                oc = f_oc.result(timeout=7.0)
            except Exception:
                oc = None
        try:
            fundamentals = f_fn.result(timeout=7.5)
        except Exception:
            pass
    finally:
        xray_pool.shutdown(wait=False, cancel_futures=True)
    return jsonify({"ok": True, "stock": stock_payload, "option_chain": oc, "fundamentals": fundamentals})


@app.route("/api/public-url")
def api_public_url():
    url_file = os.path.join(BASE_DIR, "live_url.txt")
    live_url = ""
    if os.path.exists(url_file):
        try:
            with open(url_file, "r", encoding="utf-8") as f:
                live_url = f.read().strip()
        except Exception:
            live_url = ""
    return jsonify({"ok": True, "live_url": live_url})


@app.route("/api/pinned")
def api_pinned_list():
    """Return user's pinned shares enriched with live price, target, SL and score."""
    snap = get_cached_snapshot(force=False)
    by_sym = {s["symbol"].upper(): s for s in snap.get("stocks", [])}
    rows = get_pinned_stocks()
    items = []
    for row in rows:
        sym = row["symbol"].upper()
        live = by_sym.get(sym) or _analyze_custom_nse_symbol(sym, snap)
        if live:
            items.append({**live, "pinned_at": row["pinned_at"]})
        else:
            items.append({"symbol": sym, "ticker": row["ticker"], "name": row["name"], "pinned_at": row["pinned_at"], "unavailable": True})
    return jsonify({"ok": True, "pinned": items})


@app.route("/api/pinned/toggle", methods=["POST"])
def api_pinned_toggle():
    data = request.get_json(silent=True) or {}
    sym = str(data.get("symbol", "")).strip()
    if not sym:
        return jsonify({"ok": False, "error": "Missing symbol"}), 400
    res = toggle_pinned_stock(sym, data.get("ticker"), data.get("name"))
    return jsonify(res)


@app.route("/api/scan-now", methods=["POST"])
def api_scan_now():
    deep_mode = request.args.get("deep") == "1"
    snap = run_full_scan_and_process(force=True, trigger_notifications=True)
    snap["deep_scan_requested"] = deep_mode
    return jsonify(snap)


@app.route("/api/alerts")
def api_alerts():
    return jsonify(get_alerts(limit=50))


@app.route("/api/alerts/read", methods=["POST"])
def api_alerts_read():
    mark_alerts_read()
    return jsonify({"ok": True})


@app.route("/api/paper-trades")
def api_paper_trades():
    return jsonify(get_paper_portfolio())


@app.route("/api/paper-trades/buy", methods=["POST"])
def api_paper_trades_buy():
    data = request.get_json(silent=True) or {}
    required = ("symbol", "ticker", "name", "side", "qty", "entry_price", "target_price", "stop_loss")
    for k in required:
        if k not in data:
            return jsonify({"ok": False, "error": f"Missing field: {k}"}), 400

    res = place_paper_trade(
        symbol=str(data["symbol"]),
        ticker=str(data["ticker"]),
        name=str(data["name"]),
        side=str(data["side"]),
        qty=int(data["qty"]),
        entry_price=float(data["entry_price"]),
        target_price=float(data["target_price"]),
        stop_loss=float(data["stop_loss"]),
        strategy=str(data.get("strategy", "Manual Live Trade")),
        score=int(data.get("score", 0)),
        instrument_type=str(data.get("instrument_type", "SHARE")),
    )
    status_code = 200 if res.get("ok") else 400
    return jsonify(res), status_code


@app.route("/api/paper-trades/close", methods=["POST"])
def api_paper_trades_close():
    data = request.get_json(silent=True) or {}
    trade_id = data.get("trade_id")
    if not trade_id:
        return jsonify({"ok": False, "error": "Missing trade_id"}), 400
    live_price = data.get("live_price")
    res = close_paper_trade_manual(int(trade_id), float(live_price) if live_price else None)
    status_code = 200 if res.get("ok") else 400
    return jsonify(res), status_code


@app.route("/api/paper-trades/reset", methods=["POST"])
def api_paper_trades_reset():
    return jsonify(reset_paper_account())


def create_app(start_worker: bool = True) -> Flask:
    init_db()
    if start_worker:
        scan_interval = 20 if os.environ.get("RENDER") else 10
        start_background_scanner(interval_seconds=scan_interval)
    return app


def _ensure_pythonw_streams() -> None:
    """Redirect stdout/stderr to server.log when running headless under pythonw.exe."""
    log_path = os.path.join(BASE_DIR, "server.log")
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8", buffering=1)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


if __name__ == "__main__":
    _ensure_pythonw_streams()
    create_app(start_worker=True)
    try:
        run_full_scan_and_process(force=True, trigger_notifications=False)
    except Exception:
        pass
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False, threaded=True)
