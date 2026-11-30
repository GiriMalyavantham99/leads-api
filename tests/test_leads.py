"""Automated test suite for the Real Estate Leads API."""

from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db import InMemoryLeadRepository, get_lead_repository
from app.main import app
from app.config import get_settings

TEST_API_KEY = "test-secret-key-123"
AUTH_HEADERS = {"x-api-key": TEST_API_KEY}


@pytest.fixture()
def client() -> TestClient:
    """Create a TestClient backed by a fresh in-memory repository."""
    repo = InMemoryLeadRepository()

    def _test_settings() -> Settings:
        s = Settings()
        s.api_keys = (TEST_API_KEY,)
        return s

    app.dependency_overrides[get_lead_repository] = lambda: repo
    app.dependency_overrides[get_settings] = _test_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_check_is_public(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_auth_missing_and_invalid_key(client: TestClient) -> None:
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/leads", headers={"x-api-key": "wrong-key"}).status_code == 403
    assert client.post("/api/leads", json={}).status_code == 401


@pytest.mark.parametrize(
    ("raw_phone", "expected_e164"),
    [
        ("(416) 555-0199", "+14165550199"),
        ("416.555.0199", "+14165550199"),
        ("1-416-555-0199", "+14165550199"),
        ("+1 416 555 0199", "+14165550199"),
    ],
)
def test_create_lead_normalizes_canadian_phone(
    client: TestClient, raw_phone: str, expected_e164: str
) -> None:
    res = client.post(
        "/api/leads",
        headers=AUTH_HEADERS,
        json={
            "name": "  Sarah Jenkins  ",
            "phone": raw_phone,
            "email": "Sarah.Jenkins@Example.COM",
            "source": "website",
            "budget": 950000,
            "looking_for": "3-bed detached in Brampton",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["duplicate"] is False
    assert body["lead"]["name"] == "Sarah Jenkins"
    assert body["lead"]["phone"] == expected_e164
    assert body["lead"]["email"] == "sarah.jenkins@example.com"
    assert body["lead"]["status"] == "new"


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"name": "Test", "phone": "12345", "source": "website"},
        {"name": "Test", "phone": "123-456-7890", "source": "website"},
        {"name": "Test", "phone": "4165550199", "source": "tiktok"},
        {"name": "Test", "phone": "4165550199", "source": "website", "email": "not-an-email"},
        {"name": "Test", "phone": "4165550199", "source": "website", "budget": -100},
        {"name": "", "phone": "4165550199", "source": "website"},
    ],
)
def test_create_lead_rejects_invalid_input(client: TestClient, bad_payload: dict) -> None:
    res = client.post("/api/leads", headers=AUTH_HEADERS, json=bad_payload)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_duplicate_lead_merges_instead_of_duplicating(client: TestClient) -> None:
    first = client.post(
        "/api/leads",
        headers=AUTH_HEADERS,
        json={"name": "Alex Patel", "phone": "(905) 555-0142", "source": "instagram"},
    )
    assert first.status_code == 201
    lead_id = first.json()["lead"]["id"]

    second = client.post(
        "/api/leads",
        headers=AUTH_HEADERS,
        json={
            "name": "Alex Patel",
            "phone": "19055550142",
            "email": "alex@example.com",
            "source": "website",
            "budget": 800000,
            "notes": "Looking to move before September.",
        },
    )
    assert second.status_code == 200
    body = second.json()
    assert body["duplicate"] is True
    assert body["lead"]["id"] == lead_id
    assert body["lead"]["email"] == "alex@example.com"
    assert body["lead"]["budget"] == 800000
    assert len(body["lead"]["notes"]) == 2
    assert "instagram" in body["lead"]["source"]
    assert "Duplicate submission received from website" in body["lead"]["notes"][0]["text"]

    listed = client.get("/api/leads", headers=AUTH_HEADERS)
    assert listed.json()["total"] == 1


def test_list_leads_filtering_and_pagination(client: TestClient) -> None:
    leads_data = [
        {"name": "Lead 1", "phone": "4165550101", "source": "website"},
        {"name": "Lead 2", "phone": "4165550102", "source": "instagram"},
        {"name": "Lead 3", "phone": "4165550103", "source": "website"},
    ]
    created_ids = [
        client.post("/api/leads", headers=AUTH_HEADERS, json=item).json()["lead"]["id"]
        for item in leads_data
    ]

    # Move Lead 1 to contacted
    client.patch(
        f"/api/leads/{created_ids[0]}",
        headers=AUTH_HEADERS,
        json={"status": "contacted"},
    )

    filtered = client.get(
        "/api/leads?status=new&source=website", headers=AUTH_HEADERS
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["name"] == "Lead 3"

    page1 = client.get("/api/leads?limit=2&offset=0", headers=AUTH_HEADERS)
    assert page1.status_code == 200
    assert len(page1.json()["items"]) == 2
    assert page1.json()["total"] == 3
    assert page1.json()["has_more"] is True

    page2 = client.get("/api/leads?limit=2&offset=2", headers=AUTH_HEADERS)
    assert len(page2.json()["items"]) == 1
    assert page2.json()["has_more"] is False

    too_big = client.get("/api/leads?limit=500", headers=AUTH_HEADERS)
    assert too_big.status_code == 400


def test_get_single_lead_and_not_found(client: TestClient) -> None:
    created = client.post(
        "/api/leads",
        headers=AUTH_HEADERS,
        json={"name": "Maya Lin", "phone": "6475550177", "source": "referral"},
    ).json()["lead"]

    found = client.get(f"/api/leads/{created['id']}", headers=AUTH_HEADERS)
    assert found.status_code == 200
    assert found.json()["name"] == "Maya Lin"

    assert client.get(f"/api/leads/{uuid4()}", headers=AUTH_HEADERS).status_code == 404
    assert client.get("/api/leads/not-a-uuid", headers=AUTH_HEADERS).status_code == 400


def test_patch_status_transitions_and_notes(client: TestClient) -> None:
    lead_id = client.post(
        "/api/leads",
        headers=AUTH_HEADERS,
        json={"name": "David Kim", "phone": "4375550188", "source": "phone"},
    ).json()["lead"]["id"]

    # Invalid jump: new -> closed_won
    bad_jump = client.patch(
        f"/api/leads/{lead_id}",
        headers=AUTH_HEADERS,
        json={"status": "closed_won"},
    )
    assert bad_jump.status_code == 400

    # Empty patch rejected
    empty_patch = client.patch(f"/api/leads/{lead_id}", headers=AUTH_HEADERS, json={})
    assert empty_patch.status_code == 400

    # Valid progression: new -> contacted -> qualified -> closed_won
    step1 = client.patch(
        f"/api/leads/{lead_id}",
        headers=AUTH_HEADERS,
        json={"status": "contacted", "note": "Left voicemail."},
    )
    assert step1.status_code == 200
    assert step1.json()["status"] == "contacted"
    assert len(step1.json()["notes"]) == 1

    step2 = client.patch(
        f"/api/leads/{lead_id}",
        headers=AUTH_HEADERS,
        json={"status": "qualified", "note": "Pre-approved for $1.1M."},
    )
    assert step2.status_code == 200
    assert len(step2.json()["notes"]) == 2

    step3 = client.patch(
        f"/api/leads/{lead_id}",
        headers=AUTH_HEADERS,
        json={"status": "closed_won"},
    )
    assert step3.status_code == 200
    assert step3.json()["status"] == "closed_won"

    # Terminal state: closed_won -> contacted is blocked
    reopen = client.patch(
        f"/api/leads/{lead_id}",
        headers=AUTH_HEADERS,
        json={"status": "contacted"},
    )
    assert reopen.status_code == 400

    # Non-existent lead
    assert (
        client.patch(
            f"/api/leads/{uuid4()}",
            headers=AUTH_HEADERS,
            json={"note": "Hello"},
        ).status_code
        == 404
    )
