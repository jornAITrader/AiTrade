"""GOLD AI TRADER - MT5 reader (Phase 3 core). READ-ONLY: never places orders.
Run on the Windows PC where MT5 Desktop is open and logged in:
    pip install -r requirements.txt
    python server.py
Then open http://localhost:8000/api/specs
"""
import hmac, os, pathlib, secrets, time
import MetaTrader5 as mt5
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
import uvicorn
from signals import ema, rsi, atr, bias, evaluate

app = FastAPI(title="Gold AI Trader - MT5 reader")
TFS = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15,
       "M30": mt5.TIMEFRAME_M30, "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4,
       "D1": mt5.TIMEFRAME_D1}
HERE = pathlib.Path(__file__).parent
_fails = {}  # ip -> [timestamps] of bad tokens, for rate limiting


def load_token():
    """Access token for the API. Read from env/.env, or generate once and save to .env."""
    if os.environ.get("GT_TOKEN"):
        return os.environ["GT_TOKEN"]
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("GT_TOKEN=") and line[9:].strip():
                return line[9:].strip()
    tok = secrets.token_urlsafe(24)
    with env.open("a") as f:
        f.write(f"GT_TOKEN={tok}\n")
    return tok


TOKEN = load_token()


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api"):
        ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
        now = time.time()
        recent = [t for t in _fails.get(ip, []) if now - t < 60]
        if len(recent) >= 10:
            return JSONResponse({"detail": "Too many bad attempts. Wait a minute."}, status_code=429)
        if not hmac.compare_digest(request.headers.get("x-token", ""), TOKEN):
            _fails[ip] = recent + [now]
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return await call_next(request)


@app.get("/")
def home():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


_last = {"msc": None, "seen": 0.0}  # when the tick last actually changed (local clock)


def connect():
    if not mt5.initialize():
        raise HTTPException(503, f"DATA ERROR: cannot reach MT5 terminal {mt5.last_error()}. "
                                 "Open MT5 Desktop and log in first.")


def find_symbol(override=None):
    """Detect the broker's gold symbol (XAUUSD, XAUUSDm, XAUUSD., GOLD...). Never assume."""
    if override:
        return override
    names = [s.name for s in (mt5.symbols_get() or [])]
    hits = [n for n in names if "XAUUSD" in n.upper()]
    if not hits:
        raise HTTPException(404, "No XAUUSD-like symbol found. Pass ?symbol=YOUR_SYMBOL "
                                 "(MT5 > View > Symbols).")
    hits.sort(key=lambda n: (len(n), n))  # shortest name first, e.g. XAUUSD before XAUUSD.pro
    return hits[0]


def specs(sym):
    if not mt5.symbol_select(sym, True):
        raise HTTPException(404, f"Symbol {sym} not available in Market Watch.")
    i = mt5.symbol_info(sym)
    a = mt5.account_info()
    return {
        "symbol": sym, "digits": i.digits, "contract_size": i.trade_contract_size,
        "tick_size": i.trade_tick_size, "tick_value": i.trade_tick_value,
        "volume_min": i.volume_min, "volume_step": i.volume_step, "volume_max": i.volume_max,
        "profit_currency": i.currency_profit,
        "account_currency": a.currency if a else None,
        "account_mode": ("DEMO" if a.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "LIVE/CONTEST") if a else None,
        "broker": a.company if a else None,
        "note": "tick_value is per 1 lot, in your account currency. Paste these into Gold Ticket.",
    }


def status(sym):
    t = mt5.symbol_info_tick(sym)
    term = mt5.terminal_info()
    now = time.time()
    if t is None or term is None or not term.connected:
        return {"status": "OFFLINE", "reason": "terminal disconnected or no tick"}, None
    if t.time_msc != _last["msc"]:
        _last["msc"], _last["seen"] = t.time_msc, now
    age = now - _last["seen"]
    # Unchanged tick: market closed, or feed stalled. Never show this as LIVE.
    st = "LIVE" if age < 30 else ("DELAYED" if age < 120 else "OFFLINE")
    return {"status": st, "tick_unchanged_seconds": round(age, 1)}, t


@app.get("/api/specs")
def api_specs(symbol: str | None = None):
    connect()
    return specs(find_symbol(symbol))


@app.get("/api/market")
def api_market(symbol: str | None = None):
    connect()
    sym = find_symbol(symbol)
    specs(sym)
    st, t = status(sym)
    out = {"symbol": sym, **st}
    if t:
        out.update(bid=t.bid, ask=t.ask, spread=round(t.ask - t.bid, 5))
    return out


@app.get("/api/indicators")
def api_indicators(tf: str = "H1", symbol: str | None = None):
    connect()
    if tf not in TFS:
        raise HTTPException(400, f"tf must be one of {list(TFS)}")
    sym = find_symbol(symbol)
    specs(sym)
    st, _ = status(sym)
    rates = mt5.copy_rates_from_pos(sym, TFS[tf], 0, 400)
    if rates is None or len(rates) < 215:
        raise HTTPException(503, "DATA ERROR: not enough candles (need 215+). Scroll the chart "
                                 "back in MT5 to download history.")
    rates = rates[:-1]  # drop the still-forming candle: only closed candles are used
    c, h, l = [float(r["close"]) for r in rates], [float(r["high"]) for r in rates], [float(r["low"]) for r in rates]
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    bias = "BULLISH" if e20 > e50 > e200 and c[-1] > e50 else \
           "BEARISH" if e20 < e50 < e200 and c[-1] < e50 else "UNCLEAR"
    return {"symbol": sym, "timeframe": tf, **st, "last_closed_candle_epoch": int(rates[-1]["time"]),
            "close": c[-1], "ema20": e20, "ema50": e50, "ema200": e200,
            "rsi14": rsi(c), "atr14": atr(h, l, c), "ema_bias": bias,
            "note": "Indicators from closed candles only. This is NOT a trade signal."}


@app.get("/api/candles")
def api_candles(tf: str = "M15", count: int = 500, symbol: str | None = None):
    """Candles for the chart. The LAST one is still forming. Times are broker server time."""
    connect()
    if tf not in TFS:
        raise HTTPException(400, f"tf must be one of {list(TFS)}")
    sym = find_symbol(symbol)
    specs(sym)
    r = mt5.copy_rates_from_pos(sym, TFS[tf], 0, max(1, min(count, 2000)))
    if r is None or len(r) == 0:
        raise HTTPException(503, "DATA ERROR: no candles returned.")
    return {"symbol": sym, "timeframe": tf, "candles": [
        {"t": int(x["time"]), "o": float(x["open"]), "h": float(x["high"]),
         "l": float(x["low"]), "c": float(x["close"])} for x in r]}


@app.get("/api/signal")
def api_signal(symbol: str | None = None, risk: float = 0.5, min_rr: float = 2.0):
    """BUY / SELL / WAIT from closed H4, H1, M15 candles + live tick. Balance comes from MT5."""
    connect()
    sym = find_symbol(symbol)
    sp = specs(sym)
    st, t = status(sym)
    if t is None:
        return {"action": "WAIT", "status": st["status"], "reasons": ["No tick. Signals disabled."]}
    acct = mt5.account_info()
    candles = {}
    for tf in ("H4", "H1", "M15"):
        r = mt5.copy_rates_from_pos(sym, TFS[tf], 0, 400)
        if r is None or len(r) < 211:
            return {"action": "WAIT", "status": "DATA ERROR", "reasons": [f"Not enough {tf} candles."]}
        r = r[:-1]  # closed candles only
        if tf == "M15":
            m15_t = int(r[-1]["time"])
        candles[tf] = {k: [float(x[n]) for x in r] for k, n in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}
    sig = evaluate(candles, {"bid": t.bid, "ask": t.ask}, st["status"], sp, acct.balance, risk_pct=risk, min_rr=min_rr)
    return {"symbol": sym, "status": st["status"], "bid": t.bid, "ask": t.ask,
            "generated_epoch": int(time.time()), "mode": sp["account_mode"], "digits": sp["digits"],
            "signal_id": f"{sym}-{sig['action']}-{m15_t}", **sig}


if __name__ == "__main__":
    print("\nGOLD AI TRADER running. Open http://localhost:8000")
    print("Your access token is in the .env file next to this script (GT_TOKEN=...).\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
