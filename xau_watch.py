#!/usr/bin/env python3
"""Watcher limit SELL XAU: daftarkan ke state bot saat fill, atau batal kalau struktur rusak.

- order id 29244183073, SELL 0.058 @ 3645.0 (GTX)
- fill  -> tulis active_trades[sym] supaya bot yang pasang SL/TP + trailing
- 4h close > 3668.5 (high20) -> batalkan order (short batal)
- selesai -> hapus cron sendiri
"""
import contextlib
import json
import os
import subprocess
import sys
import time

os.chdir("/home/pi/latihan")
sys.path.insert(0, ".")
import auto_pilot_trader as A  # noqa: E402

SYM = "XAU/USDT:USDT"
OID = "29244183073"
SL = 3662.5
TP1, TP2 = 3620.0, 3590.0
INVALID_ABOVE = 3668.5
STATE = "autonomous_trader_state.json"


def log(msg):
    with open("xau_watch.log", "a") as f:
        f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))


def done():
    subprocess.run("crontab -l | grep -v xau_watch.py | crontab -", shell=True)
    log("cron dihapus, watcher selesai")


with contextlib.redirect_stdout(sys.stderr):
    t = A.BinanceFuturesTrader(is_testnet=False)
    try:
        o = t.exchange.fetch_order(OID, SYM)
    except Exception as e:
        log("fetch_order gagal: %s" % str(e)[:120])
        sys.exit(0)

st_order = o.get("status")
if st_order in ("closed", "filled"):
    px = float(o.get("average") or o.get("price") or 3645.0)
    qty = float(o.get("filled") or o.get("amount") or 0)
    st = json.load(open(STATE))
    at = st.get("active_trades") or {}
    at[SYM] = {
        "symbol": SYM, "side": "SHORT", "entry": px, "qty": qty,
        "sl": SL, "tp1": TP1, "tp2": TP2, "tp_legs": [], "tp_failed": [],
        "cluster": "XAU_MANUAL", "ts": int(time.time()),
        "risk": round(qty * (SL - px), 4), "cfg": A.CFG_TAG, "sleeve": "MANUAL",
    }
    st["active_trades"] = at
    st["active_trade"] = at[SYM]
    json.dump(st, open(STATE, "w"), indent=2)
    log("FILL %s qty=%s @ %s -> terdaftar di state (bot pasang SL %.2f / TP %.2f, %.2f)" % (SYM, qty, px, SL, TP1, TP2))
    try:
        A.TelegramNotifier().send_message(
            "🟡 <b>XAU LIMIT FILLED</b>\nSHORT %s @ %.2f qty %s\nSL %.2f · TP1 %.2f · TP2 %.2f\nRisk $%.2f · bot ambil alih manajemen." %
            (SYM.split(":")[0], px, qty, SL, TP1, TP2, qty * (SL - px)))
    except Exception:
        pass
    done()
    sys.exit(0)

if st_order in ("canceled", "expired", "rejected"):
    log("order sudah %s, watcher berhenti" % st_order)
    done()
    sys.exit(0)

# masih open: cek invalidasi struktur (4h close di atas high20)
with contextlib.redirect_stdout(sys.stderr):
    k = t.exchange.fetch_ohlcv(SYM, "4h", limit=3)
close4 = float(k[-2][4])
if close4 > INVALID_ABOVE:
    with contextlib.redirect_stdout(sys.stderr):
        t.exchange.cancel_order(OID, SYM)
    log("BATAL: 4h close %.2f > %.2f (struktur short rusak)" % (close4, INVALID_ABOVE))
    try:
        A.TelegramNotifier().send_message(
            "⚪️ <b>XAU SHORT DIBATALKAN</b>\n4h close %.2f di atas %.2f — struktur bearish rusak." % (close4, INVALID_ABOVE))
    except Exception:
        pass
    done()
    sys.exit(0)
log("masih open @ %.1f (4h close %.2f)" % (float(o.get("price") or 0), close4))
