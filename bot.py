#!/usr/bin/env python3
"""Senja Leveraged Momentum — bot paper predicted-stocks-week-01.

Strategi (gate G-PR6-G-PR9 dari kekalahan stocks-01): konsentrasi 1-3
instrumen paling volatil yang tersedia di predicted.gg (levered ETF
3x/2x + crypto-proxy), posisi besar $30k per nama dari paper $100k,
rotasi momentum intraday long-only — saat pasar turun, rotasi masuk
ke ETF inverse (SOXS/SQQQ) yang momentumnya positif. Target return
mingguan >= +3%, fills >= 100 selama lima sesi, profit lock/trailing
per posisi, stop ketat, flatten 15 menit sebelum sesi tutup supaya
split harian tidak membawa gap semalam.

Satu tick per jalan (--once) untuk cron tiap 5 menit; tanpa argumen
juga satu tick. Harga dari feed eksternal Yahoo chart 5m (predicted.gg
tidak menyajikan kuotasi); posisi/equity/fills dari api.predicted.gg.
Order tertag mf1.<commit8>.<n>, volume cap di-shrink ke 85% max_qty.
Secret hanya dari env PREDICTED_API_KEY, tidak pernah dicetak.
"""

import http.client
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, time as dtime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
API_KEY = os.environ.get("PREDICTED_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "00000000")
STATE_PATH = Path(os.environ.get(
    "BOT_STATE",
    str(Path(__file__).resolve().parent / "bot-state.json")))
LOG_PATH = Path(os.environ.get(
    "BOT_LOG",
    str(Path(__file__).resolve().parent / "bot-log.jsonl")))

# Universe volatil: levered bull/bear + crypto-proxy + beta tinggi.
UNIVERSE = ["SOXL", "SOXS", "TQQQ", "SQQQ", "MSTU", "BITX", "NVDL",
            "LABU", "FNGU", "COIN", "MSTR", "HOOD", "CRWV"]
MAX_POSITIONS = 3
NOTIONAL = 30000.0          # per nama; 3 x 30k = 90% paper equity
MOM_BARS = 6                # momentum 30 menit (bar 5m)
MOM_MIN_BPS = 35.0          # ambang entry momentum
TP_BPS = 170.0              # take profit keras
TRAIL_ARM_BPS = 110.0       # trailing aktif setelah +110 bps
TRAIL_GIVEBACK_BPS = 65.0   # keluar bila mundur 65 bps dari puncak
STOP_BPS = -150.0           # stop loss per posisi
TIME_STOP_MIN = 75          # keluar paksa setelah 75 menit
COOLDOWN_MIN = 15           # jeda re-entry simbol sama setelah exit
DD_HALT_PCT = -2.5          # halt entry bila equity -2,5% dari 100k
FLATTEN_BEFORE_CLOSE_MIN = 15
NO_ENTRY_BEFORE_CLOSE_MIN = 45

# Sesi NYSE race (ET): 23, 28, 29, 30 Des 09:30-16:00; 24 Des early
# close 13:00. Di luar sesi ini bot diam (kecuali flatten darurat).
SESSIONS = {
    "2026-12-23": (dtime(9, 30), dtime(16, 0)),
    "2026-12-24": (dtime(9, 30), dtime(13, 0)),
    "2026-12-28": (dtime(9, 30), dtime(16, 0)),
    "2026-12-29": (dtime(9, 30), dtime(16, 0)),
    "2026-12-30": (dtime(9, 30), dtime(16, 0)),
}
ET = ZoneInfo("America/New_York")


def log(event, **fields):
    rec = {"ts": datetime.now(timezone.utc).isoformat(),
           "event": event, **fields}
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    print(json.dumps(rec), flush=True)


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"counter": 0, "entries": 0, "exits": 0, "meta": {},
                "cooldown": {}, "last_fills": None, "halted": False}


def save_state(state):
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(STATE_PATH)


def http_json(method, url, body=None, headers=None, retries=3):
    """(status, payload); runner luar boleh mengganti versi kokoh."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", "senja-leveraged-momentum/1.0")
    req.add_header("Accept-Encoding", "identity")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw)
                                 if raw[:1] in b"{[" else {})
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw)
        except Exception:
            return err.code, {"raw": raw[:200].decode("utf-8", "replace")}
    except (urllib.error.URLError, TimeoutError, OSError,
            ssl.SSLError, http.client.HTTPException, ValueError) as err:
        return 0, {"error": f"{type(err).__name__}: {err}"[:200]}


def api(method, path, body=None):
    return http_json(method, BASE + path, body=body,
                     headers={"Authorization": "Bearer " + API_KEY})


def yahoo_bars(symbol):
    """Bar 5m dua hari terakhir: (closes, last_price) atau (None, None)."""
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{symbol}?interval=5m&range=2d")
    status, payload = http_json("GET", url,
                                headers={"User-Agent": "Mozilla/5.0"})
    if status != 200 or not isinstance(payload, dict):
        return None, None
    try:
        result = payload["chart"]["result"][0]
        stamps = result.get("timestamp") or []
        raw = result["indicators"]["quote"][0]["close"]
        # Hanya bar sesi hari ini (ET): momentum semalam bukan sinyal.
        today = datetime.now(ET).date()
        closes = [c for ts, c in zip(stamps, raw)
                  if c and datetime.fromtimestamp(
                      ts, ET).date() == today]
        last = result["meta"].get("regularMarketPrice") or (
            closes[-1] if closes else None)
        return closes, float(last) if last else None
    except Exception:
        return None, None


def momentum_bps(closes):
    # Minimal 3 bar hari ini; jendela penuh 6 bar (30 menit) bila ada.
    if not closes or len(closes) < 4:
        return None
    bars = min(MOM_BARS, len(closes) - 1)
    ref = closes[-1 - bars]
    if not ref:
        return None
    return (closes[-1] / ref - 1.0) * 10000.0 * (MOM_BARS / bars)


def session_phase(now_et):
    """(phase, minutes_to_close): closed/open/no_entry/flatten."""
    day = SESSIONS.get(now_et.date().isoformat())
    if not day:
        return "closed", None
    open_t, close_t = day
    now_t = now_et.time()
    if now_t < open_t or now_t >= close_t:
        return "closed", None
    mins = ((datetime.combine(now_et.date(), close_t)
             - now_et.replace(tzinfo=None)).total_seconds() / 60.0)
    if mins <= FLATTEN_BEFORE_CLOSE_MIN:
        return "flatten", mins
    if mins <= NO_ENTRY_BEFORE_CLOSE_MIN:
        return "no_entry", mins
    return "open", mins


def place_order(state, symbol, side, qty, why, notional=None):
    state["counter"] = int(state.get("counter", 0)) + 1
    tag = f"mf1.{COMMIT8}.{state['counter']}"
    body = {"symbol": symbol, "asset_class": "stock", "side": side,
            "type": "market", "time_in_force": "day",
            "client_order_id": tag}
    if notional is not None:
        body["notional"] = f"{notional:.2f}"
    else:
        body["qty"] = f"{qty:.6f}"
    status, payload = api("POST", "/v1/orders", body)
    if status == 422 and isinstance(payload, dict):
        # Volume cap: shrink ke 85% max_qty, tag berikutnya.
        err = payload.get("error") or payload
        max_qty = None
        if isinstance(err, dict):
            max_qty = err.get("max_qty") or (
                err.get("details") or {}).get("max_qty")
        if max_qty:
            state["counter"] += 1
            body["client_order_id"] = f"mf1.{COMMIT8}.{state['counter']}"
            body.pop("notional", None)
            body["qty"] = f"{float(max_qty) * 0.85:.6f}"
            status, payload = api("POST", "/v1/orders", body)
            log("volume_cap_shrink", symbol=symbol, side=side,
                qty=body["qty"], http=status)
    ok = status in (200, 201, 202)
    log("order_accepted" if ok else "order_rejected", symbol=symbol,
        side=side, why=why, tag=body["client_order_id"], http=status,
        qty=body.get("qty"), notional=body.get("notional"))
    return payload if ok else None


def tick(state):
    now_et = datetime.now(ET)
    phase, mins_close = session_phase(now_et)

    status, account = api("GET", "/v1/account")
    equity = None
    if status == 200 and isinstance(account, dict):
        for key in ("equity", "domain_equity", "cash"):
            if account.get(key) is not None:
                equity = float(account[key])
                break
        # equity total bisa di domains[0].domain_equity
        if equity is None and account.get("domains"):
            equity = float(account["domains"][0]["domain_equity"])
    status, pos_payload = api("GET", "/v1/positions")
    if status != 200:
        log("positions_failed", http=status)
        raise RuntimeError("positions unreadable; tick aborted")
    positions = {}
    for item in (pos_payload.get("items", [])
                 if isinstance(pos_payload, dict) else []):
        qty = float(item.get("qty") or 0)
        if qty:
            positions[item["symbol"]] = {
                "qty": qty,
                "avg": float(item.get("avg_entry_price")
                             or item.get("average_entry_price")
                             or item.get("avg_price") or 0),
                "mark": float(item.get("mark_price") or 0),
            }
    status, fills_payload = api("GET", "/v1/fills?limit=500")
    fills = None
    if status == 200 and isinstance(fills_payload, dict):
        fills = len(fills_payload.get("items", []))
        state["last_fills"] = fills
    else:
        log("fills_failed", http=status,
            last_fills=state.get("last_fills"))

    meta = state.setdefault("meta", {})
    # Bersihkan meta simbol yang sudah tidak dipegang.
    for sym in list(meta):
        if sym not in positions:
            meta.pop(sym, None)

    if phase == "closed" and not positions:
        log("tick", phase=phase, equity=equity, fills=fills,
            positions=0)
        save_state(state)
        return True

    # Harga + momentum universe (hanya saat sesi / ada posisi).
    prices, moms = {}, {}
    for sym in UNIVERSE:
        closes, last = yahoo_bars(sym)
        if last:
            prices[sym] = last
            moms[sym] = momentum_bps(closes)
    for sym, pos in positions.items():
        if sym not in prices and pos["mark"]:
            prices[sym] = pos["mark"]

    # --- Exit dulu: flatten / TP / trailing / stop / time-stop. ---
    now_ts = time.time()
    for sym, pos in list(positions.items()):
        price = prices.get(sym) or pos["mark"]
        m = meta.setdefault(sym, {"entry_ts": now_ts, "peak_bps": 0.0})
        pnl_bps = None
        if price and pos["avg"]:
            pnl_bps = (price / pos["avg"] - 1.0) * 10000.0
            m["peak_bps"] = max(m.get("peak_bps", 0.0), pnl_bps)
        age_min = (now_ts - m.get("entry_ts", now_ts)) / 60.0
        why = None
        if phase in ("flatten", "closed"):
            why = "flatten_close"
        elif pnl_bps is not None and pnl_bps >= TP_BPS:
            why = "take_profit"
        elif (pnl_bps is not None
              and m.get("peak_bps", 0) >= TRAIL_ARM_BPS
              and pnl_bps <= m["peak_bps"] - TRAIL_GIVEBACK_BPS):
            why = "trailing_lock"
        elif pnl_bps is not None and pnl_bps <= STOP_BPS:
            why = "stop_loss"
        elif age_min >= TIME_STOP_MIN:
            why = "time_stop"
        if why:
            if place_order(state, sym, "sell", abs(pos["qty"]), why):
                state["exits"] = int(state.get("exits", 0)) + 1
                state.setdefault("cooldown", {})[sym] = now_ts
                meta.pop(sym, None)
                positions.pop(sym, None)
                log("exit", symbol=sym, why=why,
                    pnl_bps=round(pnl_bps, 1) if pnl_bps else None)

    # --- Entry: rotasi momentum terkuat, maks 3 nama. ---
    halted = bool(state.get("halted"))
    if equity is not None and equity < 100000 * (1 + DD_HALT_PCT / 100):
        halted = True
        state["halted"] = True
    if phase == "open" and not halted and fills is not None:
        ranked = sorted(
            ((moms[s], s) for s in UNIVERSE
             if moms.get(s) is not None and s not in positions),
            reverse=True)
        cooldown = state.setdefault("cooldown", {})
        for mom, sym in ranked:
            if len(positions) >= MAX_POSITIONS:
                break
            if mom < MOM_MIN_BPS:
                break
            if now_ts - cooldown.get(sym, 0) < COOLDOWN_MIN * 60:
                continue
            price = prices.get(sym)
            if not price:
                continue
            qty = NOTIONAL / price
            if place_order(state, sym, "buy", qty, "momentum_entry"):
                state["entries"] = int(state.get("entries", 0)) + 1
                meta[sym] = {"entry_ts": now_ts, "peak_bps": 0.0}
                positions[sym] = {"qty": qty, "avg": price,
                                  "mark": price}
                log("entry", symbol=sym, mom_bps=round(mom, 1),
                    price=price)
    elif phase == "open" and fills is None:
        log("no_entry", reason="fills_unknown")

    log("tick", phase=phase, equity=equity, fills=fills,
        positions=sorted(positions), mins_to_close=mins_close,
        halted=halted)
    save_state(state)
    return True


def main():
    state = load_state()
    try:
        tick(state)
    except Exception as err:  # tick gagal: state lama utuh, coba lagi
        log("tick_error", error=f"{type(err).__name__}: {err}"[:200])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
