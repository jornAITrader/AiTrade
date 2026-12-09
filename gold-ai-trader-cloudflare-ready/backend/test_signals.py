from signals import *

SPEC = dict(tick_size=0.01, tick_value=1.0, volume_min=0.01, volume_step=0.01, volume_max=100, digits=2)

def series(n, slope, noise=0.6, rng=1.0, start=100.0):
    o, h, l, c = [], [], [], []
    for i in range(n):
        cl = start + slope * i + (noise if i % 2 else -noise)
        c.append(cl); o.append(cl - slope); h.append(cl + rng); l.append(cl - rng)
    return dict(o=o, h=h, l=l, c=c)

def uptrend_pullback():
    m = series(300, 0.5)
    e20 = ema(m["c"], 20)
    m["o"][-1], m["l"][-1], m["c"][-1], m["h"][-1] = e20 - 0.3, e20 - 0.5, e20 + 0.8, e20 + 1.0
    return {"H4": series(300, 0.5), "H1": series(300, 0.5), "M15": m}

def downtrend_pullback():
    s = lambda: series(300, -0.5, start=400)
    m = s(); e20 = ema(m["c"], 20)
    m["o"][-1], m["h"][-1], m["c"][-1], m["l"][-1] = e20 + 0.3, e20 + 1.6, e20 - 0.8, e20 - 1.0
    return {"H4": s(), "H1": s(), "M15": m}

def test_buy():
    c = uptrend_pullback(); e = ema(c["M15"]["c"], 20)
    s = evaluate(c, dict(bid=e + 0.8, ask=e + 0.85), "LIVE", SPEC, 1000)
    assert s["action"] == "BUY", s
    assert s["stop_loss"] < s["entry"] < s["take_profit_1"] < s["take_profit_2"]
    assert s["risk_amount"] <= 5.0 + 1e-9  # 0.5% of 1000

def test_sell():
    c = downtrend_pullback(); e = ema(c["M15"]["c"], 20)
    s = evaluate(c, dict(bid=e - 0.8, ask=e - 0.75), "LIVE", SPEC, 1000)
    assert s["action"] == "SELL", s
    assert s["take_profit_2"] < s["take_profit_1"] < s["entry"] < s["stop_loss"]

def test_stale_blocks_signal():
    c = uptrend_pullback(); e = ema(c["M15"]["c"], 20)
    for st in ("DELAYED", "OFFLINE"):
        assert evaluate(c, dict(bid=e, ask=e + .05), st, SPEC, 1000)["action"] == "WAIT"

def test_flat_market_waits():
    f = series(300, 0.0)
    assert evaluate({"H4": f, "H1": f, "M15": f}, dict(bid=100, ask=100.05), "LIVE", SPEC, 1000)["action"] == "WAIT"

def test_conflicting_timeframes_wait():
    c = uptrend_pullback(); c["H4"] = series(300, -0.5, start=400)
    assert evaluate(c, dict(bid=1, ask=1.1), "LIVE", SPEC, 1000)["action"] == "WAIT"

def test_wide_spread_waits():
    c = uptrend_pullback(); e = ema(c["M15"]["c"], 20)
    assert evaluate(c, dict(bid=e + .8, ask=e + 2.5), "LIVE", SPEC, 1000)["action"] == "WAIT"

def test_risk_above_limit_waits():
    c = uptrend_pullback(); e = ema(c["M15"]["c"], 20)
    assert evaluate(c, dict(bid=e + .8, ask=e + .85), "LIVE", SPEC, 1000, risk_pct=2)["action"] == "WAIT"

def test_lot_rounds_down_to_step():
    lot, risk, err = size_lot(5.0, 10000, 0.5, SPEC)  # risk 50; 500 ticks*1 = 500/lot -> 0.10
    assert err is None and lot == 0.10 and abs(risk - 50) < 1e-9

def test_min_lot_over_risk_refused():
    lot, risk, err = size_lot(50.0, 100, 0.5, SPEC)   # risk 0.5; 5000/lot -> 0.0001 lot < min
    assert lot is None and "refused" in err

def test_indicator_known_values():
    assert abs(ema([float(i) for i in range(1, 301)], 20) - 290.5) < 1e-9
    assert rsi([float(i) for i in range(1, 100)]) == 100.0
