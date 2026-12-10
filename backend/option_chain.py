"""100% Real Live NSE Option Chain Analyzer (PCR, Max Pain, Highest OI Support/Resistance, ATM/ITM Strike)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import threading
import time
from typing import Any

_OC_LOCK = threading.Lock()
_OC_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
OC_CACHE_TTL = 60.0


def _parse_expiry_dt(exp_str: str) -> datetime:
    try:
        return datetime.strptime(exp_str.strip(), "%d-%b-%Y")
    except Exception:
        return datetime(2099, 12, 31)


def _round_to_step(price: float, step: float) -> int:
    return int(round(price / step) * step)


def _strike_step_for_symbol(clean_sym: str, spot: float) -> float:
    if clean_sym == "NIFTY":
        return 50.0
    if clean_sym == "BANKNIFTY":
        return 100.0
    if spot >= 2500:
        return 50.0
    if spot >= 1000:
        return 20.0
    if spot >= 400:
        return 10.0
    if spot >= 150:
        return 5.0
    return 2.5


def fetch_option_chain_summary(
    symbol: str,
    spot: float,
    pivot: dict[str, float] | None = None,
    bias: str = "SIDEWAYS",
    force: bool = False,
) -> dict[str, Any]:
    """Fetch real live NSE Option Chain via nsepython. Returns unavailable status cleanly if NSE returns no data (zero fake numbers)."""
    clean_sym = symbol.replace(".NS", "").upper()
    if clean_sym in ("^NSEI", "NIFTY", "NIFTY 50"):
        clean_sym = "NIFTY"
    elif clean_sym in ("^NSEBANK", "BANKNIFTY", "BANK NIFTY"):
        clean_sym = "BANKNIFTY"

    now = time.monotonic()
    with _OC_LOCK:
        cached = _OC_CACHE.get(clean_sym)
        if not force and cached and (now - cached[0]) < OC_CACHE_TTL:
            return cached[1]

    step = _strike_step_for_symbol(clean_sym, spot)
    atm = _round_to_step(spot, step)

    try:
        from nsepython import nse_optionchain_scrapper

        oc_pool = ThreadPoolExecutor(max_workers=1)
        try:
            raw = oc_pool.submit(nse_optionchain_scrapper, clean_sym).result(timeout=5.5)
        finally:
            oc_pool.shutdown(wait=False, cancel_futures=True)
        rows = (raw or {}).get("data") or []
        if not rows:
            raise ValueError("Empty NSE OC data")

        expiries = sorted({str(r.get("expiryDate")) for r in rows if r.get("expiryDate")}, key=_parse_expiry_dt)
        nearest_expiry = expiries[0] if expiries else ""
        exp_rows = [r for r in rows if str(r.get("expiryDate")) == nearest_expiry]
        if not exp_rows:
            exp_rows = rows

        parsed: list[dict[str, Any]] = []
        total_ce_oi = 0
        total_pe_oi = 0
        max_ce_oi = -1
        max_pe_oi = -1
        res_strike = 0
        sup_strike = 0
        res_chg_oi = 0
        sup_chg_oi = 0

        for r in exp_rows:
            try:
                strike = float(str(r.get("strikePrice", "0")).strip())
            except ValueError:
                continue
            ce = r.get("CE") or {}
            pe = r.get("PE") or {}
            ce_oi = int(ce.get("openInterest") or 0)
            pe_oi = int(pe.get("openInterest") or 0)
            ce_chg_oi = int(ce.get("changeinOpenInterest") or 0)
            pe_chg_oi = int(pe.get("changeinOpenInterest") or 0)
            ce_ltp = float(ce.get("lastPrice") or 0.0)
            pe_ltp = float(pe.get("lastPrice") or 0.0)

            total_ce_oi += ce_oi
            total_pe_oi += pe_oi
            if ce_oi > max_ce_oi:
                max_ce_oi = ce_oi
                res_strike = int(round(strike))
                res_chg_oi = ce_chg_oi
            if pe_oi > max_pe_oi:
                max_pe_oi = pe_oi
                sup_strike = int(round(strike))
                sup_chg_oi = pe_chg_oi

            parsed.append(
                {
                    "strike": strike,
                    "ce_oi": ce_oi,
                    "pe_oi": pe_oi,
                    "ce_ltp": round(ce_ltp, 2),
                    "pe_ltp": round(pe_ltp, 2),
                    "ce_chg_oi": ce_chg_oi,
                    "pe_chg_oi": pe_chg_oi,
                }
            )

        if not parsed:
            raise ValueError("No parsed strikes")

        parsed.sort(key=lambda x: x["strike"])

        near = [p for p in parsed if abs(p["strike"] - spot) <= spot * 0.12] or parsed
        best_pain_strike = atm
        min_payout = float("inf")
        for cand in near:
            k = cand["strike"]
            payout = 0.0
            for item in near:
                if k > item["strike"]:
                    payout += (k - item["strike"]) * item["ce_oi"]
                elif k < item["strike"]:
                    payout += (item["strike"] - k) * item["pe_oi"]
            if payout < min_payout:
                min_payout = payout
                best_pain_strike = int(round(k))

        pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else None
        if pcr is None:
            pcr_signal = "OI Data Insufficient"
        elif pcr >= 1.25:
            pcr_signal = f"Strong Bullish Support (PCR {pcr} > 1.25 — Put Writers Active)"
        elif pcr <= 0.75:
            pcr_signal = f"Heavy Call Resistance (PCR {pcr} < 0.75 — Call Writers Active)"
        else:
            pcr_signal = f"Neutral / Balanced OI (PCR {pcr})"

        atm_idx = min(range(len(parsed)), key=lambda i: abs(parsed[i]["strike"] - spot))
        lo = max(0, atm_idx - 3)
        hi = min(len(parsed), atm_idx + 4)
        ladder = []
        for item in parsed[lo:hi]:
            st_int = int(round(item["strike"]))
            ladder.append(
                {
                    "strike": st_int,
                    "ce_oi": item["ce_oi"],
                    "pe_oi": item["pe_oi"],
                    "ce_ltp": item["ce_ltp"],
                    "pe_ltp": item["pe_ltp"],
                    "is_atm": abs(item["strike"] - atm) <= step * 0.5,
                }
            )

        summary = {
            "source": "Live NSE Option Chain (Real OI)",
            "is_live_oi": True,
            "expiry": nearest_expiry,
            "pcr": pcr,
            "pcr_signal": pcr_signal,
            "total_ce_oi": total_ce_oi,
            "total_pe_oi": total_pe_oi,
            "max_pain": best_pain_strike,
            "highest_call_oi_strike": res_strike,
            "highest_call_oi": max_ce_oi,
            "highest_call_chg_oi": res_chg_oi,
            "highest_put_oi_strike": sup_strike,
            "highest_put_oi": max_pe_oi,
            "highest_put_chg_oi": sup_chg_oi,
            "atm_strike": atm,
            "step": step,
            "ladder": ladder,
        }
        with _OC_LOCK:
            _OC_CACHE[clean_sym] = (time.monotonic(), summary)
        return summary
    except Exception:
        unavailable = {
            "source": "Live NSE Option Chain Unavailable",
            "is_live_oi": False,
            "expiry": "Unavailable",
            "pcr": None,
            "pcr_signal": "Real NSE OI currently unavailable",
            "total_ce_oi": 0,
            "total_pe_oi": 0,
            "max_pain": None,
            "highest_call_oi_strike": None,
            "highest_call_oi": 0,
            "highest_put_oi_strike": None,
            "highest_put_oi": 0,
            "atm_strike": atm,
            "step": step,
            "ladder": [],
        }
        with _OC_LOCK:
            _OC_CACHE[clean_sym] = (time.monotonic() - (OC_CACHE_TTL - 20), unavailable)
        return unavailable
