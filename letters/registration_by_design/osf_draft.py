"""Create or update an unsubmitted OSF registration draft (OSF Preregistration, schema version 4)
filled with osf_responses.json, without creating a project. The draft ID is saved in the ignored
data/osf_registration/state.json and reused on reruns. When osf_responses.json names a "license" (OSF's
own name for it), that licence is set on the draft. This script never submits the registration.

    OSF_TOKEN in the environment or in .env at the repository root (scope osf.full_write; never commit it)
    python letters/registration_by_design/osf_draft.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlencode

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
API = "https://api.osf.io/v2/"
SCHEMA_ID = "697b72f611a8e98484c6139b"   # OSF Preregistration, version 4
STATE_PATH = ROOT / "data" / "osf_registration" / "state.json"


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


def call(session: requests.Session, method: str, path: str, payload: dict | None = None) -> dict:
    resp = session.request(method, API + path, json=payload, timeout=60)
    if resp.status_code >= 300:
        sys.exit(f"OSF {method} {path}: {resp.status_code} {resp.text[:800]}")
    return resp.json()


def validate_responses(responses: dict, blocks: list[dict]) -> None:
    """Check required answers and exact choice labels before writing to OSF."""
    attributes = [block["attributes"] for block in blocks]
    inputs = {block["registration_response_key"]: block for block in attributes
              if block.get("registration_response_key")}
    unknown = set(responses) - set(inputs)
    if unknown:
        raise ValueError(f"Unknown OSF response keys: {', '.join(sorted(unknown))}")
    for key, block in inputs.items():
        value = responses.get(key)
        if block["required"] and not value:
            raise ValueError(f"Missing required OSF response: {key}")
        # OSF saved "&" as "&amp;" (seen 2026-12-06), so the saved answer no longer equalled the plan
        if isinstance(value, str) and any(character in value for character in "&<>"):
            raise ValueError(f"OSF response {key} contains &, < or >, which OSF stores in escaped form; reword it")
        if not value or block["block_type"] not in ("single-select-input", "multi-select-input"):
            continue
        if block["block_type"] == "multi-select-input" and not isinstance(value, list):
            raise ValueError(f"OSF response {key} must be a list")
        if block["block_type"] == "single-select-input" and not isinstance(value, str):
            raise ValueError(f"OSF response {key} must be a string")
        options = {option["display_text"] for option in attributes
                   if option["block_type"] == "select-input-option"
                   and option["schema_block_group_key"] == block["schema_block_group_key"]}
        choices = value if isinstance(value, list) else [value]
        if any(choice not in options for choice in choices):
            raise ValueError(f"OSF response {key} does not match a current form option")


def license_id(session: requests.Session, name: str) -> str:
    """The OSF id of the licence with exactly this name."""
    found = call(session, "GET", "licenses/?" + urlencode({"filter[name]": name}))["data"]
    ids = [item["id"] for item in found if item["attributes"]["name"] == name]
    if len(ids) != 1:
        sys.exit(f"OSF licence not found by its exact name: {name}")
    return ids[0]


def main() -> None:
    spec = json.loads((HERE / "osf_responses.json").read_text())
    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {}
    if state.get("registration_id"):
        sys.exit("This draft has already been submitted; refusing to modify it.")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token()}", "Content-Type": "application/vnd.api+json"})
    me = session.get(API + "users/me/", timeout=60)
    if me.status_code != 200:
        sys.exit(f"OSF token rejected: {me.status_code}")
    print("OSF account:", me.json()["data"]["attributes"]["full_name"])
    blocks = call(session, "GET", f"schemas/registrations/{SCHEMA_ID}/schema_blocks/?page[size]=100")
    if blocks.get("links", {}).get("next"):
        sys.exit("OSF schema is paginated; refusing to validate an incomplete form")
    try:
        validate_responses(spec["responses"], blocks["data"])
    except ValueError as exc:
        sys.exit(str(exc))
    licence = license_id(session, spec["license"]) if spec.get("license") else None
    draft_id = state.get("draft_id")
    if not draft_id:
        draft = call(session, "POST", "draft_registrations/", {"data": {
            "type": "draft_registrations",
            "attributes": {"registration_responses": spec["responses"]},
            "relationships": {
                "registration_schema": {"data": {"type": "registration-schemas", "id": SCHEMA_ID}},
            }}})
        draft_id = draft["data"]["id"]
        state["draft_id"] = draft_id
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, indent=2) + "\n")
    path = f"draft_registrations/{draft_id}/"
    # OSF's draft-creation endpoint does not persist title/description/category.
    patch = {"type": "draft_registrations", "id": draft_id,
             "attributes": {"title": spec["title"], "description": spec["description"],
                            "category": "project", "registration_responses": spec["responses"]}}
    if licence:
        patch["relationships"] = {"license": {"data": {"type": "licenses", "id": licence}}}
    call(session, "PATCH", path, {"data": patch})
    draft = call(session, "GET", path)["data"]
    saved = draft["attributes"]
    for field, expected in (("title", spec["title"]), ("description", spec["description"]),
                            ("registration_responses", spec["responses"])):
        if saved[field] != expected:
            sys.exit(f"OSF draft verification failed: {field} does not match the local plan")
    if licence:
        if licence not in json.dumps((draft.get("relationships") or {}).get("license")):
            sys.exit("OSF draft verification failed: the licence was not saved")
        state["license_selected"] = True
        state["license"] = spec["license"]
    state["status"] = "draft_not_submitted"
    state["draft_url"] = f"https://osf.io/registries/drafts/{draft_id}/"
    state["responses_sha256"] = hashlib.sha256(json.dumps(spec["responses"], sort_keys=True).encode()).hexdigest()
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n")
    print("draft registration:", f"https://osf.io/registries/drafts/{draft_id}/")


if __name__ == "__main__":
    main()
