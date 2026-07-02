-- Silverdale Cost & Claim Tracker — MVP schema
-- SQLite-compatible; Postgres-safe types chosen deliberately.
-- project_id kept everywhere despite single project (frozen decision).

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,          -- e.g. 'SLV'
    name TEXT NOT NULL,                 -- 'Silverdale Crossing, 31 Blanc Road'
    client TEXT,                        -- 'WFT'
    approved_budget NUMERIC,
    status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS parties (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    party_type TEXT NOT NULL DEFAULT 'consultant',  -- consultant/contractor/supplier/council/utility/client
    xero_contact_id TEXT,               -- link to Xero, never duplicate contact data
    gst_number TEXT,
    aliases TEXT,                       -- JSON array of name variants for fuzzy matching
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS cost_items (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    party_id INTEGER REFERENCES parties(id),
    code TEXT,                          -- budget line code
    description TEXT NOT NULL,          -- e.g. 'CIVIX — civil engineering RC design'
    phase TEXT DEFAULT 'resource_consent',  -- feasibility/resource_consent/building_consent/procurement/construction/closeout
    budget_amount NUMERIC NOT NULL DEFAULT 0,   -- fee agreement / budget (GST excl)
    committed NUMERIC DEFAULT 0,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    sharepoint_id TEXT UNIQUE,          -- Graph driveItem id
    sharepoint_path TEXT,
    filename TEXT NOT NULL,
    file_hash TEXT,                     -- sha256, dedupe
    doc_type TEXT DEFAULT 'unclassified',  -- invoice/unclassified (MVP); more types v2
    classification_confidence REAL,
    processed_at TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(file_hash);

CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    party_id INTEGER REFERENCES parties(id),
    cost_item_id INTEGER REFERENCES cost_items(id),
    document_id INTEGER REFERENCES documents(id),
    invoice_number TEXT NOT NULL,
    invoice_date TEXT,
    due_date TEXT,
    po_reference TEXT,
    subtotal NUMERIC,                   -- GST excl
    gst NUMERIC,
    total NUMERIC NOT NULL,             -- GST incl
    xero_invoice_id TEXT,
    xero_status TEXT,                   -- AUTHORISED/PAID/etc, mirrored from Xero
    paid_date TEXT,
    paid_amount NUMERIC,
    status TEXT NOT NULL DEFAULT 'received',  -- received/approved/paid/disputed/rejected
    human_verified INTEGER DEFAULT 0,   -- agent never overwrites verified fields
    approved_by TEXT,
    approved_at TEXT,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(party_id, invoice_number)    -- duplicate guard
);

CREATE TABLE IF NOT EXISTS staging_items (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    document_id INTEGER NOT NULL REFERENCES documents(id),
    suggested_type TEXT,                -- invoice/unclassified
    confidence REAL,
    extracted_fields TEXT,              -- JSON: agent's pre-filled extraction
    suggested_party_id INTEGER REFERENCES parties(id),
    suggested_cost_item_id INTEGER REFERENCES cost_items(id),
    xero_match_id TEXT,                 -- matched Xero invoice id if 3-way match found
    xero_match_note TEXT,               -- plain-words match/mismatch explanation
    flags TEXT,                         -- JSON array of plain-word flags
    status TEXT NOT NULL DEFAULT 'pending',  -- pending/approved/rejected
    resolved_by TEXT,
    resolved_at TEXT,
    resolution_note TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_staging_status ON staging_items(status);

-- Append-only. No UPDATE, no DELETE, ever. Enforced in app layer.
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    actor TEXT NOT NULL,                -- 'agent' or username
    action TEXT NOT NULL,               -- ingested/extracted/staged/approved/rejected/edited/xero_synced
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    old_value TEXT,                     -- JSON
    new_value TEXT,                     -- JSON
    at TEXT DEFAULT (datetime('now'))
);

-- Delta token storage for Graph incremental scans
CREATE TABLE IF NOT EXISTS scan_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    delta_link TEXT,
    last_scan_at TEXT
);
INSERT OR IGNORE INTO scan_state (id, delta_link, last_scan_at) VALUES (1, NULL, NULL);
