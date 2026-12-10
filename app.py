"""WebDrave Smart Trade Pro (Hindi & English) — ₹0 Cost Local Server on 127.0.0.1:5000."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from flask import Flask, jsonify, render_template, request, send_from_directory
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
from backend.notifier import get_cached_snapshot, run_full_scan_and_process, start_background_scanner
from backend.option_chain import fetch_option_chain_summary
from backend.strategy_engine import analyze_stock_bundle, compute_world_market_bias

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


@app.route("/")
def index():
    return render_template("index.html")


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
    return jsonify({"status": "ok", "app": "WebDrave Smart Trade Pro", "session": is_nse_market_open()})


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
            bundles = fetch_all_nse_bundles(force=False)
            b = next((x for x in bundles if x["info"]["symbol"].upper() == resolved_sym), None)
            if b is not None:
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
    if stock_payload.get("fno"):
        oc = fetch_option_chain_summary(
            stock_payload["symbol"],
            stock_payload["price"],
            pivot=stock_payload.get("pivots"),
            bias=stock_payload.get("direction", "BULLISH"),
        )
    fundamentals = fetch_stock_fundamentals(stock_payload["symbol"], stock_payload["price"])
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
        start_background_scanner(interval_seconds=5)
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
