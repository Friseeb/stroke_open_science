"""Create a private OSF project and a draft registration (OSF Preregistration, schema version 4) filled with
osf_responses.json. It never submits the registration: the author reviews the draft on OSF and clicks Register.

    OSF_TOKEN in the environment or in .env at the repository root (scope osf.full_write; never commit it)
    python letters/registration_by_design/osf_draft.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
API = "https://api.osf.io/v2/"
SCHEMA_ID = "697b72f611a8e98484c6139b"   # OSF Preregistration, version 4


def token() -> str:
    value = os.getenv("OSF_TOKEN", "")
    env = ROOT / ".env"
    if not value and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("OSF_TOKEN="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not value:
        sys.exit("OSF_TOKEN not found (environment or .env at the repository root)")
    return value


def call(session: requests.Session, method: str, path: str, payload: dict) -> dict:
    resp = session.request(method, API + path, json=payload, timeout=60)
    if resp.status_code >= 300:
        sys.exit(f"OSF {method} {path}: {resp.status_code} {resp.text[:800]}")
    return resp.json()


def main() -> None:
    spec = json.loads((HERE / "osf_responses.json").read_text())
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token()}", "Content-Type": "application/vnd.api+json"})
    me = session.get(API + "users/me/", timeout=60)
    if me.status_code != 200:
        sys.exit(f"OSF token rejected: {me.status_code}")
    print("OSF account:", me.json()["data"]["attributes"]["full_name"])
    node = call(session, "POST", "nodes/", {"data": {"type": "nodes", "attributes": {
        "title": spec["project_title"], "category": "project", "description": spec["description"], "public": False}}})
    node_id = node["data"]["id"]
    draft = call(session, "POST", "draft_registrations/", {"data": {
        "type": "draft_registrations",
        "attributes": {"title": spec["title"], "description": spec["description"],
                       "registration_responses": spec["responses"]},
        "relationships": {
            "registration_schema": {"data": {"type": "registration-schemas", "id": SCHEMA_ID}},
            "branched_from": {"data": {"type": "nodes", "id": node_id}},
        }}})
    draft_id = draft["data"]["id"]
    print("project (private):", f"https://osf.io/{node_id}/")
    print("draft registration:", f"https://osf.io/registries/drafts/{draft_id}/")


if __name__ == "__main__":
    main()
