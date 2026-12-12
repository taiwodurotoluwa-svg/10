# Project `10` — OAU Bulk Buy Platform (GDG OAU Builders Jam 2026)

> **Event:** GDG OAU Builders Jam Hackathon (`build.gdgoau.com`) · Deadline: **Tue, Dec 15, 2026 @ 11:59 PM WAT**  
> **Product Name:** *TBD by Peace (`@Peaceyy28`) in [`DESIGN.md`](./DESIGN.md)*

A **two-sided OAU campus bulk-buying marketplace** (**Supply Pools** + **Demand Pools**) powered by an **AI Auto-Sorter** and **Novac Payment API Escrow** — helping OAU students save **20–35%** on bulk food, lab gear, textbooks, gas, and exam-break transport with zero trust risk.

---

## Start Here (Read in Order)
1. [`PROJECT_PLAN.md`](./PROJECT_PLAN.md) — Hardened product plan & scope lock
2. [`AGENTS.md`](./AGENTS.md) — Team rules, folder boundaries, fintech invariants & git workflow
3. [`docs/shared/01-architecture.md`](./docs/shared/01-architecture.md) — 8-table Postgres schema, state machines & `PaymentDomainPort`
4. [`docs/shared/02-api-contracts.md`](./docs/shared/02-api-contracts.md) — Single-source-of-truth REST API & JSON payloads
5. Your Playbook:
   - **Peace (`@Peaceyy28`):** [`DESIGN.md`](./DESIGN.md) & [`docs/peace/README.md`](./docs/peace/README.md)
   - **Taiwo / DuroT (`@taiwodurotoluwa-svg`):** [`docs/duro/README.md`](./docs/duro/README.md)
   - **Goodness (`@Goodyness-dev`):** [`docs/goodness/README.md`](./docs/goodness/README.md)

## Repository Layout
```text
10/
├── frontend/               # Part 1 — Peace (Vite + React, mock-first)
├── backend/                # Part 2 — Taiwo (Python FastAPI + Postgres + AI Sorter)
├── payments/               # Part 3 — Goodness (Novac httpx client + APIRouter + pytest)
│   └── contracts.py        # Frozen Pydantic DTOs & PaymentDomainPort Protocol
├── fixtures/               # Static OAU JSON fixtures matching API contract
├── docs/
│   ├── shared/             # Frozen architecture & API contracts
│   ├── peace/              # Peace's frontend + UI/UX + demo playbook
│   ├── duro/               # Taiwo's backend + DB + AI playbook
│   ├── goodness/           # Goodness's Novac integration playbook
│   └── requests.md         # Cross-developer contract requests & parking lot
├── AGENTS.md
├── DESIGN.md
├── PROJECT_PLAN.md
└── .env.example
```
