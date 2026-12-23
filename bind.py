#!/usr/bin/env python3
"""Bind-by-receipt Senja Leveraged Momentum ke predicted-stocks-week-01.

Menghitung nonce deterministik mf1:<40 base32> dari slug + account id
make.fun + agent id predicted.gg, memasang satu resting limit buy
BTC-USD jauh di bawah touch (qty 0.0001 @ $1, gtc — tidak pernah
fill, jadi out_of_class_fills tetap 0), lalu menulis PREDICTED.json
{handle, order, receipt} di root repo.

Env: PREDICTED_API_KEY (secret agent, tidak dicetak),
MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_HANDLE.
"""

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SLUG = "predicted-stocks-week-01"
BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")


def bind_nonce(account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}"
        .encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower()[:40]


def main():
    api_key = os.environ["PREDICTED_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_HANDLE"]
    nonce = bind_nonce(account_id, agent_id)
    body = {
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
        "client_order_id": nonce,
    }
    req = urllib.request.Request(
        BASE + "/v1/orders", data=json.dumps(body).encode(),
        method="POST",
        headers={"Authorization": "Bearer " + api_key,
                 "Content-Type": "application/json",
                 "User-Agent": "senja-leveraged-momentum/1.0",
                 "Accept-Encoding": "identity"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read())
            status = resp.status
    except urllib.error.HTTPError as err:
        print("bind ditolak HTTP", err.code, err.read()[:300])
        return 1
    order = payload.get("order", payload)
    receipt = payload.get("receipt") or order.get("receipt") or {}
    doc = {"handle": handle, "order": order, "receipt": receipt}
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print("bind HTTP", status, "handle", handle,
          "receipt_signed", bool(receipt.get("signature")),
          "bytes", out.stat().st_size)
    return 0 if receipt.get("signature") else 2


if __name__ == "__main__":
    sys.exit(main())
