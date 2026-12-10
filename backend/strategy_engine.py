"""12-Point Pro Trader 'Top Pick Finder' Engine: Multi-Timeframe, Candlesticks, ADX, Pivots, Sector, VIX & Traps."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from ta.trend import ADXIndicator

from backend.universe import SECTOR_MAPPING


def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def _rsi(series: pd.Series, period: int = 14) -> float:
    if len(series) < period + 1:
        return 50.0
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    last_gain = float(avg_gain.iloc[-1])
    last_loss = float(avg_loss.iloc[-1])
    if last_loss == 0.0:
        return 100.0 if last_gain > 0 else 50.0
    rs = last_gain / last_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _adx(df: pd.DataFrame, period: int = 14) -> float:
    if len(df) < period * 2:
        return 20.0
    try:
        ind = ADXIndicator(high=df["high"], low=df["low"], close=df["close"], window=period, fillna=True)
        val = float(ind.adx().iloc[-1])
        if np.isnan(val):
            return 20.0
        return round(val, 2)
    except Exception:
        return 20.0


def _atr(df: pd.DataFrame, period: int = 14) -> float:
    if len(df) < 2:
        return 0.0
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    atr_val = float(tr.ewm(alpha=1.0 / period, min_periods=1, adjust=False).mean().iloc[-1])
    return round(atr_val, 2)


def _round_to_step(price: float, step: float) -> int:
    return int(round(price / step) * step)


def detect_candlestick_patterns(df: pd.DataFrame) -> dict[str, Any]:
    """Analyze the last 3 candles for Bullish/Bearish patterns and Wick Rejection psychology."""
    if df.empty or len(df) < 3:
        return {
            "pattern": "Insufficient Candles",
            "bias": "NEUTRAL",
            "wick_note": "Data kam hai",
            "bullish_hit": False,
            "bearish_hit": False,
        }

    c1 = df.iloc[-3]
    c2 = df.iloc[-2]
    c3 = df.iloc[-1]  # latest candle

    def _stats(row: pd.Series) -> dict[str, float]:
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        rng = max(h - l, 1e-6)
        body = abs(c - o)
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - l
        return {
            "o": o, "h": h, "l": l, "c": c,
            "rng": rng, "body": body,
            "body_pct": body / rng,
            "upper_pct": upper_wick / rng,
            "lower_pct": lower_wick / rng,
            "green": c >= o,
            "red": c < o,
        }

    s1, s2, s3 = _stats(c1), _stats(c2), _stats(c3)
    detected_bull: list[str] = []
    detected_bear: list[str] = []

    # Marubozu (body > 75% of range)
    if s3["green"] and s3["body_pct"] >= 0.75:
        detected_bull.append("Bullish Marubozu (Strong Buyers)")
    if s3["red"] and s3["body_pct"] >= 0.75:
        detected_bear.append("Bearish Marubozu (Strong Sellers)")

    # Hammer / Shooting Star
    if s3["lower_pct"] >= 0.50 and s3["body_pct"] <= 0.35 and s3["upper_pct"] <= 0.20:
        detected_bull.append("Hammer / Lower-Wick Rejection")
    if s3["upper_pct"] >= 0.50 and s3["body_pct"] <= 0.35 and s3["lower_pct"] <= 0.20:
        detected_bear.append("Shooting Star / Upper-Wick Rejection")

    # Engulfing
    if s2["red"] and s3["green"] and s3["c"] > s2["o"] and s3["o"] <= s2["c"] and s3["body"] > s2["body"]:
        detected_bull.append("Bullish Engulfing")
    if s2["green"] and s3["red"] and s3["c"] < s2["o"] and s3["o"] >= s2["c"] and s3["body"] > s2["body"]:
        detected_bear.append("Bearish Engulfing")

    # Morning Star / Evening Star
    mid1 = (s1["o"] + s1["c"]) / 2.0
    if s1["red"] and s1["body_pct"] >= 0.45 and s2["body_pct"] <= 0.30 and s3["green"] and s3["c"] > mid1:
        detected_bull.append("Morning Star Reversal")
    if s1["green"] and s1["body_pct"] >= 0.45 and s2["body_pct"] <= 0.30 and s3["red"] and s3["c"] < mid1:
        detected_bear.append("Evening Star Reversal")

    # Inside Bar Breakout
    if s2["h"] <= s1["h"] and s2["l"] >= s1["l"]:
        if s3["c"] > s1["h"]:
            detected_bull.append("Inside Bar Breakout ↑")
        elif s3["c"] < s1["l"]:
            detected_bear.append("Inside Bar Breakdown ↓")

    # Wick psychology
    if s3["lower_pct"] >= 0.40:
        wick_note = f"Long Lower Wick ({s3['lower_pct']*100:.0f}%) — Buyers ne neeche se rejection diya (CALL friendly)"
    elif s3["upper_pct"] >= 0.40:
        wick_note = f"Long Upper Wick ({s3['upper_pct']*100:.0f}%) — Upar se selling pressure (PUT friendly)"
    else:
        wick_note = f"Clean Body ({s3['body_pct']*100:.0f}% of candle) — {'Buyers' if s3['green'] else 'Sellers'} control mein"

    if detected_bull and not detected_bear:
        pattern = detected_bull[0]
        bias = "BULLISH"
    elif detected_bear and not detected_bull:
        pattern = detected_bear[0]
        bias = "BEARISH"
    elif s3["green"] and s2["green"]:
        pattern = "Double Green Momentum"
        bias = "BULLISH"
    elif s3["red"] and s2["red"]:
        pattern = "Double Red Selling"
        bias = "BEARISH"
    else:
        pattern = "Consolidation / Doji Mix"
        bias = "NEUTRAL"

    return {
        "pattern": pattern,
        "bias": bias,
        "wick_note": wick_note,
        "bullish_hit": bool(detected_bull) or (s3["green"] and s3["lower_pct"] >= 0.35),
        "bearish_hit": bool(detected_bear) or (s3["red"] and s3["upper_pct"] >= 0.35),
    }


def compute_world_market_bias(world_quotes: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Global + NSE Market Mood Bias score and bilingual Hindi/English verdict."""
    qmap = {q["symbol"]: q for q in world_quotes}

    weighted_sum = 0.0
    total_abs_weight = 0.0
    drivers: list[str] = []

    for q in world_quotes:
        w = float(q.get("weight", 0.0))
        if w == 0.0 or not q.get("ok"):
            continue
        chg_pct = float(q.get("change_pct", 0.0))
        clamped = max(-5.0, min(5.0, chg_pct))
        weighted_sum += clamped * w
        total_abs_weight += abs(w)

        if abs(chg_pct) >= 0.35:
            direction = "UP" if chg_pct > 0 else "DOWN"
            drivers.append(f"{q['short']} {chg_pct:+.2f}% ({direction})")

    nifty = qmap.get("^NSEI", {})
    banknifty = qmap.get("^NSEBANK", {})
    vix = qmap.get("^INDIAVIX", {})

    nifty_chg = float(nifty.get("change_pct", 0.0)) if nifty.get("ok") else 0.0
    bn_chg = float(banknifty.get("change_pct", 0.0)) if banknifty.get("ok") else 0.0
    vix_val = float(vix.get("price", 14.0)) if vix.get("ok") else 14.0
    vix_chg = float(vix.get("change_pct", 0.0)) if vix.get("ok") else 0.0

    global_norm = (weighted_sum / total_abs_weight) if total_abs_weight else 0.0
    india_norm = (nifty_chg * 0.6 + bn_chg * 0.4)
    composite = global_norm * 0.55 + india_norm * 0.45
    mood_score = int(round(max(0, min(100, 50 + composite * 18.0))))

    if composite >= 0.35 and mood_score >= 58:
        bias = "BULLISH"
        badge = "TEZ / BULLISH ↑"
        hindi_verdict = (
            "Aaj Market TEZ (Gap-Up / Bullish) Rehne Ka Chance Hai ↑ — "
            "CALL (CE) ya Breakout Top Shares Par Dhyan Dein"
        )
        english_verdict = "Bullish Bias — Focus on CALL (CE) & High-Score Breakout Stocks"
        recommended_action = "CALL / BUY"
    elif composite <= -0.35 and mood_score <= 42:
        bias = "BEARISH"
        badge = "KAMZOR / BEARISH ↓"
        hindi_verdict = (
            "Aaj Market KAMZOR (Gap-Down / Bearish) Rehne Ka Chance Hai ↓ — "
            "PUT (PE) Par Dhyan Dein"
        )
        english_verdict = "Bearish Bias — Focus on PUT (PE) & Breakdown Setups"
        recommended_action = "PUT / SELL"
    else:
        bias = "SIDEWAYS"
        badge = "SIDEWAYS ↔"
        hindi_verdict = (
            "Aaj Market SIDEWAYS Hai ↔ — Sirf 85+ Score Wale Top Shares Lein"
        )
        english_verdict = "Sideways / Choppy — Trade Strictly 85+ Score Setups Only"
        recommended_action = "SELECTIVE 85+ ONLY"

    if vix_val >= 20.0:
        vix_note = f"India VIX High ({vix_val:.2f}) — Volatility zyada hai, Strict Stop-Loss zaroor lagayein!"
    elif vix_val < 12.0 or vix_chg < -4.0:
        vix_note = f"India VIX Low/Falling ({vix_val:.2f}, {vix_chg:+.1f}%) — Option Buying mein jaldi profit book karein (Theta Decay Guard)!"
    else:
        vix_note = f"India VIX Normal ({vix_val:.2f}) — Clean intraday momentum ke liye healthy zone."

    return {
        "bias": bias,
        "badge": badge,
        "mood_score": mood_score,
        "composite_pct": round(composite, 2),
        "hindi_verdict": hindi_verdict,
        "english_verdict": english_verdict,
        "recommended_action": recommended_action,
        "vix": round(vix_val, 2),
        "vix_chg_pct": round(vix_chg, 2),
        "vix_note": vix_note,
        "drivers": drivers[:4],
        "nifty": nifty,
        "banknifty": banknifty,
        "quotes": world_quotes,
    }


def detect_institutional_traps(
    info: dict[str, Any],
    df: pd.DataFrame,
    today_df: pd.DataFrame,
    df_1d: pd.DataFrame,
    price: float,
    prev_close: float,
    day_change_pct: float,
    day_high: float,
    orb_high: float,
    vwap: float,
    ema50_1d: float,
    pdl: float,
    pdh: float,
    effective_vol_ratio: float,
    intraday_spike: float,
    circuit_locked: bool,
    session_info: dict[str, Any],
    option_chain_summary: dict[str, Any] | None = None,
    mwpl_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect all 9 Structural Market Loops (5 Core + 4 Secret Institutional Loops) from real live data."""
    edges: list[dict[str, Any]] = []
    is_nr7_watchlist = False
    hhmm = int(session_info.get("hhmm") or 0)
    is_expiry = bool(session_info.get("is_expiry_day"))

    # Loop #1: Expiry Day 2:15 PM+ Short Covering / Gamma Squeeze
    if option_chain_summary and option_chain_summary.get("is_live_oi"):
        res_k = float(option_chain_summary.get("highest_call_oi_strike") or 0)
        res_chg = int(option_chain_summary.get("highest_call_chg_oi") or 0)
        if is_expiry and hhmm >= 1415 and res_k > 0 and price > res_k and res_chg < 0:
            edges.append({
                "id": 1,
                "code": "GAMMA_SQUEEZE",
                "badge": "LOOP #1: GAMMA SQUEEZE CALL ALERT",
                "loop_tag": "Loop #1: Gamma Squeeze",
                "side": "CALL / BUY",
                "reason": f"Expiry 2:15+ PM par Spot ₹{price} ne Highest Call OI ₹{int(res_k)} toda & Call writers unwind ({res_chg:,} OI) ho rahe hain!",
            })

    # Loop #2: 3:15 PM Broker Auto Square-Off Distortion (15:10 - 15:25)
    if 1510 <= hhmm <= 1525 and abs(day_change_pct) >= 3.0 and effective_vol_ratio >= 2.0:
        side = "COUNTER-SCALP / MOMENTUM" if day_change_pct > 0 else "SHORT-COVERING SCALP"
        edges.append({
            "id": 2,
            "code": "MIS_SQUARE_OFF",
            "badge": "LOOP #2: 3:15 PM MIS SQUARE-OFF MOVE",
            "loop_tag": "Loop #2: 3:15 PM MIS Square-Off",
            "side": side,
            "reason": f"3:15 PM broker MIS auto square-off window: {day_change_pct:+.2f}% move par {effective_vol_ratio:.1f}x volume!",
        })

    # Loop #3: 9:15 AM Emotional Gap-Up / Gap-Down Trap & Fade
    if not today_df.empty and prev_close > 0:
        first_bar = today_df.iloc[0]
        gap_pct = ((float(first_bar["open"]) - prev_close) / prev_close) * 100.0
        first_red = float(first_bar["close"]) < float(first_bar["open"])
        first_green = float(first_bar["close"]) > float(first_bar["open"])
        if gap_pct >= 1.8 and first_red and price < vwap:
            edges.append({
                "id": 3,
                "code": "MORNING_GAP_TRAP",
                "badge": "LOOP #3: MORNING GAP TRAP - PUT (PE)",
                "loop_tag": "Loop #3: Morning Gap Trap",
                "side": "PUT / SELL",
                "reason": f"Subah +{gap_pct:.1f}% Gap-Up ke baad 1st 15m candle Red + Price ₹{price} < VWAP ₹{vwap} (Buyers Trapped!).",
            })
        elif gap_pct <= -1.8 and first_green and price > vwap:
            edges.append({
                "id": 3,
                "code": "MORNING_GAP_TRAP",
                "badge": "LOOP #3: GAP-DOWN TRAP - CALL (CE)",
                "loop_tag": "Loop #3: Gap-Down Trap",
                "side": "CALL / BUY",
                "reason": f"Subah {gap_pct:.1f}% Gap-Down ke baad 1st 15m Green + Price ₹{price} > VWAP ₹{vwap} (Sellers Trapped!).",
            })

    # Loop #4: Stop-Loss Hunting ("Liquidity Sweep" Wick Reversal: Low < PDL by 0.2%-0.6%)
    if not today_df.empty and pdl > 0:
        recent_3 = today_df.tail(3)
        for _, r in recent_3.iterrows():
            o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
            body = max(abs(c - o), 1e-6)
            lower_wick = min(o, c) - l
            swept_pdl = (l <= pdl * 0.998) and (l >= pdl * 0.994)
            if swept_pdl and lower_wick > 2.0 * body and price > pdl and (effective_vol_ratio >= 2.2 or intraday_spike >= 2.2):
                edges.append({
                    "id": 4,
                    "code": "SL_HUNT_REVERSAL",
                    "badge": "LOOP #4: STOP-LOSS HUNT REVERSAL",
                    "loop_tag": "Loop #4: Stop-Loss Hunt Reversal",
                    "side": "BUY / CALL",
                    "reason": f"PDL ₹{pdl} ke 0.2%-0.6% neeche SL sweep (Low ₹{l:.2f}, Wick > 2x Body, Vol {max(effective_vol_ratio, intraday_spike):.1f}x) karke ₹{price} upar close!",
                })
                break

    # Loop #5: NR7 (Narrowest Range of 7 Days) Coiled Spring
    if not df_1d.empty and len(df_1d) >= 7:
        ranges = (df_1d["high"] - df_1d["low"]).astype(float)
        last7 = ranges.tail(7)
        latest_rng = float(last7.iloc[-1])
        if latest_rng <= float(last7.min()) + 1e-6:
            is_nr7_watchlist = True
            edges.append({
                "id": 5,
                "code": "NR7_COILED_SPRING",
                "badge": "LOOP #5: NR7 COILED SPRING WATCHLIST",
                "loop_tag": "Loop #5: NR7 Coiled Spring",
                "side": "BREAKOUT WATCH",
                "reason": f"Last 7 dino ki sabse chhoti range (₹{latest_rng:.2f}) — kal 9:20 AM+ par PDH ₹{pdh} / PDL ₹{pdl} breakout par bada move!",
            })
        elif len(ranges) >= 8:
            prev7 = ranges.iloc[-8:-1]
            prev_rng = float(prev7.iloc[-1])
            if prev_rng <= float(prev7.min()) + 1e-6 and (price > pdh or price < pdl):
                is_nr7_watchlist = True
                brk_dir = "CALL / BUY" if price > pdh else "PUT / SELL"
                edges.append({
                    "id": 5,
                    "code": "NR7_COILED_SPRING",
                    "badge": "LOOP #5: NR7 COILED SPRING BREAKOUT",
                    "loop_tag": "Loop #5: NR7 Breakout",
                    "side": brk_dir,
                    "reason": f"Kal ka NR7 compression aaj toota (Price ₹{price} vs {'PDH' if price > pdh else 'PDL'} ₹{pdh if price > pdh else pdl})!",
                })

    # Secret Loop #6: 3:00 PM Mutual Fund TWAP / BTST (14:55 - 15:25, Nifty 50/Next 50 within 0.35% of Day High + 1.8x Vol)
    if (
        1455 <= hhmm <= 1525
        and info.get("category") in ("largecap", "midcap")
        and day_high > 0
        and ((day_high - price) / day_high) <= 0.0035
        and max(effective_vol_ratio, intraday_spike) >= 1.8
    ):
        edges.append({
            "id": 6,
            "code": "MF_TWAP_BTST",
            "badge": "SECRET LOOP #6: 3:00 PM MF TWAP / BTST",
            "loop_tag": "Secret Loop #6: 3:00 PM MF TWAP",
            "side": "BUY / BTST",
            "reason": f"2:55–3:25 PM Mutual Fund TWAP window: Price ₹{price} Day High ₹{day_high} ke 0.35% andar + {max(effective_vol_ratio, intraday_spike):.1f}x Vol!",
        })

    # Secret Loop #7: F&O Ban Exit Short-Covering (MWPL 80%-84.9% + Morning ORB Breakout)
    if mwpl_info:
        mwpl_pct = float(mwpl_info.get("mwpl_pct") or 0.0)
        in_ban = bool(mwpl_info.get("in_ban"))
        if ((80.0 <= mwpl_pct <= 84.9) or (in_ban and mwpl_pct < 85.0)) and price > orb_high:
            edges.append({
                "id": 7,
                "code": "FNO_BAN_EXIT",
                "badge": "SECRET LOOP #7: F&O BAN EXIT COVERING",
                "loop_tag": f"Secret Loop #7: MWPL {mwpl_pct:.1f}%",
                "side": "CALL / BUY",
                "reason": f"NSE MWPL {mwpl_pct:.1f}% (Ban exit 80%-84% zone) + ORB High ₹{orb_high} breakout — fresh long & short-covering rally!",
            })

    # Secret Loop #8: 1:30 PM Algo Short-Straddle Unwind Silent Box Breakout (13:15 - 14:10)
    if 1315 <= hhmm <= 1410 and not today_df.empty and (info.get("category") == "index" or info.get("fno")):
        try:
            hhmm_series = today_df["dt"].dt.hour * 100 + today_df["dt"].dt.minute
            box_df = today_df[(hhmm_series >= 1000) & (hhmm_series <= 1315)]
            if len(box_df) >= 4:
                box_hi = float(box_df["high"].max())
                box_lo = float(box_df["low"].min())
                box_pct = ((box_hi - box_lo) / max(box_lo, 1e-6)) * 100.0
                max_box = 0.65 if info["symbol"] == "^NSEI" else (0.85 if info["symbol"] == "^NSEBANK" else 1.15)
                if box_pct <= max_box and (price > box_hi or price < box_lo):
                    brk = "CALL (CE)" if price > box_hi else "PUT (PE)"
                    edges.append({
                        "id": 8,
                        "code": "ALGO_STRADDLE_UNWIND",
                        "badge": f"SECRET LOOP #8: 1:30 PM STRADDLE UNWIND ({brk})",
                        "loop_tag": "Secret Loop #8: 1:30 PM Straddle Unwind",
                        "side": f"BUY {brk}",
                        "reason": f"10:00–1:15 PM tight box ({box_pct:.2f}% < {max_box}%) tod kar {brk} breakout (Spot ₹{price} vs Box ₹{box_lo:.1f}–₹{box_hi:.1f})!",
                    })
        except Exception:
            pass

    # Secret Loop #9: ASM / ESM Stage Exit Penny Surge (₹2 - ₹300, Volume > 3.5x, Circuit Safe)
    if (2.0 <= price <= 300.0) and effective_vol_ratio >= 3.5 and not circuit_locked:
        edges.append({
            "id": 9,
            "code": "ASM_ESM_PENNY_SURGE",
            "badge": "SECRET LOOP #9: PENNY 3.5x+ SURGE",
            "loop_tag": "Secret Loop #9: Penny 3.5x+ Surge",
            "side": "BUY" if day_change_pct >= 0 else "WATCH",
            "reason": f"Small/Penny stock ₹{price} mein {effective_vol_ratio:.1f}x abnormal volume surge (Circuit Safe — Exit liquidity active)!",
        })

    # Bonus Algo VWAP Pullback (±0.25%) + Green Bounce (tagged alongside)
    if len(today_df) >= 2 and price > ema50_1d and vwap > 0:
        last_2 = today_df.tail(2)
        last_bar = today_df.iloc[-1]
        green_bounce = float(last_bar["close"]) > float(last_bar["open"]) and price > vwap
        touched_vwap = any(vwap * 0.9975 <= float(r["low"]) <= vwap * 1.0025 for _, r in last_2.iterrows())
        if touched_vwap and green_bounce:
            edges.append({
                "id": 10,
                "code": "ALGO_VWAP_BOUNCE",
                "badge": "ALGO VWAP SUPPORT BUY",
                "loop_tag": "Algo VWAP Bounce",
                "side": "BUY / CALL",
                "reason": f"Daily Uptrend (50 EMA ₹{ema50_1d}) mein VWAP ₹{vwap} (±0.25%) touch karke green algo bounce candle bani!",
            })

    return {
        "edges": edges,
        "is_nr7": is_nr7_watchlist,
        "has_edge": len(edges) > 0,
    }


def analyze_stock_bundle(
    bundle: dict[str, Any],
    world_bias: dict[str, Any] | None = None,
    sector_map: dict[str, dict[str, Any]] | None = None,
    session_info: dict[str, Any] | None = None,
    option_chain_summary: dict[str, Any] | None = None,
    mwpl_info: dict[str, Any] | None = None,
    user_capital: float = 20000.0,
) -> dict[str, Any] | None:
    """Run all 12 Professional Market Checks on one stock bundle and return the 12-Point Trade Audit Card."""
    info = bundle["info"]
    meta = bundle.get("meta") or {}
    df_15m: pd.DataFrame = bundle["df_15m"]
    df_1d: pd.DataFrame = bundle["df_1d"]

    world_bias = world_bias or {"bias": "SIDEWAYS", "vix": 14.0, "vix_chg_pct": 0.0}
    sector_map = sector_map or {}
    session_info = session_info or {"is_late_theta": False, "is_expiry_day": False}
    market_bias = world_bias.get("bias", "SIDEWAYS")

    if df_15m.empty and df_1d.empty:
        return None

    df = df_15m if len(df_15m) >= 15 else df_1d
    if df.empty or len(df) < 5:
        return None

    latest_dt = df["dt"].iloc[-1]
    latest_date = latest_dt.date()
    today_df = df[df["dt"].dt.date == latest_date]
    if today_df.empty:
        today_df = df.tail(25)

    live_price = meta.get("regularMarketPrice")
    if live_price is None or np.isnan(live_price) or float(live_price) <= 0:
        live_price = float(df["close"].iloc[-1])
    price = round(float(live_price), 2)

    # Previous Day OHLC for Pivot Points & Day Change
    if len(df_1d) >= 2:
        last_1d_date = df_1d["dt"].iloc[-1].date()
        prev_bar = df_1d.iloc[-2] if last_1d_date == latest_date else df_1d.iloc[-1]
        pdh = round(float(prev_bar["high"]), 2)
        pdl = round(float(prev_bar["low"]), 2)
        pdc = round(float(prev_bar["close"]), 2)
    else:
        pdh = round(float(today_df["high"].max()), 2)
        pdl = round(float(today_df["low"].min()), 2)
        pdc = round(float(meta.get("chartPreviousClose") or meta.get("previousClose") or df["open"].iloc[0]), 2)

    prev_close = pdc
    day_change = round(price - prev_close, 2)
    day_change_pct = round((day_change / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    # Classic Pivot Points
    pp = round((pdh + pdl + pdc) / 3.0, 2)
    r1 = round(2.0 * pp - pdl, 2)
    s1 = round(2.0 * pp - pdh, 2)
    r2 = round(pp + (pdh - pdl), 2)
    s2 = round(pp - (pdh - pdl), 2)
    pivots = {"pp": pp, "r1": r1, "r2": r2, "s1": s1, "s2": s2, "pdh": pdh, "pdl": pdl}

    # Day High / Low / 15-Min ORB
    day_high = round(float(max(today_df["high"].max(), price)), 2)
    day_low = round(float(min(today_df["low"].min(), price)), 2)
    orb_bar = today_df.iloc[0]
    orb_high = round(float(orb_bar["high"]), 2)
    orb_low = round(float(orb_bar["low"]), 2)

    # Session VWAP
    tp = (today_df["high"] + today_df["low"] + today_df["close"]) / 3.0
    vol_sum = float(today_df["volume"].sum())
    vwap = round(float((tp * today_df["volume"]).sum() / vol_sum), 2) if vol_sum > 0 else round(float(tp.mean()), 2)

    # Multi-Timeframe EMAs
    # 1) 15m EMAs + RSI + ADX + ATR
    close_15 = df["close"]
    ema9 = round(float(_ema(close_15, 9).iloc[-1]), 2)
    ema20 = round(float(_ema(close_15, 20).iloc[-1]), 2)
    ema50_15m = round(float(_ema(close_15, 50).iloc[-1]), 2)
    rsi14 = _rsi(close_15, 14)
    adx14 = _adx(df, 14)
    atr14 = _atr(df, 14)

    # 2) 1-Hour Resampled Trend (from 15m bars)
    try:
        df_1h = (
            df.set_index("dt")
            .resample("1h")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
            .dropna()
        )
        ema20_1h = round(float(_ema(df_1h["close"], 20).iloc[-1]), 2) if len(df_1h) >= 5 else ema20
    except Exception:
        ema20_1h = ema20

    # 3) Daily 50 EMA & 200 EMA
    if len(df_1d) >= 10:
        ema50_1d = round(float(_ema(df_1d["close"], 50).iloc[-1]), 2)
        ema200_1d = round(float(_ema(df_1d["close"], 200).iloc[-1]), 2)
    else:
        ema50_1d = ema50_15m
        ema200_1d = ema50_15m

    mtf_bull_aligned = bool(price > ema20 and price > ema20_1h and price > ema50_1d and price > ema200_1d)
    mtf_bear_aligned = bool(price < ema20 and price < ema20_1h and price < ema50_1d and price < ema200_1d)
    ema9_stretch_pct = round(((price - ema9) / ema9) * 100.0, 2) if ema9 > 0 else 0.0

    # Candlestick Patterns (15m + Daily)
    candle_15m = detect_candlestick_patterns(df)
    candle_1d = detect_candlestick_patterns(df_1d)

    # Volume Ratio (10-Day Avg + 15m Spike)
    current_volume = float(meta.get("regularMarketVolume") or today_df["volume"].sum() or 0.0)
    if not df_1d.empty:
        hist_1d = df_1d[df_1d["dt"].dt.date < latest_date]
        if len(hist_1d) < 5:
            hist_1d = df_1d.iloc[:-1] if len(df_1d) > 1 else df_1d
        avg_10d_vol = float(hist_1d["volume"].tail(10).mean()) if not hist_1d.empty else 0.0
    else:
        avg_10d_vol = float(df["volume"].mean()) * 25.0

    vol_ratio = round(current_volume / avg_10d_vol, 2) if avg_10d_vol > 0 else 1.0
    non_zero_bars = df["volume"][df["volume"] > 0]
    avg_15m_vol = float(non_zero_bars.tail(40).mean()) if not non_zero_bars.empty else 0.0
    last_bar_vol = float(today_df["volume"].iloc[-1])
    intraday_spike = round(last_bar_vol / avg_15m_vol, 2) if avg_15m_vol > 0 else 1.0
    effective_vol_ratio = max(vol_ratio, round(intraday_spike * 0.85, 2))

    # Proximity
    dist_from_high_pct = ((day_high - price) / day_high * 100.0) if day_high > 0 else 99.0
    dist_from_low_pct = ((price - day_low) / day_low * 100.0) if day_low > 0 else 99.0

    # Stronger Fake Breakout / Operator Trap / Circuit / Anti-Chasing Filter (#12)
    day_range_pct = ((day_high - day_low) / price * 100.0) if price > 0 else 0.0
    last_bar = today_df.iloc[-1]
    last_o, last_h, last_l, last_c = float(last_bar["open"]), float(last_bar["high"]), float(last_bar["low"]), float(last_bar["close"])
    last_body = max(abs(last_c - last_o), 1e-6)
    last_upper_wick = last_h - max(last_o, last_c)
    last_bar_red = bool(last_c < last_o)

    circuit_freeze = bool(abs(day_change_pct) >= 4.8 and (dist_from_high_pct < 0.08 or dist_from_low_pct < 0.08) and len(today_df) >= 3 and (float(today_df.tail(2)["high"].max()) - float(today_df.tail(2)["low"].min())) / max(price, 1e-6) < 0.0015)
    circuit_locked = bool((day_range_pct < 0.15 and len(today_df) >= 3) or current_volume <= 0 or avg_10d_vol < 25_000 or circuit_freeze)
    near_resistance = bool(price >= r1 * 0.992 or price >= pdh * 0.992)
    resistance_red_trap = bool(last_bar_red and intraday_spike >= 1.5 and near_resistance)
    upper_wick_bull_trap = bool(last_upper_wick > 1.5 * last_body and day_change_pct > 1.2 and dist_from_high_pct < 0.8)
    low_vol_fake_breakout = bool(len(today_df) >= 3 and ((price > orb_high and day_change_pct > 0.5) or (price > pdh)) and effective_vol_ratio < 1.1)

    # Sector Strength (#10)
    sec_key = SECTOR_MAPPING.get(info.get("sector", ""), "Infra")
    sec_info = sector_map.get(sec_key) or {"name": info.get("sector", "Sector"), "change_pct": 0.0, "rank": 5}
    sec_chg = float(sec_info.get("change_pct", 0.0))

    # --- Determine Bullish vs Bearish Direction ---
    bull_pts = 0
    if mtf_bull_aligned:
        bull_pts += 20
    elif price > ema20 and price > ema50_1d:
        bull_pts += 12
    if candle_15m["bullish_hit"] or candle_1d["bullish_hit"]:
        bull_pts += 12
    if price > vwap and abs(ema9_stretch_pct) <= 4.0:
        bull_pts += 15
    if effective_vol_ratio >= 1.8:
        bull_pts += 16
    elif effective_vol_ratio >= 1.2:
        bull_pts += 8
    if price > orb_high or price > pdh:
        bull_pts += 12
    if 55.0 <= rsi14 <= 72.0:
        bull_pts += 10
    if adx14 > 22.0:
        bull_pts += 8
    if sec_chg > 0.2:
        bull_pts += 7
    if price <= 100.0 and effective_vol_ratio >= 2.5 and dist_from_high_pct <= 2.0:
        bull_pts += 8

    bear_pts = 0
    if mtf_bear_aligned:
        bear_pts += 20
    elif price < ema20 and price < ema50_1d:
        bear_pts += 12
    if candle_15m["bearish_hit"] or candle_1d["bearish_hit"]:
        bear_pts += 12
    if price < vwap:
        bear_pts += 15
    if effective_vol_ratio >= 1.5 and day_change_pct < 0:
        bear_pts += 16
    if price < orb_low or price < pdl:
        bear_pts += 12
    if 28.0 <= rsi14 <= 45.0:
        bear_pts += 10
    if adx14 > 22.0:
        bear_pts += 8
    if sec_chg < -0.2:
        bear_pts += 7

    direction = "BEARISH" if (bear_pts > bull_pts + 10 and price < vwap) else "BULLISH"

    # Chasing Extended Spike / Exhaustion Trap (blocks TRIDENT +11% Day-High Traps!)
    chasing_spike_trap = bool(
        (direction == "BULLISH" and (day_change_pct >= 5.0 or (day_change_pct >= 3.2 and dist_from_high_pct <= 0.6)))
        or (direction == "BEARISH" and (day_change_pct <= -5.0 or (day_change_pct <= -3.2 and dist_from_low_pct <= 0.6)))
    )
    trap_detected = bool(circuit_locked or resistance_red_trap or chasing_spike_trap or upper_wick_bull_trap)

    # --- Exact Entry, Target (1:2.25 R:R), Stop-Loss & Position Sizing (#11) ---
    min_sl_pct = 0.015 if price >= 100 else 0.022
    max_sl_pct = 0.055 if price >= 100 else 0.075
    atr_sl = max(atr14 * 1.15, price * min_sl_pct)

    if direction == "BEARISH":
        struct_stop = max(vwap, ema20, orb_high) - price
        sl_dist = max(atr_sl, struct_stop if 0 < struct_stop < price * max_sl_pct else atr_sl)
        sl_dist = min(sl_dist, price * max_sl_pct)
        stop_loss = round(price + sl_dist, 2)
        risk_per_share = max(0.05, stop_loss - price)
        target_price = round(max(0.05, price - risk_per_share * 2.25), 2)
        target_pct = round(((price - target_price) / price) * 100.0, 2) if price > 0 else 0.0
        sl_pct = round(((stop_loss - price) / price) * 100.0, 2) if price > 0 else 0.0
    else:
        struct_stop = price - min(vwap, ema20, orb_low)
        sl_dist = max(atr_sl, struct_stop if 0 < struct_stop < price * max_sl_pct else atr_sl)
        sl_dist = min(sl_dist, price * max_sl_pct)
        stop_loss = round(max(0.05, price - sl_dist), 2)
        risk_per_share = max(0.05, price - stop_loss)
        target_price = round(price + risk_per_share * 2.25, 2)
        target_pct = round(((target_price - price) / price) * 100.0, 2) if price > 0 else 0.0
        sl_pct = round(((price - stop_loss) / price) * 100.0, 2) if price > 0 else 0.0

    rr_ratio = round((abs(target_price - price) / max(0.01, risk_per_share)), 2)

    # Strict Capital Protection Sizing: max 1.0% capital risk per trade
    max_risk_inr = round(user_capital * 0.01, 2)
    safe_qty_by_risk = max(1, int(max_risk_inr // max(0.05, risk_per_share)))
    max_qty_by_cap = max(0, int(user_capital // max(0.05, price)))
    recommended_qty = min(safe_qty_by_risk, max_qty_by_cap) if max_qty_by_cap > 0 else 0

    # --- Build the 12-Point Pro Trader Audit Checklist ---
    vix_val = float(world_bias.get("vix", 14.0))
    vix_chg = float(world_bias.get("vix_chg_pct", 0.0))
    is_bull = direction == "BULLISH"

    # Check 1: Multi-Timeframe Alignment
    c1_pass = mtf_bull_aligned if is_bull else mtf_bear_aligned
    c1_detail = (
        f"Daily (200 EMA ₹{ema200_1d}, 50 EMA ₹{ema50_1d}) + 1H (₹{ema20_1h}) + 15m (₹{ema20}) "
        + ("teeno UPTREND mein aligned hain" if c1_pass else "abhi teeno timeframes ek disha mein aligned nahi hain")
    )

    # Check 2: Candlestick Pattern & Wick Psychology
    c2_pass = candle_15m["bullish_hit"] if is_bull else candle_15m["bearish_hit"]
    c2_detail = f"15m Pattern: {candle_15m['pattern']} | Daily: {candle_1d['pattern']} — {candle_15m['wick_note']}"

    # Check 3: Volume & Institutional Footprint
    c3_pass = effective_vol_ratio >= 1.8
    c3_detail = (
        f"Volume {effective_vol_ratio:.2f}x 10-Day Avg — "
        + ("Strong Institutional Buying/Selling!" if c3_pass else "Low-Volume Trap Alert (1.8x+ volume chahiye)")
    )

    # Check 4: VWAP & 9 EMA Stretch Guard
    not_stretched = (ema9_stretch_pct <= 4.0) if is_bull else (ema9_stretch_pct >= -4.0)
    vwap_ok = (price > vwap) if is_bull else (price < vwap)
    c4_pass = bool(vwap_ok and not_stretched)
    c4_detail = (
        f"Price ₹{price} vs VWAP ₹{vwap} | 9 EMA se doori {ema9_stretch_pct:+.2f}% "
        + ("(Safe Zone <=4%)" if not_stretched else "(Over-stretched >4% — Avoid Chasing Top)")
    )

    # Check 5: Support, Resistance & 15m ORB
    c5_pass = (price > orb_high or price > pdh) if is_bull else (price < orb_low or price < pdl)
    c5_detail = f"ORB: ₹{orb_low}–₹{orb_high} | PDH: ₹{pdh} / PDL: ₹{pdl} | Pivots S1: ₹{s1}, R1: ₹{r1}"

    # Check 6: RSI (14) & ADX (14) Trend Strength
    rsi_ok = (55.0 <= rsi14 <= 72.0) if is_bull else (28.0 <= rsi14 <= 45.0)
    adx_ok = adx14 > 22.0
    c6_pass = bool(rsi_ok and adx_ok)
    if adx14 < 18.0:
        adx_msg = f"ADX {adx14} < 18: Market Sideways Hai — Option Buying Mat Karein, Theta Decay Nuksan Karega!"
    else:
        adx_msg = f"ADX {adx14} ({'Strong Trend >22' if adx_ok else 'Moderate'})"
    c6_detail = f"RSI(14) = {rsi14} | {adx_msg}"

    # Check 7: Option Chain / PCR / Strike
    step = 100.0 if price >= 2500 else (50.0 if price >= 1000 else (20.0 if price >= 400 else (10.0 if price >= 150 else 5.0)))
    atm_strike = _round_to_step(price, step)
    option_rec = None
    if info.get("fno"):
        if is_bull:
            itm_strike = int(max(step, atm_strike - step))
            option_rec = {
                "type": "CE (CALL)",
                "strike": atm_strike,
                "safe_itm_strike": itm_strike,
                "label": f"{info['symbol'].replace('.NS', '')} {itm_strike} CE (ITM) / {atm_strike} CE (ATM)",
                "rule": "Hamesha 1-Step ITM ya ATM CALL lein (Deep OTM avoid karein)",
            }
        else:
            itm_strike = int(atm_strike + step)
            option_rec = {
                "type": "PE (PUT)",
                "strike": atm_strike,
                "safe_itm_strike": itm_strike,
                "label": f"{info['symbol'].replace('.NS', '')} {itm_strike} PE (ITM) / {atm_strike} PE (ATM)",
                "rule": "Hamesha 1-Step ITM ya ATM PUT lein",
            }
        real_pcr = option_chain_summary.get("pcr") if (option_chain_summary and option_chain_summary.get("is_live_oi")) else None
        if real_pcr is not None:
            c7_pass = (real_pcr >= 1.15) if is_bull else (real_pcr <= 0.85)
            c7_detail = (
                f"Live NSE OC ({option_chain_summary.get('expiry', '')}): {option_chain_summary['pcr_signal']} | "
                f"Max Pain {option_chain_summary.get('max_pain')} | Strike: {option_rec['label']}"
            )
        else:
            c7_pass = (not circuit_locked) and (c4_pass or c3_pass)
            c7_detail = f"F&O Strike: {option_rec['label']} (Click Chart/X-Ray for Live NSE OI)"
    else:
        c7_pass = not circuit_locked
        c7_detail = f"Cash Equity / Penny Share (No F&O) — Delivery/Intraday ke liye S1 ₹{s1} / R1 ₹{r1}"

    # Check 8: India VIX & Time-Decay (Theta) Guard
    theta_risk = bool(session_info.get("is_late_theta") and session_info.get("is_expiry_day") and effective_vol_ratio < 2.0)
    vix_ok = (12.0 <= vix_val <= 22.0) and not theta_risk
    c8_pass = vix_ok
    c8_detail = (
        f"India VIX {vix_val:.2f} ({vix_chg:+.1f}%) — "
        + ("2:30 PM Expiry Theta Risk" if theta_risk else ("VIX < 12: Quick profit booking advised" if vix_val < 12 else "Healthy volatility regime"))
    )

    # Check 9: World / Global Pre-Market Mood
    c9_pass = (market_bias == "BULLISH") if is_bull else (market_bias == "BEARISH")
    c9_detail = f"Global + Nifty Mood: {market_bias} (Composite {world_bias.get('composite_pct', 0):+.2f}%)"

    # Check 10: Sector Strength Check
    c10_pass = (sec_chg >= 0.25) if is_bull else (sec_chg <= -0.25)
    c10_detail = f"Sector {sec_info.get('name', sec_key)} (#{sec_info.get('rank', '-')}): {sec_chg:+.2f}% aaj"

    # Check 11: Risk-to-Reward & Position Sizing
    c11_pass = rr_ratio >= 2.0
    c11_detail = f"R:R = 1:{rr_ratio} | ₹{int(user_capital):,} capital par Safe Qty: {recommended_qty} shares (Max 1% risk ₹{max_risk_inr:.0f})"

    # Check 12: Fake Breakout, Chasing & Operator Trap Filter
    c12_pass = not trap_detected and not low_vol_fake_breakout
    c12_status = "PASS" if c12_pass else ("WARN" if (low_vol_fake_breakout and not trap_detected) else "FAIL")
    if circuit_locked:
        c12_detail = "FAIL — Upper/Lower Circuit Lock ya Zero Liquidity (Entry unsafe!)"
    elif chasing_spike_trap:
        c12_detail = f"FAIL — Extended Spike Trap! Aaj pehle hi {day_change_pct:+.2f}% chal chuka hai (Top par chase mat karein)"
    elif upper_wick_bull_trap:
        c12_detail = "FAIL — Day High par Upper Rejection Wick (Sellers active, Bull Trap risk!)"
    elif resistance_red_trap:
        c12_detail = f"FAIL — R1/PDH ke paas badi Red Volume Candle ({intraday_spike:.1f}x) Trap Alert!"
    elif low_vol_fake_breakout:
        c12_detail = f"WARN — Breakout hua hai par Volume sirf {effective_vol_ratio:.2f}x hai (Fake Breakout Risk)"
    else:
        c12_detail = "PASS — Clean Orderflow (Koi Circuit, Chasing Spike ya Trap nahi)"

    c1_status = "PASS" if c1_pass else ("WARN" if ((is_bull and price > ema20) or ((not is_bull) and price < ema20)) else "FAIL")
    c2_status = "PASS" if c2_pass else "FAIL"
    c3_status = "PASS" if c3_pass else ("WARN" if effective_vol_ratio >= 1.2 else "FAIL")
    c4_status = "PASS" if (vwap_ok and abs(ema9_stretch_pct) <= 2.5 and not chasing_spike_trap) else ("WARN" if c4_pass and not chasing_spike_trap else "FAIL")
    c5_status = "PASS" if c5_pass else "WARN"
    c6_status = "PASS" if c6_pass else ("WARN" if adx14 >= 18.0 else "FAIL")
    c7_status = "PASS" if c7_pass else "WARN"
    c8_status = "PASS" if c8_pass else ("WARN" if not theta_risk else "FAIL")
    c9_status = "PASS" if c9_pass else ("WARN" if market_bias == "NEUTRAL" else "FAIL")
    c10_status = "PASS" if c10_pass else ("WARN" if abs(sec_chg) < 0.25 else "FAIL")
    c11_status = "PASS" if c11_pass else "FAIL"

    twelve_checks = [
        {"id": 1, "title": "Multi-Timeframe Trend (Daily 200/50 EMA + 1H + 15m)", "status": c1_status, "passed": c1_status == "PASS", "detail": c1_detail},
        {"id": 2, "title": "Candlestick Pattern & Wick Rejection", "status": c2_status, "passed": c2_status == "PASS", "detail": c2_detail},
        {"id": 3, "title": "Volume & Institutional Footprint (>=1.8x Avg)", "status": c3_status, "passed": c3_status == "PASS", "detail": c3_detail},
        {"id": 4, "title": "VWAP & 9 EMA Anti-Top / Anti-Chasing Guard", "status": c4_status, "passed": c4_status == "PASS", "detail": c4_detail},
        {"id": 5, "title": "Support/Resistance Pivots & 15m ORB", "status": c5_status, "passed": c5_status == "PASS", "detail": c5_detail},
        {"id": 6, "title": "RSI(14) Sweet Spot & ADX(14) > 22 Strength", "status": c6_status, "passed": c6_status == "PASS", "detail": c6_detail},
        {"id": 7, "title": "Option Chain PCR / Strike Selection (ITM/ATM)", "status": c7_status, "passed": c7_status == "PASS", "detail": c7_detail},
        {"id": 8, "title": "India VIX & Expiry Theta Decay Guard", "status": c8_status, "passed": c8_status == "PASS", "detail": c8_detail},
        {"id": 9, "title": "Global / GIFT Nifty Pre-Market Mood Alignment", "status": c9_status, "passed": c9_status == "PASS", "detail": c9_detail},
        {"id": 10, "title": "NSE Sector Strength Alignment", "status": c10_status, "passed": c10_status == "PASS", "detail": c10_detail},
        {"id": 11, "title": "Strict 1:2+ Risk-Reward & 1% Max Risk Cap", "status": c11_status, "passed": c11_status == "PASS", "detail": c11_detail},
        {"id": 12, "title": "Strong Anti-Trap, Fake Breakout & Circuit Shield", "status": c12_status, "passed": c12_status == "PASS", "detail": c12_detail},
    ]

    # Weighted Trade Match Score (0 - 100%)
    weights = [12, 10, 12, 12, 9, 10, 7, 5, 5, 7, 6, 5]  # sum = 100
    raw_score = sum(w for chk, w in zip(twelve_checks, weights) if chk["passed"])
    if not c1_pass and ((is_bull and price > ema20) or ((not is_bull) and price < ema20)):
        raw_score += 5
    if not c3_pass and effective_vol_ratio >= 1.2:
        raw_score += 5
    if not c6_pass and adx14 >= 18:
        raw_score += 4

    passed_count = sum(1 for c in twelve_checks if c["passed"])
    match_score = min(100, int(raw_score))
    if circuit_locked:
        match_score = min(match_score, 25)
    elif chasing_spike_trap or upper_wick_bull_trap or resistance_red_trap:
        match_score = min(match_score, 54)

    # Dedicated Same-Day Intraday Plan capped within overhead S/R room
    intra_sl_dist = round(max(price * 0.0055, min(atr14 * 0.75, price * 0.015)), 2)
    intra_tgt_dist = round(max(intra_sl_dist * 2.1, price * 0.012), 2)
    if direction == "BEARISH":
        intra_sl = round(price + intra_sl_dist, 2)
        raw_intra_tgt = round(max(0.05, price - intra_tgt_dist), 2)
        next_sup = max([x for x in (s1, pdl) if 0 < x < price * 0.994] or [raw_intra_tgt])
        intra_tgt = round(max(raw_intra_tgt, min(price * 0.991, next_sup * 0.998)) if next_sup < price * 0.985 else raw_intra_tgt, 2)
        intra_act = "SELL INTRADAY (MIS)"
    else:
        intra_sl = round(max(0.05, price - intra_sl_dist), 2)
        raw_intra_tgt = round(price + intra_tgt_dist, 2)
        next_res = min([x for x in (r1, pdh) if x > price * 1.006] or [raw_intra_tgt])
        intra_tgt = round(min(raw_intra_tgt, max(price * 1.009, next_res * 0.998)) if next_res > price * 1.012 else raw_intra_tgt, 2)
        intra_act = "BUY INTRADAY (MIS)"
    intra_tgt_pct = round((abs(intra_tgt - price) / max(0.01, price)) * 100.0, 2)
    intra_sl_pct = round((abs(price - intra_sl) / max(0.01, price)) * 100.0, 2)

    not_overstretched = (ema9_stretch_pct <= 4.0) if is_bull else (ema9_stretch_pct >= -4.0)
    adx_trending = adx14 >= 20.0
    score_ok = (match_score >= 68) if direction == "BEARISH" else (match_score >= 70)

    # Rule 4: Directional Alignment Conflicts
    alignment_conflicts: list[str] = []
    if is_bull and sec_chg < -0.25:
        alignment_conflicts.append(f"Sector Conflict: Stock Bullish hai par {sec_info.get('name', sec_key)} Sector {sec_chg:+.2f}% Red hai")
    elif (not is_bull) and sec_chg > 0.25:
        alignment_conflicts.append(f"Sector Conflict: Stock Bearish hai par {sec_info.get('name', sec_key)} Sector {sec_chg:+.2f}% Green hai")
    if is_bull and market_bias == "BEARISH":
        alignment_conflicts.append("Market Conflict: Broader Nifty / Global mood BEARISH hai")
    elif (not is_bull) and market_bias == "BULLISH":
        alignment_conflicts.append("Market Conflict: Broader Nifty / Global mood BULLISH hai")
    if option_chain_summary and option_chain_summary.get("is_live_oi") and option_chain_summary.get("pcr") is not None:
        oc_pcr = float(option_chain_summary["pcr"])
        if is_bull and oc_pcr < 0.85:
            alignment_conflicts.append(f"Option Chain Conflict: Heavy Call Writing resistance hai (PCR {oc_pcr} < 0.85)")
        elif (not is_bull) and oc_pcr > 1.15:
            alignment_conflicts.append(f"Option Chain Conflict: Strong Put Support hai (PCR {oc_pcr} > 1.15)")

    safety_reasons: list[str] = []
    if circuit_locked:
        safety_reasons.append("Circuit Lock / Zero Liquidity")
    if chasing_spike_trap:
        safety_reasons.append(f"Chasing Trap ({day_change_pct:+.1f}% already moved — top par buy mat karein)")
    if upper_wick_bull_trap:
        safety_reasons.append("Upper-Wick Rejection at Day High (Bull Trap Risk)")
    if resistance_red_trap:
        safety_reasons.append("Resistance Red Trap Alert")
    if low_vol_fake_breakout:
        safety_reasons.append(f"Low-Volume Breakout ({effective_vol_ratio:.1f}x < 1.1x)")
    if not adx_trending:
        safety_reasons.append(f"Sideways/Weak Trend (ADX {adx14} < 20 — Theta/Chop Loss Risk)")
    if not not_overstretched:
        safety_reasons.append(f"Over-stretched ({ema9_stretch_pct:+.1f}% away from 9 EMA)")
    if rr_ratio < 2.0:
        safety_reasons.append(f"Weak Risk-Reward (1:{rr_ratio} < 1:2)")
    if not score_ok:
        safety_reasons.append(f"Low Conviction ({match_score}% < 70%)")

    safe_to_trade = len(safety_reasons) == 0
    safety_block_reason = " • ".join(safety_reasons)

    is_intraday_ready = bool(
        safe_to_trade
        and adx14 >= 20.0
        and abs(day_change_pct) < 4.5
        and ((is_bull and price > vwap and day_change_pct >= 0.15) or ((not is_bull) and price < vwap and day_change_pct <= -0.15))
    )

    if safe_to_trade and match_score >= 82 and not alignment_conflicts:
        verdict = "STRONG SETUP"
    elif safe_to_trade or (match_score >= 65 and not trap_detected and adx_trending):
        verdict = "CONDITIONAL"
    else:
        verdict = "AVOID / WAIT"

    key_warnings: list[str] = list(safety_reasons) + list(alignment_conflicts)
    if effective_vol_ratio < 1.8:
        key_warnings.append(f"Volume Confirmation Kamzor ({effective_vol_ratio:.2f}x < 1.8x ideal breakout threshold)")
    if market_bias == "NEUTRAL":
        key_warnings.append("Broader Market Regime SIDEWAYS hai — Sirf high-conviction VWAP pullbacks ya wait karein")
    key_warnings.append("No Zero-Loss Guarantee: Market palatne par Strict SL turant follow karein (Max 1% Risk)")
    intraday_score = min(
        100,
        int(match_score + (8 if c5_pass else 0) + (6 if effective_vol_ratio >= 1.5 else 0) + (4 if adx14 >= 24 else 0)),
    )
    intraday_plan = {
        "action": intra_act,
        "entry": price,
        "target": intra_tgt,
        "stop_loss": intra_sl,
        "target_pct": intra_tgt_pct,
        "sl_pct": intra_sl_pct,
        "exit_rule": "3:15 PM IST se pehle exit • 50% target hit par SL Entry par le aayein",
    }

    if circuit_locked:
        signal = "REJECT"
    elif chasing_spike_trap or upper_wick_bull_trap or resistance_red_trap:
        signal = "TRAP ALERT"
    elif not adx_trending or not not_overstretched or rr_ratio < 2.0 or low_vol_fake_breakout:
        signal = "WAIT (SHIELD)"
    elif direction == "BEARISH" and match_score >= 68:
        signal = "STRONG PUT" if match_score >= 85 else "SELL / PUT"
    elif match_score >= 85:
        signal = "STRONG BUY"
    elif match_score >= 70:
        signal = "BUY"
    elif match_score >= 55:
        signal = "WATCH"
    else:
        signal = "REJECT"

    # Primary strategy label
    if circuit_locked:
        primary_strategy = "Circuit / Zero-Liquidity Blocked"
    elif chasing_spike_trap:
        primary_strategy = f"Anti-Chasing Shield (+{abs(day_change_pct):.1f}% Already Moved — Wait Pullback)"
    elif upper_wick_bull_trap or resistance_red_trap:
        primary_strategy = "Resistance / Upper-Wick Trap Alert"
    elif not safe_to_trade:
        primary_strategy = f"Watch / Wait Mode ({'Downtrend' if not is_bull else 'Mixed'} — {safety_reasons[0]})"
    elif price <= 100.0 and effective_vol_ratio >= 2.5 and dist_from_high_pct <= 2.0 and is_bull:
        primary_strategy = "Penny Volume Explosion (₹1–₹100)"
    elif c5_pass and c3_pass and is_bull:
        primary_strategy = "15-Min ORB & Pivot Breakout"
    elif c1_pass and c4_pass and is_bull:
        primary_strategy = "Multi-TF + VWAP Institutional Alignment"
    elif not is_bull:
        primary_strategy = "Bearish Breakdown (PUT / PE Setup)"
    else:
        primary_strategy = f"{candle_15m['pattern']} Setup"

    day_open = round(float(today_df["open"].iloc[0]), 2) if not today_df.empty else price
    week52_high = round(float(df_1d["high"].max()), 2) if not df_1d.empty else day_high
    week52_low = round(float(df_1d["low"].min()), 2) if not df_1d.empty else day_low
    from_52w_high_pct = round(((price - week52_high) / max(week52_high, 1e-6)) * 100.0, 2)
    ticker_clean = info["symbol"].replace(".NS", "")

    trend_label = (
        "STRONG UPTREND" if (price > ema50_1d and price > ema200_1d and price > vwap)
        else ("DOWNTREND / WEAK" if (price < ema50_1d and price < ema200_1d)
              else "MIXED / CONSOLIDATION")
    )

    buy_trigger = round(price if (is_bull and safe_to_trade) else max(price * 1.003, vwap, orb_high, ema20), 2)
    buy_t1 = round(max(r1, buy_trigger * 1.022), 2)
    buy_t2 = round(max(r2, buy_trigger * 1.045), 2)
    buy_sl = round(max(0.05, min(s1, buy_trigger * 0.985)), 2)
    call_itm = int(max(step, _round_to_step(buy_trigger, step) - step))
    buy_status = "BUY READY NOW" if (is_bull and safe_to_trade) else f"WAIT — Buy on Breakout above ₹{buy_trigger}"

    sell_trigger = round(price if ((not is_bull) and safe_to_trade) else min(price * 0.997, vwap, orb_low), 2)
    sell_t1 = round(max(0.05, min(s1, sell_trigger * 0.978)), 2)
    sell_t2 = round(max(0.05, min(s2, sell_trigger * 0.955)), 2)
    sell_sl = round(max(r1, vwap, sell_trigger * 1.015), 2)
    put_itm = int(_round_to_step(sell_trigger, step) + step)
    sell_status = "PUT / SELL READY NOW" if ((not is_bull) and safe_to_trade) else f"WAIT — Short / PUT below ₹{sell_trigger}"

    if safe_to_trade and is_bull:
        hindi_summary = f"{ticker_clean} abhi UPTREND mein hai ({match_score}% Strong). Aap ₹{buy_trigger} par BUY / CALL soch sakte hain (Target ₹{buy_t1}–₹{buy_t2}, SL ₹{buy_sl})."
    elif safe_to_trade and not is_bull:
        hindi_summary = f"{ticker_clean} abhi DOWNTREND mein hai ({match_score}% Bearish). Giraawat par PUT/SELL zone mein hai (Target ₹{sell_t1}); naya BUY sirf ₹{buy_trigger} ke upar hi karein."
    else:
        hindi_summary = (
            f"{ticker_clean} abhi {trend_label} mein hai (Score {match_score}% • {safety_block_reason}). "
            f"Abhi safe entry nahi hai — BUY sirf ₹{buy_trigger}+ breakout par aur PUT sirf ₹{sell_trigger}- breakdown par karein."
        )

    both_sides_plan = {
        "trend_label": trend_label,
        "hindi_summary": hindi_summary,
        "buy_view": {
            "status": buy_status,
            "trigger": buy_trigger,
            "target_1": buy_t1,
            "target_2": buy_t2,
            "stop_loss": buy_sl,
            "strike": f"{ticker_clean} {call_itm} CE" if info.get("fno") else f"BUY {ticker_clean} Equity",
        },
        "sell_view": {
            "status": sell_status,
            "trigger": sell_trigger,
            "target_1": sell_t1,
            "target_2": sell_t2,
            "stop_loss": sell_sl,
            "strike": f"{ticker_clean} {put_itm} PE" if info.get("fno") else f"SELL Below ₹{sell_trigger}",
        },
    }

    proofs = [f"{c['title'].split('(')[0].strip()}: {c['detail']}" for c in twelve_checks if c["passed"]][:4]
    if len(proofs) < 4:
        proofs += [f"{c['title'].split('(')[0].strip()}: {c['detail']}" for c in twelve_checks if not c["passed"]][: 4 - len(proofs)]

    audit_reason = (
        f"{signal} ({match_score}% • {passed_count}/12 Checks Pass): {primary_strategy}. "
        f"Candle: {candle_15m['pattern']}, RSI {rsi14}, ADX {adx14}, Vol {effective_vol_ratio:.1f}x."
    )

    # 9 Market Loops Detection
    trap_analysis = detect_institutional_traps(
        info=info,
        df=df,
        today_df=today_df,
        df_1d=df_1d,
        price=price,
        prev_close=prev_close,
        day_change_pct=day_change_pct,
        day_high=day_high,
        orb_high=orb_high,
        vwap=vwap,
        ema50_1d=ema50_1d,
        pdl=pdl,
        pdh=pdh,
        effective_vol_ratio=effective_vol_ratio,
        intraday_spike=intraday_spike,
        circuit_locked=circuit_locked,
        session_info=session_info,
        option_chain_summary=option_chain_summary,
        mwpl_info=mwpl_info,
    )

    # Last 45 15m candles for TradingView-style Candlestick Chart
    tail_df = df.tail(45)
    candles = []
    for _, row in tail_df.iterrows():
        ts_val = int(row["dt"].timestamp())
        candles.append(
            {
                "time": ts_val,
                "open": round(float(row["open"]), 2),
                "high": round(float(row["high"]), 2),
                "low": round(float(row["low"]), 2),
                "close": round(float(row["close"]), 2),
                "volume": int(row["volume"]),
            }
        )

    return {
        "symbol": info["symbol"],
        "ticker": info["symbol"].replace(".NS", ""),
        "name": info["name"],
        "category": info["category"],
        "sector": info["sector"],
        "sector_rank": sec_info.get("rank", 5),
        "sector_chg_pct": sec_chg,
        "fno": bool(info.get("fno")),
        "is_penny": price <= 100.0,
        "is_budget_250": price <= 250.0,
        "price": price,
        "prev_close": prev_close,
        "day_change": day_change,
        "day_change_pct": day_change_pct,
        "day_open": day_open,
        "day_high": day_high,
        "day_low": day_low,
        "week52_high": week52_high,
        "week52_low": week52_low,
        "from_52w_high_pct": from_52w_high_pct,
        "sparkline": [c["close"] for c in candles[-18:]],
        "both_sides_plan": both_sides_plan,
        "orb_high": orb_high,
        "orb_low": orb_low,
        "pivots": pivots,
        "vwap": vwap,
        "ema9": ema9,
        "ema20": ema20,
        "ema20_1h": ema20_1h,
        "ema50_1d": ema50_1d,
        "ema200_1d": ema200_1d,
        "ema9_stretch_pct": ema9_stretch_pct,
        "rsi14": rsi14,
        "adx14": adx14,
        "atr14": atr14,
        "candle_15m": candle_15m,
        "candle_1d": candle_1d,
        "volume": int(current_volume),
        "avg_10d_vol": int(avg_10d_vol),
        "vol_ratio": effective_vol_ratio,
        "score": match_score,
        "passed_checks": passed_count,
        "twelve_checks": twelve_checks,
        "signal": signal,
        "direction": direction,
        "primary_strategy": primary_strategy,
        "buy_price": price,
        "target_price": target_price,
        "stop_loss": stop_loss,
        "target_pct": target_pct,
        "sl_pct": sl_pct,
        "rr_ratio": rr_ratio,
        "recommended_qty": recommended_qty,
        "max_risk_inr": max_risk_inr,
        "circuit_locked": circuit_locked,
        "trap_detected": trap_detected,
        "safe_to_trade": safe_to_trade,
        "safety_block_reason": safety_block_reason,
        "verdict": verdict,
        "alignment_conflicts": alignment_conflicts,
        "key_warnings": key_warnings,
        "is_intraday_ready": is_intraday_ready,
        "intraday_score": intraday_score,
        "intraday_plan": intraday_plan,
        "institutional_edges": trap_analysis["edges"],
        "is_nr7": trap_analysis["is_nr7"],
        "has_institutional_edge": trap_analysis["has_edge"],
        "mwpl": mwpl_info,
        "proofs": proofs[:4],
        "audit_reason": audit_reason,
        "option_rec": option_rec,
        "candles": candles,
    }


def analyze_index_option(
    bundle: dict[str, Any],
    world_bias: dict[str, Any],
    sector_map: dict[str, dict[str, Any]],
    session_info: dict[str, Any],
    option_chain: dict[str, Any],
) -> dict[str, Any]:
    """Generate actionable CALL (CE) / PUT (PE) index decision with real NSE Option Chain PCR & Max Pain."""
    info = bundle["info"]
    symbol = info["symbol"]
    step = 50.0 if symbol == "^NSEI" else 100.0
    lot_size = 75 if symbol == "^NSEI" else 30

    analyzed = analyze_stock_bundle(
        bundle,
        world_bias=world_bias,
        sector_map=sector_map,
        session_info=session_info,
        option_chain_summary=option_chain,
    )
    if not analyzed:
        return {"symbol": symbol, "name": info["name"], "spot": 0.0, "action": "WAIT", "score": 50, "strike_label": "Unavailable"}

    spot = analyzed["price"]
    atm = _round_to_step(spot, step)
    raw_pcr = option_chain.get("pcr")
    pcr = float(raw_pcr) if raw_pcr is not None else None
    adx_val = analyzed["adx14"]
    is_bull_trend = analyzed["direction"] == "BULLISH" and analyzed["price"] > analyzed["vwap"]
    is_bear_trend = analyzed["direction"] == "BEARISH" and analyzed["price"] < analyzed["vwap"]
    pcr_txt = f"PCR {pcr}" if pcr is not None else "Live OI N/A"

    if adx_val < 20.0:
        action = "WAIT (SIDEWAYS / LOW ADX)"
        strike = int(atm)
        strike_type = "NO OPTION BUY"
        hindi_tip = (
            f"ADX = {adx_val} (<20): Market Sideways/Weak Hai — Option Buying Mat Karein, Theta Decay Nuksan Karega! "
            f"ORB High ₹{analyzed['orb_high']:,.2f} ya ORB Low ₹{analyzed['orb_low']:,.2f} breakout ka wait karein."
        )
    elif is_bull_trend and ((pcr is not None and pcr >= 1.05) or analyzed["score"] >= 65):
        action = "BUY CALL (CE)"
        strike = int(atm - step)  # 1-step ITM Call
        strike_type = "1-Step ITM CALL"
        hindi_tip = (
            f"{info['name']} Spot ₹{spot:,.2f} VWAP (₹{analyzed['vwap']:,.2f}) ke upar hai, {pcr_txt}, ADX {adx_val}. "
            f"{strike} CE (1-Step ITM) ya {atm} CE (ATM) Kharidein!"
        )
    elif is_bear_trend and ((pcr is not None and pcr <= 0.95) or analyzed["score"] >= 65):
        action = "BUY PUT (PE)"
        strike = int(atm + step)  # 1-step ITM Put
        strike_type = "1-Step ITM PUT"
        hindi_tip = (
            f"{info['name']} Spot ₹{spot:,.2f} VWAP (₹{analyzed['vwap']:,.2f}) ke neeche hai, {pcr_txt}, ADX {adx_val}. "
            f"{strike} PE (1-Step ITM) ya {atm} PE (ATM) Kharidein!"
        )
    else:
        action = "WAIT (CONFIRMATION)"
        strike = int(atm)
        strike_type = "ATM Watch"
        hindi_tip = (
            f"{pcr_txt}, Max Pain {option_chain.get('max_pain') or 'N/A'}. "
            f"Put Support OI: {option_chain.get('highest_put_oi_strike') or 'N/A'} | Call Resistance OI: {option_chain.get('highest_call_oi_strike') or 'N/A'}."
        )

    return {
        "symbol": symbol,
        "name": info["name"],
        "spot": spot,
        "day_change": analyzed["day_change"],
        "day_change_pct": analyzed["day_change_pct"],
        "vwap": analyzed["vwap"],
        "ema20": analyzed["ema20"],
        "rsi14": analyzed["rsi14"],
        "adx14": adx_val,
        "candle_pattern": analyzed["candle_15m"]["pattern"],
        "orb_high": analyzed["orb_high"],
        "orb_low": analyzed["orb_low"],
        "action": action,
        "score": analyzed["score"],
        "recommended_strike": strike,
        "atm_strike": int(atm),
        "strike_type": strike_type,
        "strike_label": f"{info['name'].upper()} {strike} {'CE' if 'CALL' in action else ('PE' if 'PUT' in action else 'ATM')}",
        "lot_size": lot_size,
        "spot_target": analyzed["target_price"],
        "spot_sl": analyzed["stop_loss"],
        "option_chain": option_chain,
        "institutional_edges": analyzed.get("institutional_edges", []),
        "hindi_tip": hindi_tip,
    }


def build_market_loops_overview(
    analyzed_stocks: list[dict[str, Any]],
    nifty_opt: dict[str, Any],
    bn_opt: dict[str, Any],
    session_info: dict[str, Any],
) -> dict[str, Any]:
    """Build all 9 Interactive Market Loop Cards (5 Core + 4 Secret Loops) + active banner summary."""
    hhmm = int(session_info.get("hhmm") or 0)
    is_live = bool(session_info.get("is_open"))
    is_expiry = bool(session_info.get("is_expiry_day"))

    loop_specs = [
        {
            "loop_id": 1,
            "part": "CORE",
            "code": "GAMMA_SQUEEZE",
            "title": "Loop #1 — Expiry Day 2:15 PM \"Option Sellers Ki Majboori\" (Gamma Squeeze)",
            "timing_label": "Expiry Days (Tue/Thu) • 02:15 PM – 03:25 PM",
            "is_window_open": bool(is_live and is_expiry and hhmm >= 1415),
            "why_trapped_hindi": "Expiry ke din bade Option Sellers Highest Call OI strike par heavy CALL sell karke baithe hote hain. Agar 2:15 PM ke baad Spot us strike ke upar nikal jaye, toh unhe unlimited loss se bachne ke liye ek saath CALL wapas buy karne padte hain — jisse 15–25 min mein 2x–4x spike aata hai!",
            "entry_sl_hindi": "Entry: Jab Spot Highest Call OI strike tod kar 5 min hold kare & Call OI ghatne lage (-ve). SL: Breakout candle ke low ke neeche.",
        },
        {
            "loop_id": 2,
            "part": "CORE",
            "code": "MIS_SQUARE_OFF",
            "title": "Loop #2 — 3:15 PM \"Broker Auto Square-Off\" Loop (MIS Forced Move)",
            "timing_label": "Mon–Fri • 03:10 PM – 03:25 PM",
            "is_window_open": bool(is_live and 1510 <= hhmm <= 1525),
            "why_trapped_hindi": "Sabhi Indian brokers 3:15 PM se 3:25 PM ke beech intraday leveraged (MIS) trades ko jabardasti auto-close karte hain. Jo stocks din mein ±3%+ chale hain, unme bina kisi news ke achanak tez counter-move ya final spike aata hai.",
            "entry_sl_hindi": "Entry: 3:10 PM par ±3%+ move & 2x+ volume wale stocks par fast scalp karein. SL: Strict 0.5%–0.8% aur 3:25 PM se pehle exit.",
        },
        {
            "loop_id": 3,
            "part": "CORE",
            "code": "MORNING_GAP_TRAP",
            "title": "Loop #3 — Subah 9:15 AM \"Emotional Gap-Up / Gap-Down Trap\"",
            "timing_label": "Mon–Fri • 09:15 AM – 10:30 AM",
            "is_window_open": bool(is_live and 915 <= hhmm <= 1030),
            "why_trapped_hindi": "Raat ki news dekh kar retail traders 9:15 AM par market order se Gap-Up mein kharid lete hain. Agar pehli 15-min candle Red close ho aur price VWAP ke neeche aa jaye, toh subah ke buyers trap ho jate hain aur unke SL hit hone se tez girawat aati hai.",
            "entry_sl_hindi": "Entry: +1.8%+ Gap-Up ke baad 1st 15m Red + VWAP ke neeche PUT (PE) lein (ya Gap-Down Green + VWAP ke upar CALL). SL: Day High/Low.",
        },
        {
            "loop_id": 4,
            "part": "CORE",
            "code": "SL_HUNT_REVERSAL",
            "title": "Loop #4 — \"Stop-Loss Hunting\" Wick Reversal Loop (PDL Sweep)",
            "timing_label": "Mon–Fri • 09:30 AM – 03:00 PM",
            "is_window_open": bool(is_live and 930 <= hhmm <= 1500),
            "why_trapped_hindi": "Bade institutions jaan-bujhkar price ko Previous Day Low (PDL) se 0.2%–0.6% neeche le jaakar retail traders ke Stop-Loss kaatte hain, saari liquidity kharidte hain, aur turant lambi lower wick banakar price ko PDL ke upar kheench lete hain.",
            "entry_sl_hindi": "Entry: Jab Lower Wick > 2x Body & 2.2x+ volume ke saath candle wapas PDL ke upar close kare tab BUY/CALL lein. SL: Us wick ke Low ke neeche.",
        },
        {
            "loop_id": 5,
            "part": "CORE",
            "code": "NR7_COILED_SPRING",
            "title": "Loop #5 — \"NR7 Coiled Spring\" (7-Day Narrowest Range Breakout)",
            "timing_label": "Mon–Fri • 09:20 AM+ Breakout & Evening Scan",
            "is_window_open": bool(is_live and hhmm >= 920),
            "why_trapped_hindi": "Jab kisi stock ki aaj ki High-Low range pichle 7 dino mein sabse chhoti (NR7) hoti hai, iska matlab bade players chupke se accumulation kar rahe hain — aur agle din jab woh range tootti hai toh spring ki tarah bada dhamaka hota hai.",
            "entry_sl_hindi": "Entry: 9:20 AM ke baad jaise hi NR7 stock kal ka High (PDH) tode BUY/CALL, ya kal ka Low (PDL) tode PUT/SELL lein. SL: Opposite side ya VWAP.",
        },
        {
            "loop_id": 6,
            "part": "SECRET",
            "code": "MF_TWAP_BTST",
            "title": "Secret Loop #6 — 3:00 PM \"Mutual Fund TWAP / BTST\" Institutional Buy",
            "timing_label": "Mon–Fri • 02:55 PM – 03:25 PM",
            "is_window_open": bool(is_live and 1455 <= hhmm <= 1525),
            "why_trapped_hindi": "Mutual Funds aur Index ETFs din ke aakhri 30 minute (2:55–3:25 PM) mein naye SIP/rebalance paise ko closing VWAP ke paas deploy karne ke liye majboor hote hain — jisse Day High ke paas strong Nifty/Next50 stocks agle subah Gap-Up dete hain.",
            "entry_sl_hindi": "Entry: 2:55–3:25 PM par Day High ke 0.35% andar + 1.8x+ volume wale Nifty/Midcap stocks mein BTST BUY lein. SL: VWAP ya 1.5%.",
        },
        {
            "loop_id": 7,
            "part": "SECRET",
            "code": "FNO_BAN_EXIT",
            "title": "Secret Loop #7 — \"F&O Ban Exit Short-Covering\" (MWPL 80%–84%)",
            "timing_label": "Mon–Fri • 09:20 AM+ (Real NSE MWPL Data)",
            "is_window_open": bool(is_live and hhmm >= 920),
            "why_trapped_hindi": "Jab koi F&O stock NSE Ban se bahar nikalne wala hota hai (MWPL 80%–84% zone mein aata hai), tab naye institutional buyers ko entry ki permission wapas milti hai aur puraane short sellers cover karne par majboor hote hain.",
            "entry_sl_hindi": "Entry: Real NSE MWPL 80%–84.9% wale F&O stock mein 9:20 AM+ ORB High breakout par BUY/CALL lein. SL: ORB Low.",
        },
        {
            "loop_id": 8,
            "part": "SECRET",
            "code": "ALGO_STRADDLE_UNWIND",
            "title": "Secret Loop #8 — 1:30 PM \"Algo Short-Straddle Unwind\" Box Breakout",
            "timing_label": "Mon–Fri • 01:15 PM – 02:10 PM",
            "is_window_open": bool(is_live and 1315 <= hhmm <= 1410),
            "why_trapped_hindi": "Subah 10:00 AM se 1:15 PM tak jab market ek chhote box (<0.65% Nifty / <0.85% BankNifty) mein phas jata hai, tab Option Algos dono side Straddle bech dete hain. 1:15 PM ke baad jaise hi box tootta hai, ek side ke algos stop-loss hit hokar tez rally dete hain!",
            "entry_sl_hindi": "Entry: 1:15–2:10 PM ke beech 10:00–1:15 box ke upar ATM CALL ya neeche ATM PUT lein. SL: Box ka midpoint / VWAP.",
        },
        {
            "loop_id": 9,
            "part": "SECRET",
            "code": "ASM_ESM_PENNY_SURGE",
            "title": "Secret Loop #9 — \"ASM / ESM Stage Exit\" Penny & Small-Cap Surge (3.5x+ Vol)",
            "timing_label": "Mon–Fri • All Day Intraday & Delivery",
            "is_window_open": bool(is_live),
            "why_trapped_hindi": "₹2 se ₹300 ke chote/penny stocks jab ASM/ESM circuit bandishon se nikalte hain toh achanak 3.5x+ volume expansion ke saath multi-day rally shuru hoti hai — par bina circuit filter ke entry khatarnak hoti hai.",
            "entry_sl_hindi": "Entry: Sirf un ₹2–₹300 shares mein lein jaha Vol >= 3.5x ho aur Circuit Lock na ho (Exit liquidity open ho). SL: Tight 2.5%–4%.",
        },
    ]

    cards: list[dict[str, Any]] = []
    active_alerts_banner: list[dict[str, Any]] = []

    for spec in loop_specs:
        code = spec["code"]
        matched: list[dict[str, Any]] = []

        # Include Nifty / Bank Nifty if matched on Loop #1 or others
        for idx_opt in (nifty_opt, bn_opt):
            for edge in idx_opt.get("institutional_edges") or []:
                if edge["code"] == code:
                    matched.append({
                        "symbol": idx_opt["symbol"],
                        "ticker": idx_opt["name"].upper(),
                        "name": idx_opt["name"],
                        "price": idx_opt["spot"],
                        "buy_price": idx_opt["spot"],
                        "target_price": idx_opt["spot_target"],
                        "stop_loss": idx_opt["spot_sl"],
                        "vol_ratio": 1.0,
                        "score": idx_opt["score"],
                        "side": edge["side"],
                        "reason": edge["reason"],
                        "is_index": True,
                    })

        for s in analyzed_stocks:
            if s.get("circuit_locked"):
                continue
            for edge in s.get("institutional_edges") or []:
                if edge["code"] == code:
                    matched.append({
                        "symbol": s["symbol"],
                        "ticker": s["ticker"],
                        "name": s["name"],
                        "price": s["price"],
                        "buy_price": s["buy_price"],
                        "target_price": s["target_price"],
                        "stop_loss": s["stop_loss"],
                        "vol_ratio": s["vol_ratio"],
                        "score": s["score"],
                        "side": edge["side"],
                        "reason": edge["reason"],
                        "is_index": False,
                    })
                    break

        matched.sort(key=lambda m: (m["score"], m["vol_ratio"]), reverse=True)
        card = {
            **spec,
            "matched_count": len(matched),
            "matched_stocks": matched,
        }
        cards.append(card)

        if matched:
            top_m = matched[0]
            prefix = "SECRET LOOP" if spec["part"] == "SECRET" else "LOOP"
            active_alerts_banner.append({
                "loop_id": spec["loop_id"],
                "part": spec["part"],
                "badge": f"{prefix} #{spec['loop_id']} ACTIVE: {top_m['ticker']} ({top_m['side']})",
                "symbol": top_m["symbol"],
                "ticker": top_m["ticker"],
                "price": top_m["price"],
                "score": top_m["score"],
                "reason": top_m["reason"],
            })

    return {
        "cards": cards,
        "banner_highlights": active_alerts_banner,
        "open_windows_count": sum(1 for c in cards if c["is_window_open"]),
        "total_matched": sum(c["matched_count"] for c in cards),
    }
