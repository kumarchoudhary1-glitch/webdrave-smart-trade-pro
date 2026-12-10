"""SQLite persistence for Live User Trade Tracking and Alert Logs (Zero Dummy Capital)."""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone, timedelta
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "trades.db")
INITIAL_CAPITAL = 0.0
DAILY_MAX_LOSS_LIMIT = 10000.0

_DB_LOCK = threading.Lock()


def _now_ist_str() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


def _today_ist_prefix() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Initialize SQLite tables for live trade tracking (no dummy/virtual capital)."""
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    starting_capital REAL NOT NULL,
                    cash_balance REAL NOT NULL,
                    daily_loss_limit REAL NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    name TEXT NOT NULL,
                    instrument_type TEXT NOT NULL DEFAULT 'SHARE',
                    side TEXT NOT NULL,
                    qty INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    current_price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    stop_loss REAL NOT NULL,
                    strategy TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    realized_pnl REAL NOT NULL DEFAULT 0.0,
                    exit_price REAL,
                    opened_at TEXT NOT NULL,
                    closed_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alert_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    signal TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    price REAL NOT NULL,
                    target_price REAL NOT NULL,
                    stop_loss REAL NOT NULL,
                    strategy TEXT NOT NULL,
                    message TEXT NOT NULL,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pinned_stocks (
                    symbol TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    name TEXT NOT NULL,
                    pinned_at TEXT NOT NULL
                )
                """
            )
            row = conn.execute("SELECT id, starting_capital FROM account WHERE id = 1").fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO account (id, starting_capital, cash_balance, daily_loss_limit, updated_at) VALUES (1, ?, ?, ?, ?)",
                    (INITIAL_CAPITAL, INITIAL_CAPITAL, DAILY_MAX_LOSS_LIMIT, _now_ist_str()),
                )
            elif float(row["starting_capital"]) == 500000.0:
                trade_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM paper_trades").fetchone()["cnt"]
                if int(trade_cnt) == 0:
                    conn.execute(
                        "UPDATE account SET starting_capital = 0.0, cash_balance = 0.0, updated_at = ? WHERE id = 1",
                        (_now_ist_str(),),
                    )
            conn.commit()
        finally:
            conn.close()


def place_paper_trade(
    symbol: str,
    ticker: str,
    name: str,
    side: str,
    qty: int,
    entry_price: float,
    target_price: float,
    stop_loss: float,
    strategy: str,
    score: int = 0,
    instrument_type: str = "SHARE",
    db_path: str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Log a live user-executed trade for real-time MTM & Target/SL tracking."""
    init_db(db_path)
    qty = max(1, int(qty))
    entry_price = round(float(entry_price), 2)
    cost = round(qty * entry_price, 2)

    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            now = _now_ist_str()
            cur = conn.execute(
                """
                INSERT INTO paper_trades
                (symbol, ticker, name, instrument_type, side, qty, entry_price, current_price, target_price, stop_loss, strategy, score, status, realized_pnl, opened_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', 0.0, ?)
                """,
                (
                    symbol,
                    ticker,
                    name,
                    instrument_type,
                    side,
                    qty,
                    entry_price,
                    entry_price,
                    round(float(target_price), 2),
                    round(float(stop_loss), 2),
                    strategy,
                    int(score),
                    now,
                ),
            )
            conn.commit()
            return {"ok": True, "trade_id": cur.lastrowid, "invested_amount": cost}
        finally:
            conn.close()


def _calc_pnl(side: str, entry_price: float, exit_or_curr: float, qty: int) -> float:
    if "PUT" in side.upper() or "SELL" in side.upper():
        return round((entry_price - exit_or_curr) * qty, 2)
    return round((exit_or_curr - entry_price) * qty, 2)


def sync_paper_trades_with_live_prices(price_map: dict[str, float], db_path: str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Update MTM prices on open paper trades and auto-close if Target or Stop-Loss is hit."""
    init_db(db_path)
    auto_closed: list[dict[str, Any]] = []

    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            open_rows = conn.execute("SELECT * FROM paper_trades WHERE status = 'OPEN'").fetchall()
            if not open_rows:
                return []

            acct = conn.execute("SELECT * FROM account WHERE id = 1").fetchone()
            cash = float(acct["cash_balance"])
            now = _now_ist_str()

            for row in open_rows:
                sym = row["symbol"]
                live_px = price_map.get(sym)
                if live_px is None or live_px <= 0:
                    continue

                live_px = round(float(live_px), 2)
                side = row["side"]
                qty = int(row["qty"])
                entry = float(row["entry_price"])
                target = float(row["target_price"])
                sl = float(row["stop_loss"])
                is_short = ("PUT" in side.upper() or "SELL" in side.upper())

                hit_target = (live_px <= target) if is_short else (live_px >= target)
                hit_sl = (live_px >= sl) if is_short else (live_px <= sl)

                if hit_target or hit_sl:
                    exit_px = target if hit_target else sl
                    status = "CLOSED_TARGET" if hit_target else "CLOSED_SL"
                    pnl = _calc_pnl(side, entry, exit_px, qty)
                    cash = round(cash + pnl, 2)
                    conn.execute(
                        """
                        UPDATE paper_trades
                        SET current_price = ?, exit_price = ?, status = ?, realized_pnl = ?, closed_at = ?
                        WHERE id = ?
                        """,
                        (live_px, exit_px, status, pnl, now, row["id"]),
                    )
                    auto_closed.append(
                        {"id": row["id"], "ticker": row["ticker"], "status": status, "pnl": pnl, "exit_price": exit_px}
                    )
                else:
                    conn.execute(
                        "UPDATE paper_trades SET current_price = ? WHERE id = ?",
                        (live_px, row["id"]),
                    )

            conn.execute("UPDATE account SET cash_balance = ?, updated_at = ? WHERE id = 1", (cash, now))
            conn.commit()
            return auto_closed
        finally:
            conn.close()


def close_paper_trade_manual(trade_id: int, live_price: float | None = None, db_path: str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Manually close an open paper trade at live_price (or current_price)."""
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
            if not row:
                return {"ok": False, "error": "Trade not found"}
            if row["status"] != "OPEN":
                return {"ok": False, "error": "Trade is already closed"}

            exit_px = round(float(live_price or row["current_price"] or row["entry_price"]), 2)
            qty = int(row["qty"])
            entry = float(row["entry_price"])
            pnl = _calc_pnl(row["side"], entry, exit_px, qty)
            now = _now_ist_str()

            acct = conn.execute("SELECT * FROM account WHERE id = 1").fetchone()
            new_cash = round(float(acct["cash_balance"]) + pnl, 2)

            conn.execute(
                """
                UPDATE paper_trades
                SET current_price = ?, exit_price = ?, status = 'CLOSED_MANUAL', realized_pnl = ?, closed_at = ?
                WHERE id = ?
                """,
                (exit_px, exit_px, pnl, now, trade_id),
            )
            conn.execute("UPDATE account SET cash_balance = ?, updated_at = ? WHERE id = 1", (new_cash, now))
            conn.commit()
            return {"ok": True, "pnl": pnl, "exit_price": exit_px, "cash_balance": new_cash}
        finally:
            conn.close()


def reset_paper_account(db_path: str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Reset saved live trade tracker logs back to Rs 0."""
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            conn.execute("DELETE FROM paper_trades")
            conn.execute(
                "UPDATE account SET starting_capital = ?, cash_balance = ?, updated_at = ? WHERE id = 1",
                (INITIAL_CAPITAL, INITIAL_CAPITAL, _now_ist_str()),
            )
            conn.commit()
            return {"ok": True, "cash_balance": INITIAL_CAPITAL}
        finally:
            conn.close()


def get_paper_portfolio(db_path: str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return complete paper trading summary, open positions with MTM P&L, and closed history."""
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            acct = dict(conn.execute("SELECT * FROM account WHERE id = 1").fetchone())
            rows = [dict(r) for r in conn.execute("SELECT * FROM paper_trades ORDER BY id DESC").fetchall()]
        finally:
            conn.close()

    open_trades = []
    closed_trades = []
    unrealized_pnl = 0.0
    invested_open = 0.0
    realized_total = 0.0
    today_prefix = _today_ist_prefix()
    daily_pnl = 0.0
    wins = 0

    for t in rows:
        qty = int(t["qty"])
        entry = float(t["entry_price"])
        curr = float(t["current_price"])
        if t["status"] == "OPEN":
            mtm = _calc_pnl(t["side"], entry, curr, qty)
            t["unrealized_pnl"] = mtm
            t["pnl_pct"] = round((mtm / max(1.0, entry * qty)) * 100.0, 2)
            unrealized_pnl += mtm
            invested_open += entry * qty
            open_trades.append(t)
        else:
            rpnl = float(t["realized_pnl"])
            realized_total += rpnl
            if rpnl > 0:
                wins += 1
            if (t.get("closed_at") or "").startswith(today_prefix):
                daily_pnl += rpnl
            t["pnl_pct"] = round((rpnl / max(1.0, entry * qty)) * 100.0, 2)
            closed_trades.append(t)

    daily_pnl = round(daily_pnl + unrealized_pnl, 2)
    cash_balance = round(float(acct["cash_balance"]), 2)
    total_equity = round(cash_balance + invested_open + unrealized_pnl, 2)
    win_rate = round((wins / len(closed_trades)) * 100.0, 1) if closed_trades else 0.0
    daily_loss_limit = float(acct["daily_loss_limit"])
    loss_guard_triggered = daily_pnl <= -daily_loss_limit

    return {
        "starting_capital": float(acct["starting_capital"]),
        "cash_balance": cash_balance,
        "invested_open": round(invested_open, 2),
        "unrealized_pnl": round(unrealized_pnl, 2),
        "realized_pnl": round(realized_total, 2),
        "total_equity": total_equity,
        "daily_pnl": daily_pnl,
        "daily_loss_limit": daily_loss_limit,
        "loss_guard_triggered": loss_guard_triggered,
        "win_rate": win_rate,
        "open_count": len(open_trades),
        "closed_count": len(closed_trades),
        "open_trades": open_trades,
        "closed_trades": closed_trades,
    }


def log_alert_if_new(
    symbol: str,
    ticker: str,
    signal: str,
    score: int,
    price: float,
    target_price: float,
    stop_loss: float,
    strategy: str,
    message: str,
    cooldown_minutes: int = 30,
    db_path: str = DEFAULT_DB_PATH,
) -> bool:
    """Insert an alert log only if the same symbol wasn't alerted within cooldown_minutes. Returns True if logged."""
    init_db(db_path)
    cutoff = (datetime.now(IST) - timedelta(minutes=cooldown_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            recent = conn.execute(
                "SELECT id FROM alert_logs WHERE symbol = ? AND created_at >= ? LIMIT 1",
                (symbol, cutoff),
            ).fetchone()
            if recent:
                return False

            conn.execute(
                """
                INSERT INTO alert_logs (symbol, ticker, signal, score, price, target_price, stop_loss, strategy, message, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    symbol,
                    ticker,
                    signal,
                    int(score),
                    round(float(price), 2),
                    round(float(target_price), 2),
                    round(float(stop_loss), 2),
                    strategy,
                    message,
                    _now_ist_str(),
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()


def get_alerts(limit: int = 40, db_path: str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return latest alert logs and unread count."""
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM alert_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
            unread = conn.execute("SELECT COUNT(*) AS cnt FROM alert_logs WHERE is_read = 0").fetchone()["cnt"]
            return {"alerts": rows, "unread_count": int(unread)}
        finally:
            conn.close()


def mark_alerts_read(db_path: str = DEFAULT_DB_PATH) -> None:
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            conn.execute("UPDATE alert_logs SET is_read = 1 WHERE is_read = 0")
            conn.commit()
        finally:
            conn.close()


def get_pinned_stocks(db_path: str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return user's pinned NSE stocks ordered by newest pinned first."""
    init_db(db_path)
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            rows = conn.execute("SELECT symbol, ticker, name, pinned_at FROM pinned_stocks ORDER BY pinned_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def toggle_pinned_stock(
    symbol: str,
    ticker: str | None = None,
    name: str | None = None,
    db_path: str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Pin or unpin an NSE stock persistently in SQLite."""
    init_db(db_path)
    sym = symbol.strip().upper()
    if not sym.endswith(".NS") and not sym.startswith("^"):
        sym += ".NS"
    tkr = (ticker or sym.replace(".NS", "")).strip().upper()
    nm = (name or tkr).strip()

    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            existing = conn.execute("SELECT symbol FROM pinned_stocks WHERE symbol = ?", (sym,)).fetchone()
            if existing:
                conn.execute("DELETE FROM pinned_stocks WHERE symbol = ?", (sym,))
                pinned = False
            else:
                conn.execute(
                    "INSERT INTO pinned_stocks (symbol, ticker, name, pinned_at) VALUES (?, ?, ?, ?)",
                    (sym, tkr, nm, _now_ist_str()),
                )
                pinned = True
            conn.commit()
            rows = conn.execute("SELECT symbol, ticker, name, pinned_at FROM pinned_stocks ORDER BY pinned_at DESC").fetchall()
            return {"ok": True, "symbol": sym, "pinned": pinned, "pinned_stocks": [dict(r) for r in rows]}
        finally:
            conn.close()
