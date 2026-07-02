"""Backfill floor: project, RC consultants, fee agreement placeholders.

Edit the AMOUNTS before running. These are placeholders, not your real fees.
Run once: python seed.py
"""
from app.db import get_conn, init_db, audit

CONSULTANTS = [
    # (name, party_type, cost code, description, budget_amount_excl_gst)
    ("TDCG", "consultant", "RC-01", "TDCG — planning, RC application and AEE", 0),
    ("CIVIX", "consultant", "RC-02", "CIVIX — civil engineering RC design", 0),
    ("Gibb & Ritchie", "consultant", "RC-03", "Gibb & Ritchie — surveying", 0),
    ("Barkers", "consultant", "RC-04", "Barkers — architecture", 0),
    ("Team Traffic", "consultant", "RC-05", "Team Traffic — traffic engineering", 0),
    ("Stantec", "consultant", "RC-06", "Stantec — fire engineering", 0),
    ("Nova Flowtec", "consultant", "RC-07", "Nova Flowtec — hydrant flow testing", 0),
]

if __name__ == "__main__":
    init_db()
    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO projects (id, code, name, client) "
            "VALUES (1, 'SLV', 'Silverdale Crossing, 31 Blanc Road', 'WFT')")
        for name, ptype, code, desc, amount in CONSULTANTS:
            existing = conn.execute("SELECT id FROM parties WHERE name = ?", (name,)).fetchone()
            if existing:
                party_id = existing["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO parties (name, party_type) VALUES (?, ?)", (name, ptype))
                party_id = cur.lastrowid
                audit(conn, "ryan", "created", "party", party_id, new_value={"name": name})
            if not conn.execute("SELECT id FROM cost_items WHERE code = ?", (code,)).fetchone():
                cur = conn.execute(
                    "INSERT INTO cost_items (project_id, party_id, code, description, "
                    "phase, budget_amount) VALUES (1, ?, ?, ?, 'resource_consent', ?)",
                    (party_id, code, desc, amount))
                audit(conn, "ryan", "created", "cost_item", cur.lastrowid,
                      new_value={"code": code, "description": desc})
    print("Seeded. Now edit the budget amounts to the real fee agreement values "
          "(via the API or directly) before trusting the dashboard.")
