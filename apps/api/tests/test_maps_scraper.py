"""Unit & API Verification Tests for Managed Google Maps Scraper (Phases 93-96)."""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.scraper import (
    export_places_artifacts,
    maps_scraper_doctor,
    normalize_place_record,
    parse_gosom_jsonl,
    run_maps_scrape,
)
from hinaa_api.scraper.engine import _contains_bot_challenge
from hinaa_api.security.action_approvals import ActionApprovalGate, ToolRiskLevel
from hinaa_api.tools import load_all_tools, registry


def test_scraper_tools_registered_and_risk_tiered():
    load_all_tools()
    assert registry.get_tool("maps_scraper_doctor") is not None
    assert registry.get_tool("maps_scraper_run") is not None
    assert registry.get_tool("maps_scraper_export") is not None

    gate = ActionApprovalGate()
    assert gate.classify_risk("maps_scraper_doctor", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("maps_scraper_export", {}) == ToolRiskLevel.CONFIRM
    assert gate.classify_risk("maps_scraper_run", {}) == ToolRiskLevel.CONFIRM


def test_scraper_doctor_and_gosom_normalization_dedup(tmp_path):
    doc = maps_scraper_doctor(tmp_path)
    assert "checks" in doc
    assert "playwright_fallback" in doc["checks"]

    raw_jsonl = "\n".join([
        json.dumps({
            "place_id": "ChIJ001",
            "title": "Himalayan Java Coffee",
            "category": "Coffee shop",
            "complete_address": {"street": "Thamel Marg", "city": "Kathmandu", "country": "NP"},
            "phone": "+977 1-4700001",
            "web_site": "https://himalayanjava.com",
            "emails": ["hello@himalayanjava.com"],
            "review_rating": "4.7",
            "review_count": "1,420",
            "latitude": 27.7154,
            "longitude": 85.3123,
            "link": "https://maps.google.com/?cid=1",
        }),
        # Duplicate by place_id
        json.dumps({
            "place_id": "ChIJ001",
            "title": "Himalayan Java Coffee",
            "address": "Thamel Marg, Kathmandu",
            "review_rating": "4.7",
        }),
        # Unique second business
        json.dumps({
            "title": "Vice City Supercars",
            "category": "Car dealer",
            "address": "Ocean Drive 120, Miami",
            "phone": "+1 305-555-0102",
            "emails": "sales@vicecars.example info@vicecars.example",
            "rating": 4.9,
            "reviews_count": 380,
        }),
    ])
    parsed = parse_gosom_jsonl(raw_jsonl)
    assert len(parsed) == 2
    assert parsed[0]["review_count"] == 1420
    assert parsed[0]["address"] == "Thamel Marg, Kathmandu, NP"
    assert parsed[1]["emails"] == ["info@vicecars.example", "sales@vicecars.example"]

    out_dir = tmp_path / "data" / "scraper" / "ktm_coffee"
    exported = export_places_artifacts(
        parsed,
        output_dir=out_dir,
        project_name="KTM Coffee",
        query="coffee shops in Kathmandu",
        workspace_root=tmp_path,
        session_id="sess_scrape",
    )
    assert exported["ok"] is True
    assert exported["count"] == 2
    assert Path(exported["csv_path"]).is_file()
    assert Path(exported["jsonl_path"]).is_file()
    assert Path(exported["summary_path"]).is_file()

    with Path(exported["csv_path"]).open("r", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert rows[0]["title"] == "Himalayan Java Coffee"

    with sqlite3.connect(exported["db_path"]) as conn:
        db_cnt = conn.execute("SELECT COUNT(*) FROM scraped_places").fetchone()[0]
    assert db_cnt == 2


@pytest.mark.asyncio
async def test_scraper_stops_on_bot_challenge_never_bypasses(tmp_path, monkeypatch):
    assert _contains_bot_challenge("https://www.google.com/sorry/index") is True
    assert _contains_bot_challenge('<div class="g-recaptcha">verify you are human</div>') is True

    async def fake_pw_blocked(q: str, max_results: int = 20):
        return {
            "ok": False,
            "code": "BOT_CHALLENGE_DETECTED",
            "error": "Google presented an automated traffic/CAPTCHA check. Stopping without bypassing.",
            "records": [],
        }

    monkeypatch.setattr("hinaa_api.scraper.engine._find_scraper_binary", lambda root=None: None)
    monkeypatch.setattr("hinaa_api.scraper.engine._playwright_bounded_scrape", fake_pw_blocked)

    res = await run_maps_scrape(
        queries=["cafes in Tokyo"],
        output_dir=tmp_path / "out",
        project_name="tokyo_cafes",
        workspace_root=tmp_path,
    )
    assert res["ok"] is False
    assert res["code"] == "BOT_CHALLENGE_DETECTED"


def test_scraper_api_endpoints(tmp_path):
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=str(tmp_path),
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    assert client.get("/v1/scraper/doctor").status_code == 401
    res_doc = client.get("/v1/scraper/doctor", headers=headers)
    assert res_doc.status_code == 200
    assert "checks" in res_doc.json()

    res_imp = client.post(
        "/v1/scraper/import-export",
        headers=headers,
        json={
            "project_name": "miami_auto",
            "query": "supercars Miami",
            "records": [
                normalize_place_record({
                    "place_id": "P100",
                    "title": "Ocean Drive Classics",
                    "category": "Dealer",
                    "address": "100 Ocean Dr",
                    "phone": "+1 305-555-1212",
                    "review_rating": 4.8,
                    "review_count": 95,
                })
            ],
        },
    )
    assert res_imp.status_code == 200
    assert res_imp.json()["count"] == 1

    res_list = client.get("/v1/scraper/projects", headers=headers)
    assert res_list.status_code == 200
    assert len(res_list.json()["projects"]) == 1

    res_csv = client.get("/v1/scraper/projects/miami_auto/download/leads.csv", headers=headers)
    assert res_csv.status_code == 200
    assert "Ocean Drive Classics" in res_csv.text
