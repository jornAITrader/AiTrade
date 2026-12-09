"""Deterministic signal engine. Pure Python, no MT5 needed, so it can be unit-tested.
Uses CLOSED candles only. Output is BUY / SELL / WAIT with reasons. Never a prediction."""
import math


def ema(v, n):
    k, e = 2 / (n + 1), sum(v[:n]) / n
    for x in v[n:]:
        e = x * k + e * (1 - k)
    return e


def rsi(c, n=14):
    g = [max(c[i] - c[i - 1], 0) for i in range(1, len(c))]
    l = [max(c[i - 1] - c[i], 0) for i in range(1, len(c))]
    ag, al = sum(g[:n]) / n, sum(l[:n]) / n
    for i in range(n, len(g)):
        ag, al = (ag * (n - 1) + g[i]) / n, (al * (n - 1) + l[i]) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def atr(h, l, c, n=14):
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    a = sum(tr[:n]) / n
    for x in tr[n:]:
        a = (a * (n - 1) + x) / n
    return a


def bias(c):
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    if e20 > e50 > e200 and c[-1] > e50:
        return "BULLISH"
    if e20 < e50 < e200 and c[-1] < e50:
        return "BEARISH"
    return "UNCLEAR"


def size_lot(dist, balance, risk_pct, spec):
    """Lot from the broker's own tick size/value. Returns (lot, risk_amount, error)."""
    per_lot = dist / spec["tick_size"] * spec["tick_value"]
    raw = balance * risk_pct / 100 / per_lot
    step = spec["volume_step"]
    lot = math.floor(raw / step + 1e-9) * step
    lot = round(lot, 8)
    lot = min(lot, spec["volume_max"])
    if lot < spec["volume_min"]:
        return None, None, (f"Min lot {spec['volume_min']} would risk more than {risk_pct}% "
                            f"(needs {raw:.4f} lot). Trade refused.")
    return lot, lot * per_lot, None


def wait(reasons, **extra):
    return {"action": "WAIT", "reasons": reasons, **extra}


def evaluate(c, tick, status, spec, balance, risk_pct=0.5, min_rr=2.0,
             max_risk_pct=1.0, max_spread_frac=0.15, valid_minutes=15):
    """c = {"H4":{o,h,l,c}, "H1":{...}, "M15":{...}} closed candles, oldest first."""
    if status != "LIVE":
        return wait([f"Data status is {status}. New signals are disabled."])
    if risk_pct > max_risk_pct:
        return wait([f"Risk {risk_pct}% is above the {max_risk_pct}% limit."])
    for tf in ("H4", "H1", "M15"):
        if len(c[tf]["c"]) < 210:
            return wait([f"Not enough {tf} candles (need 210+)."])
    b4, b1 = bias(c["H4"]["c"]), bias(c["H1"]["c"])
    if b4 != b1 or b4 == "UNCLEAR":
        return wait([f"No clear aligned trend (H4 {b4}, H1 {b1})."], h4=b4, h1=b1)
    buy = b4 == "BULLISH"
    m = c["M15"]
    o, h, l, cl = m["o"][-1], m["h"][-1], m["l"][-1], m["c"][-1]
    e20, e50 = ema(m["c"], 20), ema(m["c"], 50)
    a, r = atr(m["h"], m["l"], m["c"]), rsi(m["c"])
    rng = (h - l) or 1e-9
    if buy:
        ok = l <= e20 and cl > e20 and cl > o and cl > e50
        wick = (min(o, cl) - l) / rng
    else:
        ok = h >= e20 and cl < e20 and cl < o and cl < e50
        wick = (h - max(o, cl)) / rng
    if not ok:
        return wait(["Trend is aligned but no M15 pullback-and-rejection candle yet."], h4=b4, h1=b1)
    if (buy and r >= 70) or (not buy and r <= 30):
        return wait([f"M15 RSI {r:.0f} is stretched against the setup."], h4=b4, h1=b1)
    entry = tick["ask"] if buy else tick["bid"]
    sl = min(m["l"][-10:]) - 0.2 * a if buy else max(m["h"][-10:]) + 0.2 * a
    dist = abs(entry - sl)
    if not (0.8 * a <= dist <= 3 * a):
        return wait([f"Stop distance {dist:.2f} is outside 0.8-3x ATR ({a:.2f}). Setup quality too low."])
    spread = tick["ask"] - tick["bid"]
    if spread > max_spread_frac * dist:
        return wait([f"Spread {spread:.2f} is too large for this stop distance."])
    sgn = 1 if buy else -1
    tp1, tp2 = entry + sgn * min_rr * dist, entry + sgn * (min_rr + 1) * dist
    lot, risk_amt, err = size_lot(dist, balance, risk_pct, spec)
    if err:
        return wait([err])
    d = spec["digits"]
    score, why = 30, ["H4 and H1 trend aligned (+30)"]
    if (e20 > e50) == buy:
        score += 10; why.append("M15 EMA20/EMA50 agree (+10)")
    pts = 20 if wick >= 0.4 else 12
    score += pts; why.append(f"Rejection candle, wick {wick:.0%} of range (+{pts})")
    pts = 15 if 40 <= r <= 60 else 8
    score += pts; why.append(f"RSI {r:.0f} (+{pts})")
    score += 10; why.append(f"R:R 1:{min_rr:g} planned (+10)")
    pts = 10 if spread <= 0.05 * dist else 5
    score += pts; why.append(f"Spread {spread:.2f} (+{pts})")
    return {
        "action": "BUY" if buy else "SELL", "order_type": "MARKET",
        "entry": round(entry, d), "stop_loss": round(sl, d),
        "take_profit_1": round(tp1, d), "take_profit_2": round(tp2, d),
        "rr_tp1": min_rr, "volume": lot, "risk_amount": round(risk_amt, 2),
        "risk_pct": risk_pct, "h4": b4, "h1": b1, "atr_m15": round(a, 2), "rsi_m15": round(r, 1),
        "setup_score": score, "score_note": "Heuristic setup quality, NOT a win probability.",
        "score_reasons": why, "valid_minutes": valid_minutes,
        "invalidated_if": ["An M15 candle closes beyond the Stop Loss level",
                           "Price runs more than half the stop distance away from Entry before you enter",
                           f"More than {valid_minutes} minutes have passed"],
        "limits": "TPs are fixed R multiples, not chart structure targets. Check news before entering.",
    }
