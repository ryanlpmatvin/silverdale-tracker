# Silverdale Cost & Claim Tracker

MVP per SPEC.md. Read SPEC.md before changing anything. It is frozen.

## Run it tonight (no Azure, no Xero needed)

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...          # only key needed for local mode
python seed.py                                # project + RC consultants + budget lines
python -m ingestion.run_daily --local-dir ./test_files   # drop real Silverdale invoice PDFs in test_files/
uvicorn app.main:app --reload                 # dashboard at http://localhost:8000
```

Local mode processes a folder on disk instead of SharePoint. Same pipeline,
same staging, same approval flow. This is how you shake it down before any
tenant admin work.

## Session test rule

Every Claude Code session ends with running the pipeline against real files
and approving at least one item through the UI. A session that produces
untested code failed.

## Going to SharePoint (session 2 prerequisite)

Needs an Entra ID app registration. If IT gates this, request it now, it is
the one lead time you don't control.

1. Entra admin centre > App registrations > New. Name: silverdale-tracker.
2. API permissions > Microsoft Graph > Application permissions >
   `Sites.Selected` (preferred, least privilege) or `Files.Read.All`.
   Grant admin consent.
3. If Sites.Selected: grant the app read access to the project site via the
   Graph `sites/{id}/permissions` endpoint (admin does this once).
4. Certificates & secrets > new client secret. Store in env, later Key Vault.
5. Find IDs:
   - Site: `GET https://graph.microsoft.com/v1.0/sites/{tenant}.sharepoint.com:/sites/{sitename}`
   - Drive: `GET .../sites/{site-id}/drives`
6. Fill the AZURE_* and SHAREPOINT_* vars in `.env`.

## Going to Xero (session 1 or 2)

1. developer.xero.com > New app > Web app. Scopes: `accounting.transactions.read`,
   `accounting.contacts.read`. Read-only, deliberately.
2. MVP uses a static access token env var to prove matching works. Before
   go-live, replace with the refresh-token flow (tokens live 30 minutes),
   store refresh token encrypted. This is a known TODO, not an oversight.

## Environment

Copy `.env.example` to `.env`. SQLite by default (`tracker.db`), move to
Postgres by pointing DATABASE layer at Azure Flexible Server when deploying.

## Production shape (later, not now)

Azure Functions timer (6am NZT) runs `ingestion/run_daily.py`, App Service
hosts the FastAPI app, Postgres Flexible Server, secrets in Key Vault,
Entra ID login in front of the dashboard. ~$50-80 NZD/month. Do not deploy
until the local pipeline has survived two weeks of real invoices.

## What is deliberately absent (see SPEC.md deferred list)

Consents module, CCA watchdog, variations, digest email, classification of
non-invoice types, auth. Adding any of these before the invoice loop is
proven daily-use is scope creep. The backlog order in SPEC.md is the order.
