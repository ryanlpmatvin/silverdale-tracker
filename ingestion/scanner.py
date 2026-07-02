"""SharePoint folder scanner using Microsoft Graph delta queries.

Reads the shared project folder, detects new/changed files since the last
scan, downloads them, and hands them to the ingestion pipeline.

Requires an Entra ID app registration (see README) with application
permissions Files.Read.All (or Sites.Selected scoped to the project site).
Never moves, renames, or writes files. Read-only against SharePoint.
"""
import hashlib
import os

import msal
import requests

GRAPH = "https://graph.microsoft.com/v1.0"

TENANT_ID = os.environ.get("AZURE_TENANT_ID", "")
CLIENT_ID = os.environ.get("AZURE_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("AZURE_CLIENT_SECRET", "")
SITE_ID = os.environ.get("SHAREPOINT_SITE_ID", "")
DRIVE_ID = os.environ.get("SHAREPOINT_DRIVE_ID", "")
FOLDER_PATH = os.environ.get("SHAREPOINT_FOLDER_PATH", "Silverdale Tracker")

ACCEPTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".msg", ".eml", ".jpg", ".jpeg", ".png", ".csv"}


def _token() -> str:
    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        client_credential=CLIENT_SECRET,
    )
    result = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in result:
        raise RuntimeError(f"Graph auth failed: {result.get('error_description')}")
    return result["access_token"]


def delta_scan(delta_link: str | None) -> tuple[list[dict], str]:
    """Return (changed file items, new delta link). First run walks everything."""
    headers = {"Authorization": f"Bearer {_token()}"}
    if delta_link:
        url = delta_link
    else:
        url = f"{GRAPH}/drives/{DRIVE_ID}/root:/{FOLDER_PATH}:/delta"

    items = []
    while url:
        resp = requests.get(url, headers=headers, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("value", []):
            if "file" not in item or item.get("deleted"):
                continue
            name = item.get("name", "")
            ext = os.path.splitext(name)[1].lower()
            parent_path = item.get("parentReference", {}).get("path", "")
            items.append({
                "sharepoint_id": item["id"],
                "filename": name,
                "path": parent_path,
                "extension": ext,
                "accepted": ext in ACCEPTED_EXTENSIONS,
                "at_root": parent_path.rstrip("/").endswith(FOLDER_PATH),
                "size": item.get("size", 0),
            })
        url = data.get("@odata.nextLink")
        if "@odata.deltaLink" in data:
            return items, data["@odata.deltaLink"]
    return items, delta_link or ""


def download(sharepoint_id: str) -> bytes:
    headers = {"Authorization": f"Bearer {_token()}"}
    resp = requests.get(f"{GRAPH}/drives/{DRIVE_ID}/items/{sharepoint_id}/content",
                        headers=headers, timeout=120)
    resp.raise_for_status()
    return resp.content


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
