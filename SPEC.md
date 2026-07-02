# Silverdale Cost & Claim Tracker — Frozen Spec (v1.0, July 2026)

This spec is frozen. Build to it. Do not redesign mid-build. Scope additions go to BACKLOG.md, not into sessions.

## Purpose
Single-project (Silverdale Crossing, 31 Blanc Road) cost, claim and document tracking system.
- SharePoint folder = source document store (never moved, never renamed by the system)
- Database = structured extracted data
- Dashboard = live working view
- Xero = financial truth, mirrored not duplicated

## Non-negotiable rules
1. NOTHING enters live registers without human approval. All ingested documents land in staging ("For Approval"). Agent extracts, matches, pre-fills. Human approves, edits, rejects, or reclassifies.
2. Agent never overwrites a human_verified field.
3. Audit log is append-only. Soft deletes only.
4. CCA watchdog (v2) fires from STAGING, not approval. Payment claim deadlines cannot wait behind review backlog. Watchdog alerts only, never commits.
5. The system tracks status; it is never the contractual instrument. Dashboard "approve" is not NZS 3910 certification and not a CCA payment schedule.
6. No files at SharePoint root level — auto-flag to staging as violation.

## MVP scope (this build)
Six tables: parties, cost_items, invoices, documents, staging_items, audit_log.
- Daily SharePoint delta scan → staging
- Invoice extraction (Claude API) + Xero three-way match → pre-filled staging rows
- Batch approval screen (table layout, approve/edit/reject/reclassify)
- One dashboard view: budget vs invoiced vs paid per cost line
- Non-invoice documents staged as "unclassified, link manually" — classification of other types is v2

## Explicitly deferred (v2+, in order)
1. Consents module: consents, consent_conditions, rfis, statutory clock tracker (RC 20 WD, stops on s92)
2. CCA watchdog: payment_claims, payment_schedules, NZ working-day engine (incl. Auckland Anniversary), alerts at claim received / 5 WD before deadline / deadline day. Must be live and dummy-tested BEFORE construction procurement.
3. Variations + claim_line_items link table (variation approved vs claimed-to-date reconciliation)
4. Full document classification (correspondence, reports, evidence, producer statements)
5. Digest email (7am NZT): new docs, staging count + oldest age + unapproved $ total, watchdog section on top, escalations (staged item >3 WD bold; staged payment claim >1 WD = standalone email; queue >15 changes subject line)
6. Dashboard banners: "figures exclude N unapproved invoices totalling $X" on any register with pending staged items
7. Milestones, phases matrix (phase is a tag, not a folder; documents can touch two phases)
8. Reports: monthly WFT-format export (xlsx+pdf), CCA register, aged outstanding, budget vs actual vs forecast
9. Second approver support

## Key design decisions already made (do not reopen)
- Fresh SharePoint folder, shallow structure, /99 Inbox as sanctioned dumping ground
- Historic invoice import: Xero-first matching, clean 3-way match auto-commits (settled transactions only), misses to bulk review, watchdog suppressed for pre-go-live dates, reconcile totals vs Xero before go-live
- Backfill floor before dashboard is "truthful": contract value, variation register, claims to date (manual entry), then invoices (automated)
- Feasibility models stay in Excel; link workbook as document, extract headline numbers only
- Alert discipline: watchdog + claim escalation are the only urgent alerts; everything else informational; never add an alert type without removing one

## Stack
Python 3.11+, FastAPI, SQLAlchemy (SQLite local dev → Postgres Azure Flexible Server in prod), vanilla JS frontend served static, MS Graph API (delta queries) via MSAL, Xero API (OAuth2), Anthropic API for extraction, Azure Functions timer for the daily agent in prod (local: cron / manual run_daily.py).

## Timeline context
RC lodgement ~5–6 weeks from early July 2026. Target: cost engine live by lodgement + 2 weeks (consultant invoice wave), consents module before first s92 RFI. Build in ~5 Claude Code sessions: (1) schema + Xero sync, (2) SharePoint delta scan + staging, (3) invoice extraction, (4) approval screen, (5) dashboard view. Every session ends with a test against real Silverdale files, not with more code.
