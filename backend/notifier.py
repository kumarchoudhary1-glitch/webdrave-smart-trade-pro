"""24/7 Background 100+ Stock Top Pick Scanner & Windows Native Toast Notification Worker."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import logging
import sys
import threading
import time
from typing import Any

from backend.database import log_alert_if_new, sync_paper_trades_with_live_prices
from backend.market_data import (
    IST,
    fetch_all_nse_bundles,
    fetch_index_bundle,
    fetch_nse_mwpl_data,
    fetch_sector_performance,
    fetch_stock_fundamentals,
    fetch_world_quotes,
    is_nse_market_open,
)
from backend.option_chain import fetch_option_chain_summary
from backend.strategy_engine import (
    analyze_index_option,
    analyze_stock_bundle,
    build_market_loops_overview,
    compute_world_market_bias,
)

logger = logging.getLogger(__name__)

_SCAN_RESULT_LOCK = threading.Lock()
_LATEST_SNAPSHOT: dict[str, Any] | None = None
_LATEST_CANDLES: dict[str, list[dict[str, Any]]] = {}
_WORKER_STARTED = False
_WORKER_STOP = threading.Event()


def send_windows_toast(title: str, message: str) -> None:
    """Send a native Windows 10/11 toast notification with sound (best-effort)."""
    if sys.platform != "win32":
        return
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id="NSE Smart Trade Pro",
            title=title,
            msg=message,
            duration="long",
        )
        toast.set_audio(audio.Default, loop=False)
        toast.show()
    except Exception as exc:
        logger.debug("winotify failed (%s); falling back to winsound beep", exc)
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass


def run_full_scan_and_process(force: bool = False, trigger_notifications: bool = True) -> dict[str, Any]:
    """3-Stage Full Deep Scan: 120+ NSE Technical + 6 Anti-Traps + Screener/NSE Fundamentals + Live Option Chain."""
    global _LATEST_SNAPSHOT
    scan_t0 = time.monotonic()

    session_info = dict(is_nse_market_open())
    session_info["last_scan_ist"] = datetime.now(IST).strftime("%I:%M:%S %p IST")
    world_quotes = fetch_world_quotes(force=force)
    world_bias = compute_world_market_bias(world_quotes)

    sectors = fetch_sector_performance(force=force)
    sector_map = {s["sector_key"]: s for s in sectors}
    mwpl_map = fetch_nse_mwpl_data(force=force)

    bundles = fetch_all_nse_bundles(force=force)
    analyzed_stocks: list[dict[str, Any]] = []
    price_map: dict[str, float] = {}

    for b in bundles:
        clean_sym = b["info"]["symbol"].replace(".NS", "").upper()
        item = analyze_stock_bundle(
            b,
            world_bias=world_bias,
            sector_map=sector_map,
            session_info=session_info,
            mwpl_info=mwpl_map.get(clean_sym),
        )
        if item:
            analyzed_stocks.append(item)
            price_map[item["symbol"]] = item["price"]

    analyzed_stocks.sort(key=lambda x: (x["score"], x["passed_checks"], x["vol_ratio"]), reverse=True)

    # Nifty 50 & Bank Nifty bundles + Free Live NSE Option Chain (strictly from real spot)
    nifty_bundle = fetch_index_bundle("^NSEI", "Nifty 50")
    bn_bundle = fetch_index_bundle("^NSEBANK", "Bank Nifty")

    def _extract_spot(b: dict[str, Any]) -> float:
        m_px = b["meta"].get("regularMarketPrice")
        if m_px is not None and float(m_px) > 0:
            return float(m_px)
        if not b["df_15m"].empty:
            return float(b["df_15m"]["close"].iloc[-1])
        if not b["df_1d"].empty:
            return float(b["df_1d"]["close"].iloc[-1])
        return 0.0

    nifty_spot = _extract_spot(nifty_bundle)
    bn_spot = _extract_spot(bn_bundle)

    nifty_oc = fetch_option_chain_summary("NIFTY", nifty_spot, bias=world_bias["bias"], force=force) if nifty_spot > 0 else {"is_live_oi": False, "source": "Unavailable"}
    bn_oc = fetch_option_chain_summary("BANKNIFTY", bn_spot, bias=world_bias["bias"], force=force) if bn_spot > 0 else {"is_live_oi": False, "source": "Unavailable"}

    nifty_opt = analyze_index_option(nifty_bundle, world_bias, sector_map, session_info, nifty_oc)
    bn_opt = analyze_index_option(bn_bundle, world_bias, sector_map, session_info, bn_oc)

    # STAGE 2: Parallel Deep Enrichment on Top Shortlisted Candidates (Live Option Chain + Fundamentals + NSE Delivery %)
    bundle_by_sym = {b["info"]["symbol"]: b for b in bundles}
    clean_pre = [s for s in analyzed_stocks if not s["circuit_locked"]]
    safe_pre = [s for s in clean_pre if s.get("safe_to_trade")]
    pool_pre = safe_pre if safe_pre else clean_pre

    shortlist_items: list[dict[str, Any]] = []
    seen_syms: set[str] = set()
    for grp in (
        pool_pre[:8],
        [s for s in pool_pre if s.get("fno") and s["direction"] == "BULLISH"][:3],
        [s for s in pool_pre if s["direction"] == "BEARISH"][:3],
        [s for s in pool_pre if s["price"] <= 250.0][:3],
        [s for s in pool_pre if s.get("is_intraday_ready")][:4],
    ):
        for s in grp:
            if s["symbol"] not in seen_syms:
                seen_syms.add(s["symbol"])
                shortlist_items.append(s)
            if len(shortlist_items) >= 16:
                break
        if len(shortlist_items) >= 16:
            break

    fno_oc_targets = [s for s in shortlist_items if s.get("fno")][:6]
    oc_results: dict[str, dict[str, Any]] = {}
    fund_results: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=8) as deep_pool:
        f_oc = {
            deep_pool.submit(
                fetch_option_chain_summary,
                item["symbol"],
                item["price"],
                item.get("pivots"),
                item["direction"],
                False,
            ): item["symbol"]
            for item in fno_oc_targets
        }
        f_fn = {
            deep_pool.submit(fetch_stock_fundamentals, item["symbol"], item["price"]): item["symbol"]
            for item in shortlist_items
        }
        for fut in as_completed(f_oc):
            sym = f_oc[fut]
            try:
                oc_results[sym] = fut.result()
            except Exception:
                pass
        for fut in as_completed(f_fn):
            sym = f_fn[fut]
            try:
                fund_results[sym] = fut.result()
            except Exception:
                pass

    # STAGE 3: Re-Analyze Option Chain Hits + Apply Fundamental & NSE Delivery Deep-Score Bonus
    for i, orig in enumerate(analyzed_stocks):
        sym = orig["symbol"]
        if sym in oc_results and oc_results[sym].get("is_live_oi") and sym in bundle_by_sym:
            clean_sym = sym.replace(".NS", "").upper()
            updated = analyze_stock_bundle(
                bundle_by_sym[sym],
                world_bias=world_bias,
                sector_map=sector_map,
                session_info=session_info,
                option_chain_summary=oc_results[sym],
                mwpl_info=mwpl_map.get(clean_sym),
            )
            if updated:
                analyzed_stocks[i] = updated
                orig = updated

        f = fund_results.get(sym)
        if f and f.get("available"):
            fund_bonus = 0
            roe = f.get("roe_pct")
            roce = f.get("roce_pct")
            de = f.get("debt_to_equity")
            del_pct = f.get("delivery_pct")
            pe = f.get("stock_pe")
            if roe is not None:
                fund_bonus += 3 if roe >= 14.0 else (-4 if roe < 8.0 else 0)
            if roce is not None and roce >= 14.0:
                fund_bonus += 2
            if de is not None:
                fund_bonus += 2 if de <= 0.8 else (-4 if de > 2.0 else 0)
            if del_pct is not None and del_pct >= 45.0:
                fund_bonus += 3
            if pe is not None and pe > 65.0:
                fund_bonus -= 3

            analyzed_stocks[i]["deep_enriched"] = True
            analyzed_stocks[i]["deep_score"] = max(0, min(100, int(orig["score"] + fund_bonus)))
            analyzed_stocks[i]["fundamentals_mini"] = {
                "stock_pe": pe,
                "sector_pe": f.get("sector_pe"),
                "pb_ratio": f.get("pb_ratio"),
                "roe_pct": roe,
                "roce_pct": roce,
                "debt_to_equity": de,
                "delivery_pct": del_pct,
                "q_sales_yoy": f.get("q_sales_yoy"),
                "valuation_note": f.get("valuation_note"),
            }
        else:
            analyzed_stocks[i]["deep_enriched"] = False
            analyzed_stocks[i]["deep_score"] = orig["score"]

    analyzed_stocks.sort(key=lambda x: (x.get("deep_score", x["score"]), x["score"], x["passed_checks"], x["vol_ratio"]), reverse=True)

    if nifty_opt.get("spot"):
        price_map["^NSEI"] = nifty_opt["spot"]
    if bn_opt.get("spot"):
        price_map["^NSEBANK"] = bn_opt["spot"]

    auto_closed = sync_paper_trades_with_live_prices(price_map)

    # Trigger alerts for 85%+ Top Pick Shares & Nifty/BankNifty Breakouts
    new_alerts_triggered = 0
    if trigger_notifications:
        for st in analyzed_stocks:
            if st["score"] >= 85 and not st["trap_detected"]:
                tag = "STRONG PUT ALERT" if st["direction"] == "BEARISH" else "STRONG BUY ALERT"
                msg = (
                    f"{tag}: {st['ticker']} @ ₹{st['price']} | "
                    f"Target ₹{st['target_price']} | SL ₹{st['stop_loss']} "
                    f"({st['passed_checks']}/12 Checks • {st['primary_strategy']})"
                )
                is_new = log_alert_if_new(
                    symbol=st["symbol"],
                    ticker=st["ticker"],
                    signal=st["signal"],
                    score=st["score"],
                    price=st["price"],
                    target_price=st["target_price"],
                    stop_loss=st["stop_loss"],
                    strategy=st["primary_strategy"],
                    message=msg,
                    cooldown_minutes=45,
                )
                if is_new:
                    new_alerts_triggered += 1
                    send_windows_toast(f"{tag} • {st['score']}% Match", msg)

        for idx_opt in (nifty_opt, bn_opt):
            if ("CALL" in idx_opt.get("action", "") or "PUT" in idx_opt.get("action", "")) and idx_opt.get("score", 0) >= 75:
                msg = f"{idx_opt['strike_label']} | Spot {idx_opt['spot']} | Target {idx_opt['spot_target']} | SL {idx_opt['spot_sl']}"
                is_new = log_alert_if_new(
                    symbol=idx_opt["symbol"],
                    ticker=idx_opt["name"].upper(),
                    signal=idx_opt["action"],
                    score=idx_opt["score"],
                    price=idx_opt["spot"],
                    target_price=idx_opt["spot_target"],
                    stop_loss=idx_opt["spot_sl"],
                    strategy=f"PCR {idx_opt['option_chain']['pcr']} • ADX {idx_opt['adx14']}",
                    message=msg,
                    cooldown_minutes=45,
                )
                if is_new:
                    new_alerts_triggered += 1
                    send_windows_toast(f"{idx_opt['action']} Alert", msg)

    clean_stocks = [s for s in analyzed_stocks if not s["circuit_locked"]]
    safe_stocks = [s for s in clean_stocks if s.get("safe_to_trade")]
    pool = safe_stocks if safe_stocks else clean_stocks

    hero_pick = pool[0] if pool else (analyzed_stocks[0] if analyzed_stocks else None)
    penny_candidates = [s for s in pool if s["price"] <= 250.0]
    put_candidates = [s for s in pool if s["direction"] == "BEARISH"]
    call_candidates = [s for s in pool if s.get("fno") and s["direction"] == "BULLISH"]
    nr7_stocks = [s for s in clean_stocks if s.get("is_nr7")]
    trap_stocks = [s for s in clean_stocks if s.get("has_institutional_edge")]

    top_penny_pick = penny_candidates[0] if penny_candidates else ([s for s in clean_stocks if s["price"] <= 250.0][:1] or [None])[0]
    top_put_pick = put_candidates[0] if put_candidates else ([s for s in clean_stocks if s["direction"] == "BEARISH"][:1] or [None])[0]
    top_call_pick = call_candidates[0] if call_candidates else ([s for s in clean_stocks if s.get("fno") and s["direction"] == "BULLISH"][:1] or [None])[0]
    top_6 = (safe_stocks + [s for s in clean_stocks if not s.get("safe_to_trade")])[:6]
    intraday_sorted = sorted(
        pool,
        key=lambda x: (bool(x.get("is_intraday_ready")), x.get("intraday_score", x["score"]), x["vol_ratio"], abs(x["day_change_pct"])),
        reverse=True,
    )
    intraday_picks = intraday_sorted[:12]

    # Collect active institutional traps summary (capped at top 12 for Tab 1 radar)
    traps_radar: list[dict[str, Any]] = []
    for idx_opt in (nifty_opt, bn_opt):
        for edge in idx_opt.get("institutional_edges") or []:
            traps_radar.append({
                "id": edge["id"],
                "symbol": idx_opt["symbol"],
                "ticker": idx_opt["name"].upper(),
                "price": idx_opt["spot"],
                "score": idx_opt["score"],
                "badge": edge["badge"],
                "side": edge["side"],
                "reason": edge["reason"],
                "code": edge["code"],
            })
    for s in trap_stocks:
        for edge in s.get("institutional_edges") or []:
            traps_radar.append({
                "id": edge["id"],
                "symbol": s["symbol"],
                "ticker": s["ticker"],
                "price": s["price"],
                "score": s["score"],
                "badge": edge["badge"],
                "side": edge["side"],
                "reason": edge["reason"],
                "code": edge["code"],
                "buy_price": s["buy_price"],
                "target_price": s["target_price"],
                "stop_loss": s["stop_loss"],
            })

    if trigger_notifications:
        for tr in traps_radar:
            if tr.get("id") in range(1, 10) and tr["score"] >= 80:
                title = f"NSE Loop #{tr['id']} Alert: {tr['ticker']}"
                msg = (
                    f"Buy ₹{tr.get('buy_price', tr['price'])} | "
                    f"Target ₹{tr.get('target_price', tr['price'])} | "
                    f"SL ₹{tr.get('stop_loss', tr['price'])} — {tr['reason']}"
                )
                is_new = log_alert_if_new(
                    symbol=f"LOOP{tr['id']}_{tr['symbol']}",
                    ticker=tr["ticker"],
                    signal=tr["side"],
                    score=tr["score"],
                    price=tr["price"],
                    target_price=tr.get("target_price", tr["price"]),
                    stop_loss=tr.get("stop_loss", tr["price"]),
                    strategy=tr["badge"],
                    message=f"{title} • {msg}",
                    cooldown_minutes=45,
                )
                if is_new:
                    new_alerts_triggered += 1
                    send_windows_toast(title, msg)

    market_loops = build_market_loops_overview(analyzed_stocks, nifty_opt, bn_opt, session_info)

    top_85_count = sum(1 for s in clean_stocks if s["score"] >= 85)
    put_count = sum(1 for s in clean_stocks if s["direction"] == "BEARISH" and s["score"] >= 68)
    penny_pass_count = sum(1 for s in penny_candidates if s["score"] >= 70)
    advances_count = sum(1 for s in analyzed_stocks if s["day_change_pct"] > 0)
    declines_count = sum(1 for s in analyzed_stocks if s["day_change_pct"] < 0)
    unchanged_count = len(analyzed_stocks) - advances_count - declines_count

    # Keep candles on top gem picks and X-Ray, trim from bulk 116-row table payload for fast UI updates
    bull_penny_100 = [s for s in clean_stocks if s["price"] <= 100.0 and s["direction"] == "BULLISH"]
    hero_symbols = {
        x["symbol"] for x in (
            hero_pick, top_penny_pick, top_put_pick, top_call_pick,
            bull_penny_100[0] if bull_penny_100 else None
        ) if x is not None
    }
    stocks_lite = []
    for s in analyzed_stocks:
        if s["symbol"] in hero_symbols:
            stocks_lite.append(s)
        else:
            s_copy = dict(s)
            s_copy.pop("candles", None)
            stocks_lite.append(s_copy)

    snapshot = {
        "session": session_info,
        "world_market": world_bias,
        "sectors": sectors,
        "hero_pick": hero_pick,
        "top_penny_pick": top_penny_pick,
        "top_put_pick": top_put_pick,
        "top_6": [{k: v for k, v in s.items() if k != "candles"} for s in top_6],
        "intraday_picks": [{k: v for k, v in s.items() if k != "candles"} for s in intraday_picks],
        "traps_radar": traps_radar[:16],
        "market_loops": market_loops,
        "stocks": stocks_lite,
        "deep_scan_meta": {
            "stages": 3,
            "universe_scanned": len(analyzed_stocks),
            "deep_enriched_count": len(fund_results),
            "safe_count": len(safe_stocks),
            "blocked_traps_count": sum(1 for s in analyzed_stocks if s.get("trap_detected") or not s.get("safe_to_trade")),
            "scan_duration_sec": round(time.monotonic() - scan_t0, 2),
            "last_scan_ist": session_info["last_scan_ist"],
        },
        "options_radar": {
            "nifty": nifty_opt,
            "banknifty": bn_opt,
            "stock_options": [{k: v for k, v in s.items() if k != "candles"} for s in clean_stocks if s.get("fno") and s.get("option_rec")],
        },
        "stats": {
            "total_scanned": len(analyzed_stocks),
            "safe_count": len(safe_stocks),
            "top_85_plus": top_85_count,
            "put_setups": put_count,
            "penny_pass": penny_pass_count,
            "traps_count": len(trap_stocks),
            "nr7_count": len(nr7_stocks),
            "advances": advances_count,
            "declines": declines_count,
            "unchanged": unchanged_count,
            "auto_closed_trades": auto_closed,
            "new_alerts": new_alerts_triggered,
        },
    }

    candle_map = {s["symbol"].upper(): s["candles"] for s in analyzed_stocks if s.get("candles")}
    with _SCAN_RESULT_LOCK:
        _LATEST_SNAPSHOT = snapshot
        _LATEST_CANDLES = candle_map
    return snapshot


def get_cached_candles(symbol: str) -> list[dict[str, Any]] | None:
    sym_u = symbol.strip().upper()
    with _SCAN_RESULT_LOCK:
        return _LATEST_CANDLES.get(sym_u)


def get_cached_snapshot(force: bool = False) -> dict[str, Any]:
    with _SCAN_RESULT_LOCK:
        snap = _LATEST_SNAPSHOT
    if snap is not None and not force:
        return snap
    return run_full_scan_and_process(force=force, trigger_notifications=True)


def _background_loop(interval_seconds: int = 30) -> None:
    while not _WORKER_STOP.is_set():
        try:
            run_full_scan_and_process(force=True, trigger_notifications=True)
        except Exception as exc:
            logger.warning("Background scanner iteration failed: %s", exc)
        _WORKER_STOP.wait(interval_seconds)


def start_background_scanner(interval_seconds: int = 30) -> None:
    global _WORKER_STARTED
    if _WORKER_STARTED:
        return
    _WORKER_STARTED = True
    t = threading.Thread(target=_background_loop, args=(interval_seconds,), daemon=True, name="nse-smart-scanner")
    t.start()
