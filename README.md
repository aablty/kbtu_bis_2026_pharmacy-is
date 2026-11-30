# PillPoint — Pharmacy Information System

**Lecture group:** Monday, 16:00–19:00 · **Team:** 3 (Pharmacy IS) · **Project:** PillPoint

## Team

| Student ID | GitHub | Contribution |
| ---------- | ------ | ------------ |
| 24B031944  | [aablty](https://github.com/aablty) | Application & Development — catalog browsing, global search (medicines/orders/prescriptions), sign-up/profile UI |
| 23B031930  | [Husein-N ](https://github.com/Husein-N) | Data & Database — schema/migrations, CSV export (medicines, orders by date range), DB indexes on `orders.status` / `medicines.category_id` |
| 24B031830  | [NurdauletKalm](https://github.com/NurdauletKalm) | Architecture & Security — RBAC, auth/OTP flow, rate limiting on login and OTP endpoints |
| 24B031979  | [dauletRy](https://github.com/dauletRy) | Systems Analysis & Requirements — order lifecycle, cancel/refund flow and acceptance criteria |
| 24B031596  | [Bakdaulet01A](https://github.com/Bakdaulet01A) | Analytics & Integration — email + WhatsApp (WAHA) low-stock/expiry notifications, notification preferences |

## What the system does

PillPoint is a web pharmacy management system with two sides in one codebase:

- **Customer storefront** — browse/search the medicine catalog, upload a prescription, place and track an order, pay, and get notified when it's ready.
- **Pharmacy back office** — pharmacists review prescriptions and fulfill orders; cashiers ring up in-store sales; admins manage stock, categories, suppliers, user accounts, and export reports to CSV.

Security: email OTP verification, Google sign-in, role-based access control, and rate-limited login/OTP endpoints. Low-stock and expiring-batch alerts go out by email and WhatsApp (via WAHA) to staff.

## Status of the 4 demo components

| Component | Status | Notes |
| --------- | ------ | ----- |
| **5+ functions**   | Works  | Auth/OTP, catalog & stock management, orders & prescriptions, global search, CSV export, rate limiting, order cancel/refund, WhatsApp + email notifications, admin user management. |
| **Multi-language** | Works  | Russian/English UI via `client/src/shared/config/locales/{ru,en}/common.json`, switchable from the header.                                                                          |
| **Search**         | Works  | Single header search bar across medicines, orders and prescriptions (`server/src/routers/search.py`, `client/src/features/global-search`).                                          |
| **Admin panel**    | Works  | `client/src/pages/admin` — medicines, orders/CSV export, and user management tabs.                                                                                                  |

## How to run

**Tools needed:** [uv](https://docs.astral.sh/uv/) (Python 3.14), [bun](https://bun.sh/), a PostgreSQL database.

```powershell
# backend
cd server
uv sync
cp .env.example .env   # fill in DATABASE_URL and the other settings
uv run alembic upgrade head
uv run python -m scripts.upload_seed     # demo accounts, suppliers, categories, medicines (seed/*.csv)
uv run python run_dev.py                 # http://localhost:8000
```

```powershell
# frontend
cd client
bun install
cp .env.example .env
bun run dev                              # http://localhost:5173
```

**Project layout**

- `server/`: backend (FastAPI + async SQLAlchemy + Alembic, see `server/README.md`)
- `client/`: frontend (React + Vite + TypeScript, Feature-Sliced Design).
- `seed/`: demo data as CSV (suppliers, categories, medicines, users), loaded by `server/scripts/upload_seed.py`; each side has its own `.env.example`.

**Demo accounts**

| Role       | Email                      | Password    |
| ---------- | -------------------------- | ----------- |
| Customer   | `customer@pillpoint.com`   | `PPcust1!`  |
| Admin      | `admin@pillpoint.com`      | `PPadmin!`  |
| Pharmacist | `pharmacist@pillpoint.com` | `PPpharm1!` |
| Cashier    | `cashier@pillpoint.com`    | `PPcash1!`  |

## Documentation

- [Aim and objectives](docs/aim-objectives.md)
- [Competitor analysis](docs/competitor-analysis.md)
- [SWOT](docs/swot.md)
- [Use-case diagram](docs/use-case-diagram.md) ([image](docs/diagrams/use-case.svg))
- [ER diagram](docs/erd.md) ([image](docs/diagrams/erd.svg))
- [AI usage](AI_USAGE.md)
