# Architecture

A funding-operations SaaS: customers connect a **restricted** exchange API key,
and the platform lends their balance on the peer-to-peer funding market on
their behalf. Funds never leave the customer's own exchange account.

This document describes the architecture and the reasoning behind it. It does
not publish production policy values — see [What is intentionally not
here](#what-is-intentionally-not-here).

---

## 1. The problem being solved

On a peer-to-peer funding market, a lender places offers ("lend 1,000 USD at
4.5% for 30 days"). The exchange matches those offers against borrowers.

Doing this by hand has three problems:

| Problem | Consequence |
|---|---|
| Offers expire and nobody re-places them | Capital sits idle for hours or days |
| Rates move constantly | A rate that was fine yesterday is below market today |
| No record of why a decision was made | Impossible to improve, impossible to audit |

The platform is the answering machine for the first two and the flight
recorder for the third.

## 2. Three layers

```
┌──────────────────────────────────────────────────────────────┐
│  Web application (Next.js)                                    │
│  sign-up · key binding · deposit address · dashboard · billing │
└───────────────────────────┬──────────────────────────────────┘
                            │ Postgres (per-tenant scoping)
┌───────────────────────────┴──────────────────────────────────┐
│  Workers (Node)                                               │
│  deposit scan · position sync · settlement · supervisor        │
└───────────────────────────┬──────────────────────────────────┘
                            │ subprocess per tenant
┌───────────────────────────┴──────────────────────────────────┐
│  Funding engine (Python, one process per tenant)               │
│  market read → policy → risk gate → decision → order plan      │
└───────────────────────────┬──────────────────────────────────┘
                            │ authenticated, write-scoped key
┌───────────────────────────┴──────────────────────────────────┐
│  Exchange (customer's own account)                            │
└──────────────────────────────────────────────────────────────┘
```

**Why a separate process per tenant rather than a thread or a task?**

Because a strategy bug in one tenant must not be able to corrupt another
tenant's state. Process isolation is a crude tool that happens to be the right
one: a crash, a leaked global, a runaway loop — all contained. It also makes
the blast radius of a deploy a single tenant, which matters when real money is
involved.

**Why Python for the engine and TypeScript for the app?**

The app is I/O-bound CRUD work where the ecosystem is mature in TypeScript.
The engine is arithmetic-heavy decision logic where the data libraries and the
ability to reason about numerics live in Python. The seam between them is the
database, not a function call — which also means the engine can be tested
without a web server, and the app can be tested without an engine.

## 3. The decision pipeline

Every cycle runs the same path. Nothing skips a stage.

```
market snapshot (frozen)
        │
        ▼
   policy lookup            ← loaded from config, not hardcoded
        │
        ▼
   risk gate                ← fail-closed; can veto
        │
        ├── veto → record reason, do nothing
        │
        ▼
   order plan               ← still a proposal, not an order
        │
        ▼
   execution                ← (private; not in this repository)
        │
        ▼
   decision record          ← replayable
```

`strategy_interface.py` in this repository is a runnable version of the first
five stages with a placeholder policy. Run it with `python strategy_interface.py`.

### Why the snapshot is frozen

A decision must be reproducible from the state it was made on. If the snapshot
can mutate mid-decision, replay becomes theatre: you can no longer answer
"would the same inputs produce the same order?"

### Why policy is data, not code

Rate floors, exposure ceilings and split sizes change with market conditions.
If they live in code, every change is a deploy and every deploy is a risk. If
they live in config, a change is a diff you can review and a value you can
replay against. This is also what makes the separation in this repository
possible: the architecture can be published because the policy is elsewhere.

### Why the gate fails closed

If a check cannot be evaluated — missing balance, unavailable market data,
unparseable response — the answer is **no**. A gate that fails open is worse
than no gate, because it looks like protection while providing none. This rule
was worth the cost: it means a data outage stops trading instead of trading on
stale assumptions.

## 4. Security boundaries

The design assumption is that the platform is a **custodian of permissions, not
of funds**.

| Boundary | Implementation |
|---|---|
| Funds stay put | Withdrawal permission is never requested and never granted |
| Keys are restricted | Keys are validated against required permissions before binding; a key with withdrawal rights is rejected |
| Keys are encrypted at rest | Per-tenant encryption; plaintext keys never leave the process that needs them |
| Tenants cannot see each other | Every query is scoped by tenant at the data layer, not only in the UI |
| The platform cannot take money out | Enforced by the exchange's own permission model, not by our promise |

The last row is the important one. A platform that *promises* not to withdraw
is asking for trust. A platform that *cannot* withdraw because the key does not
have the permission is a different category of claim.

## 5. Money that arrives: deposit attribution

Crypto deposits have no memo, no reference and no customer name. Attribution
therefore has to be constructed:

1. Each tenant is assigned a unique on-chain deposit address.
2. A background scanner watches those addresses.
3. An incoming transfer is matched to the tenant by address, then credited
   once — with an idempotency key so a replayed scan cannot double-credit.
4. Amounts are matched exactly; an unmatched transfer stays unmatched and
   visible rather than being guessed into someone's balance.

The hard part is not detecting the transfer. It is *not* crediting it twice,
and *not* silently dropping it. Both failure modes cost real money and both are
silent, which is why this path is written as a single state machine with one
writer.

## 6. Engineering decisions worth explaining

**Single state machine per execution path.** Order submission has one writer.
Not because concurrency is hard, but because duplicate order submission is
silent, expensive and hard to reverse. Where two code paths could both write,
the fix was to remove one of them rather than to add a lock.

**Crash-safe state.** Orders are persisted before submission with a client-side
idempotency identifier, so a crash between "sent" and "recorded" is recoverable
by reconciliation instead of by hoping.

**Reconciliation against the exchange, not against our own records.** When our
records and the exchange disagree, the exchange wins. Our database is a cache
of the truth with better queries.

**Read-only dashboards.** The operations dashboard never issues a write. This is
enforced by using read-scoped credentials for it, not by discipline.

## 7. What is intentionally not here

This repository is a sanitised demonstration bundle. It deliberately omits:

| Omitted | Why |
|---|---|
| Production policy values (rate floors, exposure ceilings, split sizes, duration rules) | These are the product's edge |
| Execution path (order submission, cancellation, reconciliation) | Publishing a money-moving path invites copy-and-run misuse |
| Deposit scanner and key-binding crypto | Real key material and real chains |
| Customer data, real balances, real addresses, tenant identifiers | Privacy, and cross-referencing risk |
| Infrastructure details (hosts, paths, ports) | Not useful to a reader, useful to an attacker |

What remains is the part that is actually interesting to review: the shape of
the system, the reasoning behind it, the risk model, and a runnable strategy
interface that shows the decision pipeline without the numbers.

## 8. Known limitations

Honest architecture documents list what does not work yet.

- **Cross-exchange support is absent.** The model assumes one venue. Rate
  comparison across venues would change the sizing logic, not just the client.
- **The exposure ceiling is static.** A dynamic ceiling (volatility-aware or
  utilisation-aware) is designed but not implemented.
- **Attribution is address-based.** A customer sending from a contract account
  that generates fresh addresses breaks the mapping and requires manual review.
- **The dashboard is read-only by design**, which means operational actions
  require a separate authenticated path — more friction, deliberately.
