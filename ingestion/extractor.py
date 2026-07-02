"""Invoice extraction using the Anthropic API.

MVP: classifies invoice vs not-invoice, extracts invoice fields.
Everything else is staged as 'unclassified' for manual linking (v2 expands this).
"""
import base64
import json
import os

import anthropic

MODEL = os.environ.get("EXTRACTION_MODEL", "claude-sonnet-4-6")

SYSTEM = """You extract structured data from New Zealand construction/property project documents.
Respond ONLY with a JSON object, no preamble, no markdown fences.

Schema:
{
  "doc_type": "invoice" | "unclassified",
  "confidence": 0.0-1.0,
  "reasoning": "one sentence",
  "fields": {
    // only when doc_type is "invoice":
    "supplier_name": string or null,
    "invoice_number": string or null,
    "invoice_date": "YYYY-MM-DD" or null,
    "due_date": "YYYY-MM-DD" or null,
    "po_reference": string or null,
    "project_reference": string or null,
    "line_summary": string or null,      // one line describing the work billed
    "subtotal": number or null,          // GST exclusive
    "gst": number or null,
    "total": number or null,             // GST inclusive
    "gst_number": string or null,
    "bank_account": string or null
  },
  "field_confidence": { "<field>": 0.0-1.0 }  // per extracted field
}

Rules:
- NZ GST is 15%. If subtotal and total are present, sanity-check gst = total - subtotal. Flag low confidence if they don't reconcile.
- If the document is clearly not an invoice (correspondence, report, drawing, contract), return doc_type "unclassified" with fields {}.
- Never guess an invoice number. Null with low confidence beats a fabricated value.
"""


def _client():
    return anthropic.Anthropic()  # ANTHROPIC_API_KEY from env


def extract_from_pdf_bytes(pdf_bytes: bytes, filename: str) -> dict:
    """Send PDF directly to Claude (handles both text-layer and scanned PDFs)."""
    client = _client()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=1500,
        system=SYSTEM,
        messages=[{
            "role": "user",
            "content": [
                {"type": "document",
                 "source": {"type": "base64", "media_type": "application/pdf",
                            "data": base64.standard_b64encode(pdf_bytes).decode()}},
                {"type": "text",
                 "text": f"Filename: {filename}\nClassify and extract per the schema."},
            ],
        }],
    )
    return _parse(msg)


def extract_from_text(text: str, filename: str) -> dict:
    client = _client()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=1500,
        system=SYSTEM,
        messages=[{
            "role": "user",
            "content": f"Filename: {filename}\n\nDocument text (may be truncated):\n{text[:12000]}",
        }],
    )
    return _parse(msg)


def _parse(msg) -> dict:
    raw = "".join(b.text for b in msg.content if b.type == "text")
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        return {"doc_type": "unclassified", "confidence": 0.0,
                "reasoning": "extraction returned unparseable output", "fields": {},
                "field_confidence": {}}
    result.setdefault("fields", {})
    result.setdefault("field_confidence", {})
    return result


def sanity_flags(fields: dict) -> list[str]:
    """Plain-word flags a reviewer can act on."""
    flags = []
    sub, gst, total = fields.get("subtotal"), fields.get("gst"), fields.get("total")
    if sub is not None and total is not None:
        expected_gst = round(total - sub, 2)
        if gst is not None and abs(gst - expected_gst) > 0.02:
            flags.append(f"GST does not reconcile: stated {gst}, calculated {expected_gst}")
        if abs(sub * 0.15 - expected_gst) > 1.00:
            flags.append("GST is not 15% of subtotal, check whether amounts are GST incl/excl")
    if not fields.get("invoice_number"):
        flags.append("No invoice number found")
    if total is None:
        flags.append("No total amount found")
    return flags
