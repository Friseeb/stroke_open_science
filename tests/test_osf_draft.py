"""Offline checks for OSF form validation and draft-only, resumable writes."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


target = Path(__file__).resolve().parents[1] / "letters/registration_by_design/osf_draft.py"
spec = importlib.util.spec_from_file_location("letter_osf_draft", target)
osf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(osf)


def block(key, kind, required=True, group="g", text=""):
    return {"attributes": {"registration_response_key": key, "block_type": kind,
                           "required": required, "schema_block_group_key": group, "display_text": text}}


def test_validate_current_choice_and_required_text():
    blocks = [block("text", "long-text-input"), block("choice", "multi-select-input"),
              block(None, "select-input-option", False, text="Current option")]
    osf.validate_responses({"text": "Plan", "choice": ["Current option"]}, blocks)
    for answers in ({"text": "Plan", "choice": ["Old wording"]},
                    {"text": "Plan", "choice": "Current option"},
                    {"choice": ["Current option"]},
                    {"text": "Plan", "choice": ["Current option"], "unknown": "x"},
                    {"text": "Zou & Donner", "choice": ["Current option"]},     # OSF would save "&amp;"
                    {"text": "n < 5", "choice": ["Current option"]}):
        with pytest.raises(ValueError):
            osf.validate_responses(answers, blocks)


@pytest.mark.parametrize("existing,licence", [(False, None), (True, None), (True, "Test licence"), (False, "Test licence")])
def test_workflow_patches_and_verifies_one_draft_without_submitting(tmp_path, monkeypatch, existing, licence):
    plan = {"title": "Study title", "description": "Study description", "responses": {"text": "Plan"}}
    if licence:
        plan["license"] = licence
    (tmp_path / "osf_responses.json").write_text(json.dumps(plan))
    state_path = tmp_path / "state.json"
    if existing:
        state_path.write_text(json.dumps({"draft_id": "draft123", "license_selected": False}))
    monkeypatch.setattr(osf, "HERE", tmp_path)
    monkeypatch.setattr(osf, "STATE_PATH", state_path)
    monkeypatch.setattr(osf, "token", lambda: "synthetic-test-token")
    saved, relationships, calls = {}, {}, []

    def response(data):
        return SimpleNamespace(status_code=200, json=lambda: data)

    class Session:
        headers = {}

        def get(self, url, **kwargs):
            assert url == osf.API + "users/me/"
            return response({"data": {"attributes": {"full_name": "Test Author"}}})

        def request(self, method, url, json=None, **kwargs):
            path = url.removeprefix(osf.API)
            calls.append((method, path))
            if path.startswith("schemas/registrations/"):
                return response({"data": [block("text", "long-text-input")], "links": {"next": None}})
            if path.startswith("licenses/?"):
                assert method == "GET" and "Test+licence" in path
                return response({"data": [{"id": "lic2", "attributes": {"name": "Test licence 2"}},
                                          {"id": "lic1", "attributes": {"name": "Test licence"}}]})
            if method == "POST" and path == "draft_registrations/":
                assert not existing
                return response({"data": {"id": "draft123"}})
            assert path == "draft_registrations/draft123/"
            if method == "PATCH":
                saved.update(json["data"]["attributes"])
                relationships.update(json["data"].get("relationships", {}))
                return response({"data": {"id": "draft123"}})
            assert method == "GET"
            return response({"data": {"attributes": saved, "relationships": relationships}})

    monkeypatch.setattr(osf.requests, "Session", Session)
    osf.main()
    assert saved["title"] == plan["title"]
    assert saved["description"] == plan["description"]
    assert saved["registration_responses"] == plan["responses"]
    assert sum(method == "POST" for method, _ in calls) == (0 if existing else 1)
    state = json.loads(state_path.read_text())
    assert state["draft_id"] == "draft123"
    assert state["status"] == "draft_not_submitted"
    if licence:
        assert relationships == {"license": {"data": {"type": "licenses", "id": "lic1"}}}
        assert state["license_selected"] is True and state["license"] == licence
    else:
        assert relationships == {}
        if existing:
            assert state["license_selected"] is False


def test_unknown_licence_name_stops_before_any_write(tmp_path, monkeypatch):
    plan = {"title": "T", "description": "D", "responses": {"text": "Plan"}, "license": "No such licence"}
    (tmp_path / "osf_responses.json").write_text(json.dumps(plan))
    monkeypatch.setattr(osf, "HERE", tmp_path)
    monkeypatch.setattr(osf, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(osf, "token", lambda: "synthetic-test-token")

    def response(data):
        return SimpleNamespace(status_code=200, json=lambda: data)

    class Session:
        headers = {}

        def get(self, url, **kwargs):
            return response({"data": {"attributes": {"full_name": "Test Author"}}})

        def request(self, method, url, json=None, **kwargs):
            assert method == "GET", "nothing may be written when the licence is unknown"
            if "schema_blocks" in url:
                return response({"data": [block("text", "long-text-input")], "links": {"next": None}})
            return response({"data": [{"id": "lic1", "attributes": {"name": "Test licence"}}]})

    monkeypatch.setattr(osf.requests, "Session", Session)
    with pytest.raises(SystemExit, match="licence not found"):
        osf.main()
    assert not (tmp_path / "state.json").exists()


def test_submitted_state_blocks_all_network_calls(tmp_path, monkeypatch):
    (tmp_path / "osf_responses.json").write_text("{}")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"registration_id": "submitted"}))
    monkeypatch.setattr(osf, "HERE", tmp_path)
    monkeypatch.setattr(osf, "STATE_PATH", state)
    monkeypatch.setattr(osf.requests, "Session", lambda: pytest.fail("Network session opened after submission"))
    with pytest.raises(SystemExit, match="already been submitted"):
        osf.main()
