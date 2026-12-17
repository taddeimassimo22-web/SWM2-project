import io
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

import app as app_module
import common


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "UPLOAD_DIR", tmp_path / "uploads")
    return app_module.create_app().test_client()


def fake_completed(stdout="ok", stderr="", returncode=0):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"


def test_home_page_serves_browser_interface(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Fingerprint your audio library" in response.data
    assert b"/static/app.js" in response.data
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_add_action_constructs_safe_command_and_cleans_upload(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["cwd"] = kwargs["cwd"]
        return fake_completed("Added hashes")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/add", data={"dbase": "songs.pklz", "file": (io.BytesIO(b"audio"), "track.wav")})
    assert response.status_code == 201
    assert response.json["action"] == "add"
    assert response.json["dbase"] == "songs.pklz"
    assert seen["command"][2:4] == ["add", "--dbase"]
    assert seen["command"][4].endswith("/data/songs.pklz")
    assert seen["command"][-1].startswith("upload_")
    assert seen["command"][-1].endswith("_track.wav")
    assert not Path(seen["cwd"]).exists()


def test_new_action_constructs_new_database_command(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        return fake_completed("Saved fprints")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/new", data={"dbase": "fresh.pklz", "file": (io.BytesIO(b"audio"), "first.wav")})
    assert response.status_code == 201
    assert seen["command"][2:4] == ["new", "--dbase"]


def test_unsupported_action_is_404(client):
    response = client.post("/api/unknown", json={"dbase": "songs.pklz"})
    assert response.status_code == 404


@pytest.mark.parametrize("data", [{}, {"dbase": "songs.pklz"}, {"file": (io.BytesIO(b"x"), "a.wav")}])
def test_missing_dbase_or_file_is_400(client, data):
    response = client.post("/api/add", data=data)
    assert response.status_code == 400


@pytest.mark.parametrize("name", ["../escape.pklz", "/tmp/out.pklz", "..", "sub/db.pklz"])
def test_database_traversal_is_blocked(name, tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DATA_DIR", tmp_path)
    with pytest.raises(common.ValidationError):
        common.resolve_dbase(name)


def test_filename_is_sanitized_and_temp_upload_removed(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["name"] = command[-1]
        seen["cwd"] = kwargs["cwd"]
        return fake_completed()
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/add", data={"dbase": "songs", "file": (io.BytesIO(b"audio"), "../../bad name.wav")})
    assert response.status_code == 201
    assert seen["name"].startswith("upload_")
    assert seen["name"].endswith("_bad_name.wav")
    assert not Path(seen["cwd"]).exists()


def test_match_calls_microservice_over_json(client, monkeypatch):
    monkeypatch.setattr(common.subprocess, "run", lambda *a, **k: fake_completed(
        "Matched query.wav 5.5 sec as song.wav at 12.0 sec with 8 of 9 hashes"
    ))
    sent = {}
    def fake_post(url, *, json, timeout):
        sent.update(url=url, json=json, timeout=timeout)
        return SimpleNamespace(status_code=200, json=lambda: {"status": "ok", "analysis": {"classification": "strong_match"}})
    monkeypatch.setattr(common.insights_client, "MICROSERVICE_URL", "http://insights-service:5001")
    monkeypatch.setattr(common.insights_client.requests, "post", fake_post)
    response = client.post("/api/match", data={"dbase": "songs.pklz", "file": (io.BytesIO(b"query"), "query.wav")})
    assert response.status_code == 200
    assert response.json["result"]["insights"]["analysis"]["classification"] == "strong_match"
    assert sent["url"] == "http://insights-service:5001/analyze"
    assert sent["json"]["query_filename"] == "query.wav"
    assert sent["timeout"] > 0


@pytest.mark.parametrize("failure", ["server", "timeout", "connection"])
def test_match_microservice_failures_return_json_502(client, monkeypatch, failure):
    monkeypatch.setattr(common.subprocess, "run", lambda *a, **k: fake_completed("raw audfprint output"))
    if failure == "server":
        post = lambda *a, **k: SimpleNamespace(status_code=503)
    elif failure == "timeout":
        post = lambda *a, **k: (_ for _ in ()).throw(requests.Timeout())
    else:
        post = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError())
    monkeypatch.setattr(common.insights_client.requests, "post", post)
    response = client.post("/api/match", data={"dbase": "songs.pklz", "file": (io.BytesIO(b"query"), "query.wav")})
    assert response.status_code == 502
    assert response.json["status"] == "error"
    assert response.json["service"] == "insights"


def test_list_action_uses_cli(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        return fake_completed("song.wav")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/list", json={"dbase": "songs.pklz"})
    assert response.status_code == 200
    assert response.json["result"]["audfprint"] == "song.wav"
    assert seen["command"][2:4] == ["list", "--dbase"]


def test_remove_action_uses_validated_filenames(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        return fake_completed("removed")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/remove", json={"dbase": "songs.pklz", "filenames": ["song.wav"]})
    assert response.status_code == 200
    assert seen["command"][-1] == "song.wav"


def test_remove_rejects_traversal_name(client):
    response = client.post("/api/remove", json={"dbase": "songs.pklz", "filenames": ["../song.wav"]})
    assert response.status_code == 400


def test_audfprint_error_returns_422(client, monkeypatch):
    monkeypatch.setattr(common.subprocess, "run", lambda *a, **k: fake_completed(stderr="bad audio", returncode=2))
    response = client.post("/api/add", data={"dbase": "songs.pklz", "file": (io.BytesIO(b"audio"), "track.wav")})
    assert response.status_code == 422
    assert "bad audio" in response.json["error"]
