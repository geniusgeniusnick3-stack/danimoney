# Danimoney — Funding Operations Platform (Showcase)

[![tests](https://github.com/geniusgeniusnick3-stack/danimoney/actions/workflows/tests.yml/badge.svg)](https://github.com/geniusgeniusnick3-stack/danimoney/actions/workflows/tests.yml)

> **中文說明 →** [README.zh-TW.md](README.zh-TW.md)
>
> **Live demo →** [geniusgeniusnick3-stack.github.io/danimoney](https://geniusgeniusnick3-stack.github.io/danimoney/)

Architecture and code showcase for a **non-custodial** funding-operations SaaS:
customers connect a restricted exchange API key, and the platform lends their
balance on the peer-to-peer funding market on their behalf. Funds never leave
the customer's own exchange account.

> **This repository is a sanitised demonstration bundle.** Every number here is
> synthetic. There is no live account, no exchange connection, and no live
> performance claim.

## What you can look at

| Path | What it shows |
|---|---|
| **[Live demo](https://geniusgeniusnick3-stack.github.io/danimoney/)** | The dashboard running in the browser, on synthetic data — no install |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | System design, security model, and the reasoning behind each decision |
| [`strategy_interface.py`](strategy_interface.py) | **Runnable.** The decision pipeline: market snapshot → policy → risk gate → order plan → replayable record |
| [`app/`](app/) | UI source excerpt: layout shell, i18n dashboard dictionary, sign-in flow, design system |
| [`index.html`](index.html) | The operations dashboard itself, running on synthetic data |
| [`PRODUCT.md`](PRODUCT.md) | Product scope and safety constraints |

Try the strategy interface — it runs on the standard library alone:

```bash
python3 strategy_interface.py
```

It prints four market scenarios (normal, wallet nearly lent, market below the
policy floor, no balance) and a cooldown demonstration, then a replay summary.
Every decision records *why*, including the ones that did nothing.

## The short version of the architecture

```
Web app (Next.js)  →  workers (Node)  →  funding engine (Python, one process per tenant)  →  exchange
```

Three ideas carry most of the design:

1. **Funds stay in the customer's account.** Withdrawal permission is never
   requested, so the platform *cannot* move money out — enforced by the
   exchange's permission model rather than by promise.
2. **Policy is injected, not hardcoded in the logic.** The strategy receives a
   policy object; this repository ships `ExamplePolicy`, whose every value is an
   obvious placeholder. The production build constructs the same object from a
   private config file — which is why the architecture can be published while the
   numbers stay private, and why a decision can be replayed against the exact
   policy that produced it. (The config loader itself is not part of this bundle.)
3. **The risk gate fails closed.** If a check cannot be evaluated, the answer
   is no. A gate that fails open looks like protection while providing none.

`ARCHITECTURE.md` covers the rest, including the parts that do not work yet.

## Data and safety boundaries

This showcase intentionally does **not** include:

- Exchange API credentials, key-binding crypto, or authenticated clients
- Order submission, cancellation, reconciliation, or any write path
- Production policy values: rate floors, exposure ceilings, split sizes,
  duration rules, allocation rules
- Customer data, real balances, real on-chain addresses, tenant identifiers
- Infrastructure details: hosts, paths, ports, deployment configuration
- Live performance claims

All history records use synthetic identifiers such as `DEMO-000001` and
`DEMO-EARN-000001`.

## Run the dashboard locally

```bash
python3 -m http.server 8766 --bind 127.0.0.1
```

Then open `http://127.0.0.1:8766/index.html`.

## Tests

The decision pipeline ships with tests, because the claims above are mechanical:

```bash
python3 -m pytest -q      # pytest is the only development dependency
```

36 tests cover every branch (place / hold / veto), the fail-closed paths
(unreadable values, non-finite `NaN`/`inf` at both the entry point and the risk
gate), order sizing and splitting, the replay summary, and the boundaries this
repository claims: standard library only, no network or exchange client, no
production policy values.

CI runs the same suite on Python 3.11, 3.12 and 3.13 (`.github/workflows/tests.yml`).

## Stack

| Layer | Technology |
|---|---|
| Web application | Next.js (App Router), React, TypeScript |
| Data | PostgreSQL, Drizzle ORM |
| Workers | Node.js (TypeScript), one supervisor per tenant |
| Funding engine | Python 3.11+, standard library + exchange REST |
| Dashboard | Self-contained HTML/CSS/JS on synthetic JSON |

## Known limitations

An honest architecture document lists what does not work yet:

- **Single venue only.** Rate comparison across exchanges would change the sizing
  logic, not just the client.
- **The exposure ceiling is static.** A dynamic ceiling (volatility-aware or
  utilisation-aware) is designed but not implemented.
- **Deposit attribution is address-based.** A customer sending from a contract
  account that generates fresh addresses breaks the mapping and needs manual review.
- **The dashboard is read-only by design**, so operational actions need a separate
  authenticated path — more friction, deliberately.

## About `app/`

`app/` is a **source excerpt, not a runnable application**. It contains the files
that carry the design decisions: the layout shell, the i18n dictionary, the sign-in
page and the design system. The data layer, auth backend, API routes and tests are
not included, so `next build` will not succeed here. Treat it as reading material.

## Repository structure

```text
ARCHITECTURE.md               System design and engineering decisions
strategy_interface.py         Runnable decision-pipeline demonstration
tests/                        pytest suite for the decision pipeline
PRODUCT.md                    Product scope and safety constraints
index.html                    Operations dashboard UI
app/                          UI source excerpt (Next.js)
data/                         Synthetic demonstration data
```
