#!/usr/bin/env python3
"""Neisse Hop Payroll - batched Solana payouts routed through MultiHopper."""
import argparse, csv, json, os, sys, time, urllib.request, urllib.error, hashlib

BASE = os.environ.get("MULTIHOPPER_BASE_URL", "https://devnet.multihopper.com")
KEY = os.environ.get("MULTIHOPPER_API_KEY", "")
SOL_MINT = "So11111111111111111111111111111111111111112"
SOL_DECIMALS = 9
MAX_PER_TX_USD = float(os.environ.get("MAX_PER_TX_USD", "50"))
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
ALLOWLIST = {a.strip() for a in os.environ.get("ALLOWLIST", "").split(",") if a.strip()}


def api(path, body=None, idem=None, method=None):
    headers = {"x-api-key": KEY, "Content-Type": "application/json", "User-Agent": "neisse-hop-payroll/1.0"}
    if idem:
        headers["Idempotency-Key"] = idem
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="ignore")[:400]
        raise RuntimeError(f"{e.code} {path}: {detail}")


def load_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not row.get("recipient"):
                continue
            yield row


def idem_key(batch, row):
    raw = f"{batch}|{row['recipient']}|{row['amount_tokens']}".encode()
    return "nhp-" + hashlib.sha256(raw).hexdigest()[:32]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--batch", default=time.strftime("batch-%Y%m%d-%H%M%S"))
    ap.add_argument("--source", default=os.environ.get("SOURCE_WALLET", ""))
    ap.add_argument("--hops", type=int, default=7)
    ap.add_argument("--arrival", type=int, default=300)
    ap.add_argument("--receipts", default="receipts.jsonl")
    args = ap.parse_args()

    if not KEY:
        sys.exit("MULTIHOPPER_API_KEY not set")
    if not args.source:
        sys.exit("--source wallet or SOURCE_WALLET required")

    out = open(args.receipts, "a", encoding="utf-8")
    ok = failed = skipped = 0

    for row in load_rows(args.csv_path):
        amount = float(row["amount_tokens"])
        raw = str(int(round(amount * 10 ** SOL_DECIMALS)))
        rec = {"batch": args.batch, "label": row.get("label"), "recipient": row["recipient"],
               "amount_tokens": amount, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

        if ALLOWLIST and row["recipient"] not in ALLOWLIST:
            rec.update(status="skipped", reason="not in ALLOWLIST")
            out.write(json.dumps(rec) + "\n"); skipped += 1; continue

        try:
            est = api("/api/v1/transfers/estimate", {
                "tokenMint": SOL_MINT, "amountRaw": raw, "tokenDecimals": SOL_DECIMALS, "hops": args.hops})
            usd = float(est.get("usdEquivalent") or 0)
            rec.update(estimate_tier=est.get("tier"), usd_equivalent=usd,
                       fee_lamports=est.get("totalFlatFeeLamports"))
            if usd > MAX_PER_TX_USD:
                rec.update(status="blocked", reason=f"exceeds MAX_PER_TX_USD ({MAX_PER_TX_USD})")
                out.write(json.dumps(rec) + "\n"); failed += 1; continue

            if DRY_RUN:
                rec.update(status="dry_run")
                out.write(json.dumps(rec) + "\n"); ok += 1; continue

            tr = api("/api/v1/transfers", {
                "tokenMint": SOL_MINT, "amountRaw": raw, "amountTokens": str(amount),
                "tokenDecimals": SOL_DECIMALS, "tokenSymbol": "SOL",
                "sourceOwner": args.source, "recipientWallet": row["recipient"],
                "hops": args.hops, "arrivalSeconds": args.arrival,
                "externalId": f"{args.batch}-{row.get('label','x')}".replace(":","-")},
                idem=idem_key(args.batch, row))
            rec.update(status=tr.get("status"), transfer_id=tr.get("id"),
                       support_bundle_id=tr.get("supportBundleId"),
                       recipient_receives_raw=tr.get("recipientReceivesRaw"),
                       fee_bps=tr.get("percentFeeBps"))
            ok += 1
        except Exception as e:
            rec.update(status="error", error=str(e)[:300]); failed += 1

        out.write(json.dumps(rec) + "\n"); out.flush()
        print(json.dumps(rec))

    out.close()
    print(f"batch={args.batch} ok={ok} failed={failed} skipped={skipped} dry_run={DRY_RUN}")


if __name__ == "__main__":
    main()
