"""Daily agent. Run at 6am NZT via cron locally or Azure Functions timer in prod.

Pipeline per file: detect -> download -> hash dedupe -> extract -> Xero match
-> stage. NOTHING is committed to live registers here. Humans approve in the
dashboard. Frozen spec rule 1.

Local test mode: `python -m ingestion.run_daily --local-dir ./test_files`
processes a local folder instead of SharePoint, so the pipeline can be
shaken down before any Entra app registration exists.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import get_conn, init_db, audit  # noqa: E402
from ingestion import extractor  # noqa: E402
from ingestion import xero_client  # noqa: E402

PROJECT_ID = 1  # single project (Silverdale); column kept per frozen spec


def process_file(conn, filename: str, content: bytes, sharepoint_id: str | None,
                 path: str = "", at_root: bool = False):
    from ingestion.scanner import sha256
    file_hash = sha256(content)

    dup = conn.execute("SELECT id, filename FROM documents WHERE file_hash = ?",
                       (file_hash,)).fetchone()
    if dup:
        print(f"  skip duplicate: {filename} (same content as {dup['filename']})")
        return

    cur = conn.execute(
        "INSERT INTO documents (project_id, sharepoint_id, sharepoint_path, filename, "
        "file_hash, processed_at) VALUES (?, ?, ?, ?, ?, datetime('now'))",
        (PROJECT_ID, sharepoint_id, path, filename, file_hash))
    doc_id = cur.lastrowid
    audit(conn, "agent", "ingested", "document", doc_id, new_value={"filename": filename})

    # Extract
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        result = extractor.extract_from_pdf_bytes(content, filename)
    else:
        try:
            text = content.decode("utf-8", errors="ignore")
        except Exception:
            text = ""
        result = extractor.extract_from_text(text, filename) if text.strip() else {
            "doc_type": "unclassified", "confidence": 0.0,
            "reasoning": "file type not extracted in MVP", "fields": {},
            "field_confidence": {}}

    doc_type = result.get("doc_type", "unclassified")
    fields = result.get("fields", {})
    flags = []
    if at_root:
        flags.append("File uploaded at folder root, breaks filing rules, refile it")
    if doc_type == "invoice":
        flags.extend(extractor.sanity_flags(fields))

    # Xero match
    xero_id, xero_note = (None, "")
    suggested_party_id = None
    if doc_type == "invoice":
        xero_id, xero_note = xero_client.three_way_match(fields)
        supplier = (fields.get("supplier_name") or "").strip()
        if supplier:
            row = conn.execute(
                "SELECT id FROM parties WHERE lower(name) = lower(?)", (supplier,)
            ).fetchone()
            if row:
                suggested_party_id = row["id"]
            else:
                flags.append(f"Supplier '{supplier}' not in parties register, add or link it")

        # duplicate invoice-number guard against live register
        if fields.get("invoice_number"):
            live = conn.execute(
                "SELECT id FROM invoices WHERE invoice_number = ?",
                (fields["invoice_number"],)).fetchone()
            if live:
                flags.append(f"Possible duplicate of invoice already in register (id {live['id']})")

    conn.execute("UPDATE documents SET doc_type = ?, classification_confidence = ? WHERE id = ?",
                 (doc_type, result.get("confidence"), doc_id))
    conn.execute(
        "INSERT INTO staging_items (project_id, document_id, suggested_type, confidence, "
        "extracted_fields, suggested_party_id, xero_match_id, xero_match_note, flags) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (PROJECT_ID, doc_id, doc_type, result.get("confidence"),
         json.dumps(fields), suggested_party_id, xero_id, xero_note, json.dumps(flags)))
    audit(conn, "agent", "staged", "document", doc_id,
          new_value={"type": doc_type, "flags": flags})
    print(f"  staged: {filename} as {doc_type} "
          f"({result.get('confidence', 0):.0%}){' FLAGS: ' + '; '.join(flags) if flags else ''}")


def run_sharepoint():
    from ingestion import scanner
    with get_conn() as conn:
        state = conn.execute("SELECT delta_link FROM scan_state WHERE id = 1").fetchone()
        items, new_delta = scanner.delta_scan(state["delta_link"] if state else None)
        print(f"Delta scan: {len(items)} changed file(s)")
        for item in items:
            if not item["accepted"]:
                print(f"  rejected file type: {item['filename']}")
                continue
            content = scanner.download(item["sharepoint_id"])
            process_file(conn, item["filename"], content, item["sharepoint_id"],
                         item["path"], item["at_root"])
        conn.execute("UPDATE scan_state SET delta_link = ?, last_scan_at = datetime('now') "
                     "WHERE id = 1", (new_delta,))


def run_local(folder: str):
    with get_conn() as conn:
        for f in sorted(Path(folder).iterdir()):
            if f.is_file():
                print(f"processing {f.name}")
                process_file(conn, f.name, f.read_bytes(), None, str(f.parent))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-dir", help="Process a local folder instead of SharePoint")
    args = parser.parse_args()
    init_db()
    if args.local_dir:
        run_local(args.local_dir)
    else:
        run_sharepoint()
    print("Done. Review pending items in the dashboard.")
