# Neisse Hop Payroll

Agent-native payroll on Solana that routes every payout through **MultiHopper** multi-hop transfers.

## What it does

1. Reads a `payroll.csv` (`recipient,amount_tokens,label`).
2. For each line: quotes the transfer (`POST /api/v1/transfers/estimate`), then creates a
   multi-hop transfer (`POST /api/v1/transfers`) with an `Idempotency-Key`.
3. Applies an **approval policy** before any transfer is created:
   - `MAX_PER_TX_USD` — hard cap per payout
   - `DRY_RUN=1` — quote only, no transfer created
   - `ALLOWLIST` — optional comma list of allowed recipients
4. Writes a receipt per payout (`receipts.jsonl`): transfer id, support bundle id,
   fee bps, recipient amount, status, timestamps.

The batch is resumable: the idempotency key is derived from
`batch_id + recipient + amount`, so re-running the same batch never double-pays.

## Why MultiHopper

Payroll is a scheduled, batched distribution of value to many recipients.
MultiHopper gives each payout its own route with configurable hops and
arrival window, so the payout schedule is enforced by the route rather than
by a cron job on the operator's server. Per-transfer fees and the
integrator share (0.25%) are surfaced in the receipt.

## Usage

```bash
export MULTIHOPPER_API_KEY=<your mh_test_ or mh_live_ key>
export MULTIHOPPER_BASE_URL=https://devnet.multihopper.com
python3 hop_payroll.py payroll.csv --dry-run
python3 hop_payroll.py payroll.csv
```

`payroll.csv`:

```csv
recipient,amount_tokens,label
3kXTtNrK7uu7AoGFzoiuSuEMc9hEaFgNnn4ZPECHk2j3,0.1,alice
```

## Verified on devnet (2026-12-30)

```
batch=batch-20261230-110819 ok=2 failed=0 skipped=0 dry_run=False
{"label":"alice","status":"quote","transfer_id":2160,"support_bundle_id":"SZDC-2160-FCD9","recipient_receives_raw":"99502487","fee_bps":50}
{"label":"bob","status":"quote","transfer_id":2161,"support_bundle_id":"SZDC-2161-4741","recipient_receives_raw":"199004975","fee_bps":50}
```

## Status

Devnet MVP: quote + create work end to end. `prepare` + client-side signing
(`keeperFundingTx`, `routeInitTxs`, `orchestratorInitTx`, `sessionInitTxs`)
is the next step — see MultiHopper's agentic integration guide.
