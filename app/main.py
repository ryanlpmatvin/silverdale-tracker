"""Silverdale Cost & Claim Tracker API.

Run: uvicorn app.main:app --reload
Frontend served at http://localhost:8000/
"""
import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.db import get_conn, init_db, audit, rows_to_dicts

app = FastAPI(title="Silverdale Cost & Claim Tracker")
init_db()

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

# ---------- Models ----------

class ApprovePayload(BaseModel):
    actor: str = "ryan"
    # Reviewer's final (possibly edited) fields. What's approved is what's displayed.
    fields: dict
    party_id: int | None = None
    cost_item_id: int | None = None
    note: str | None = None


class RejectPayload(BaseModel):
    actor: str = "ryan"
    reason: str


class CostItemPayload(BaseModel):
    party_id: int | None = None
    code: str | None = None
    description: str
    phase: str = "resource_consent"
    budget_amount: float = 0
    notes: str | None = None


class PartyPayload(BaseModel):
    name: str
    party_type: str = "consultant"
    xero_contact_id: str | None = None


# ---------- Staging / approval ----------

@app.get("/api/staging")
def list_staging(status: str = "pending"):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT s.*, d.filename, d.sharepoint_path, p.name AS suggested_party_name "
            "FROM staging_items s JOIN documents d ON d.id = s.document_id "
            "LEFT JOIN parties p ON p.id = s.suggested_party_id "
            "WHERE s.status = ? ORDER BY s.created_at", (status,)).fetchall()
        out = rows_to_dicts(rows)
        for r in out:
            r["extracted_fields"] = json.loads(r["extracted_fields"] or "{}")
            r["flags"] = json.loads(r["flags"] or "[]")
        return out


@app.post("/api/staging/{item_id}/approve")
def approve_staging(item_id: int, payload: ApprovePayload):
    """Commit to live registers exactly as displayed, including reviewer edits."""
    with get_conn() as conn:
        item = conn.execute("SELECT * FROM staging_items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Staging item not found")
        if item["status"] != "pending":
            raise HTTPException(409, "Already resolved")

        f = payload.fields
        invoice_id = None
        if item["suggested_type"] == "invoice":
            if not f.get("invoice_number") or f.get("total") is None:
                raise HTTPException(422, "Invoice number and total are required to approve")
            try:
                cur = conn.execute(
                    "INSERT INTO invoices (project_id, party_id, cost_item_id, document_id, "
                    "invoice_number, invoice_date, due_date, po_reference, subtotal, gst, total, "
                    "xero_invoice_id, status, human_verified, approved_by, approved_at, notes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', 1, ?, ?, ?)",
                    (item["project_id"], payload.party_id, payload.cost_item_id,
                     item["document_id"], f.get("invoice_number"), f.get("invoice_date"),
                     f.get("due_date"), f.get("po_reference"), f.get("subtotal"),
                     f.get("gst"), f.get("total"), item["xero_match_id"],
                     payload.actor, datetime.utcnow().isoformat(), payload.note))
                invoice_id = cur.lastrowid
            except Exception as e:
                if "UNIQUE" in str(e):
                    raise HTTPException(409, "Duplicate: this party + invoice number already exists")
                raise
            audit(conn, payload.actor, "approved", "invoice", invoice_id, new_value=f)

        conn.execute(
            "UPDATE staging_items SET status = 'approved', resolved_by = ?, "
            "resolved_at = datetime('now'), resolution_note = ? WHERE id = ?",
            (payload.actor, payload.note, item_id))
        audit(conn, payload.actor, "approved", "staging_item", item_id)
        return {"ok": True, "invoice_id": invoice_id}


@app.post("/api/staging/{item_id}/reject")
def reject_staging(item_id: int, payload: RejectPayload):
    """File stays in SharePoint. Record marked rejected, never enters registers."""
    with get_conn() as conn:
        item = conn.execute("SELECT status FROM staging_items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Staging item not found")
        if item["status"] != "pending":
            raise HTTPException(409, "Already resolved")
        conn.execute(
            "UPDATE staging_items SET status = 'rejected', resolved_by = ?, "
            "resolved_at = datetime('now'), resolution_note = ? WHERE id = ?",
            (payload.actor, payload.reason, item_id))
        audit(conn, payload.actor, "rejected", "staging_item", item_id,
              new_value={"reason": payload.reason})
        return {"ok": True}


# ---------- Registers ----------

@app.get("/api/invoices")
def list_invoices():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT i.*, p.name AS party_name, c.description AS cost_item_desc "
            "FROM invoices i LEFT JOIN parties p ON p.id = i.party_id "
            "LEFT JOIN cost_items c ON c.id = i.cost_item_id "
            "ORDER BY i.invoice_date DESC").fetchall()
        return rows_to_dicts(rows)


@app.get("/api/parties")
def list_parties():
    with get_conn() as conn:
        return rows_to_dicts(conn.execute("SELECT * FROM parties ORDER BY name").fetchall())


@app.post("/api/parties")
def create_party(payload: PartyPayload):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO parties (name, party_type, xero_contact_id) VALUES (?, ?, ?)",
            (payload.name, payload.party_type, payload.xero_contact_id))
        audit(conn, "ryan", "created", "party", cur.lastrowid, new_value=payload.dict())
        return {"id": cur.lastrowid}


@app.get("/api/cost-items")
def list_cost_items():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT c.*, p.name AS party_name FROM cost_items c "
            "LEFT JOIN parties p ON p.id = c.party_id ORDER BY c.code, c.description").fetchall()
        return rows_to_dicts(rows)


@app.post("/api/cost-items")
def create_cost_item(payload: CostItemPayload):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO cost_items (project_id, party_id, code, description, phase, "
            "budget_amount, notes) VALUES (1, ?, ?, ?, ?, ?, ?)",
            (payload.party_id, payload.code, payload.description, payload.phase,
             payload.budget_amount, payload.notes))
        audit(conn, "ryan", "created", "cost_item", cur.lastrowid, new_value=payload.dict())
        return {"id": cur.lastrowid}


# ---------- Dashboard ----------

@app.get("/api/dashboard")
def dashboard():
    """Budget vs invoiced vs paid per cost line, plus staging honesty banner data."""
    with get_conn() as conn:
        lines = rows_to_dicts(conn.execute(
            "SELECT c.id, c.code, c.description, c.phase, c.budget_amount, "
            "p.name AS party_name, "
            "COALESCE((SELECT SUM(i.subtotal) FROM invoices i WHERE i.cost_item_id = c.id "
            "  AND i.status != 'rejected'), 0) AS invoiced, "
            "COALESCE((SELECT SUM(i.subtotal) FROM invoices i WHERE i.cost_item_id = c.id "
            "  AND i.status = 'paid'), 0) AS paid "
            "FROM cost_items c LEFT JOIN parties p ON p.id = c.party_id "
            "ORDER BY c.code, c.description").fetchall())
        for line in lines:
            line["remaining"] = round((line["budget_amount"] or 0) - line["invoiced"], 2)

        pending = conn.execute(
            "SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM staging_items "
            "WHERE status = 'pending'").fetchone()
        pending_total = conn.execute(
            "SELECT COALESCE(SUM(json_extract(extracted_fields, '$.total')), 0) AS t "
            "FROM staging_items WHERE status = 'pending' AND suggested_type = 'invoice'"
        ).fetchone()

        unlinked = conn.execute(
            "SELECT COUNT(*) AS n FROM invoices WHERE cost_item_id IS NULL "
            "AND status != 'rejected'").fetchone()

        return {
            "lines": lines,
            "totals": {
                "budget": round(sum(l["budget_amount"] or 0 for l in lines), 2),
                "invoiced": round(sum(l["invoiced"] for l in lines), 2),
                "paid": round(sum(l["paid"] for l in lines), 2),
            },
            "staging": {
                "pending_count": pending["n"],
                "oldest_pending": pending["oldest"],
                "pending_invoice_total": round(pending_total["t"] or 0, 2),
            },
            "unlinked_invoices": unlinked["n"],
        }


@app.get("/api/audit")
def list_audit(limit: int = 100):
    with get_conn() as conn:
        return rows_to_dicts(conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall())


# ---------- Frontend ----------

@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")

app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
