import pytest

from services.insights_service.app import create_app


@pytest.fixture
def client():
    return create_app().test_client()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "service": "insights"}


def test_analyze_match_output(client):
    response = client.post("/analyze", json={
        "output": "Matched query.wav 5.5 sec 204 raw hashes as song.wav at 50.085 s with 8 of 9 common hashes at rank 0",
        "query_filename": "query.wav",
    })
    assert response.status_code == 200
    analysis = response.json["analysis"]
    assert analysis["classification"] == "strong_match"
    assert analysis["confidence"] == 0.889
    assert analysis["matched_track"] == "song.wav"
    assert analysis["offset_seconds"] == 50.085


def test_analyze_no_match_output(client):
    response = client.post("/analyze", json={"output": "NOMATCH query.wav 5.5 sec 204 raw hashes"})
    assert response.status_code == 200
    assert response.json["analysis"]["classification"] == "no_match"


def test_missing_output_returns_400(client):
    response = client.post("/analyze", json={"query_filename": "q.wav"})
    assert response.status_code == 400


def test_wrong_output_type_returns_422(client):
    response = client.post("/analyze", json={"output": ["not", "text"]})
    assert response.status_code == 422
