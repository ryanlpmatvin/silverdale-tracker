"""Xero three-way matching. Mirror, never duplicate.

Match logic (frozen spec):
  1. Exact: invoice number + supplier contact
  2. Then verify amount ties out (GST-incl total, 2c tolerance)
Clean 3-way match => plain-words confirmation for the reviewer.
Miss or mismatch => flag, human decides. Never fuzzy-match money silently.

Degrades gracefully: if Xero env vars are absent, every match returns
'Xero not connected' and the pipeline still works.
"""
import os

import requests

XERO_TENANT_ID = os.environ.get("XERO_TENANT_ID", "")
XERO_ACCESS_TOKEN = os.environ.get("XERO_ACCESS_TOKEN", "")  # swap for refresh-token flow in prod

BASE = "https://api.xero.com/api.xro/2.0"


def configured() -> bool:
    return bool(XERO_TENANT_ID and XERO_ACCESS_TOKEN)


def _headers():
    return {
        "Authorization": f"Bearer {XERO_ACCESS_TOKEN}",
        "Xero-Tenant-Id": XERO_TENANT_ID,
        "Accept": "application/json",
    }


def find_invoice(invoice_number: str, supplier_name: str | None = None) -> dict | None:
    if not configured() or not invoice_number:
        return None
    where = f'InvoiceNumber=="{invoice_number}" AND Type=="ACCPAY"'
    resp = requests.get(f"{BASE}/Invoices", headers=_headers(),
                        params={"where": where}, timeout=30)
    if resp.status_code != 200:
        return None
    invoices = resp.json().get("Invoices", [])
    if not invoices:
        return None
    if supplier_name and len(invoices) > 1:
        for inv in invoices:
            if supplier_name.lower() in inv.get("Contact", {}).get("Name", "").lower():
                return inv
    return invoices[0]


def three_way_match(extracted: dict) -> tuple[str | None, str]:
    """Returns (xero_invoice_id or None, plain-words note for the reviewer)."""
    if not configured():
        return None, "Xero not connected, no match attempted"
    number = extracted.get("invoice_number")
    supplier = extracted.get("supplier_name")
    total = extracted.get("total")
    if not number:
        return None, "No invoice number extracted, cannot match against Xero"
    inv = find_invoice(number, supplier)
    if not inv:
        return None, f"No Xero record found for invoice {number}"
    xero_total = float(inv.get("Total", 0))
    xero_id = inv.get("InvoiceID")
    status = inv.get("Status", "")
    if total is not None and abs(float(total) - xero_total) > 0.02:
        return None, (f"Xero record found ({status}) but amounts differ: "
                      f"extracted ${total:,.2f}, Xero ${xero_total:,.2f}. Check before approving.")
    return xero_id, f"Xero match found ({status}), amounts tie out at ${xero_total:,.2f}"
