import io
from types import SimpleNamespace

import pytest

import app as app_module
import common


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(common, "UPLOAD_DIR", tmp_path / "uploads")
    return app_module.create_app().test_client()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"


def test_add_action(client, monkeypatch):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        return SimpleNamespace(returncode=0, stdout="Added hashes", stderr="")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    response = client.post("/api/add", data={"dbase": "songs.pklz", "file": (io.BytesIO(b"audio"), "track.wav")})
    assert response.status_code == 201
    assert response.json["action"] == "add"
    assert response.json["dbase"] == "songs.pklz"
    assert seen["command"][2:4] == ["add", "--dbase"]
    assert seen["command"][4].endswith("/data/songs.pklz")
    assert seen["command"][-1].endswith(".wav")


def test_unsupported_action_is_404(client):
    response = client.post("/api/remove", json={"dbase": "songs.pklz"})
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


def test_filename_is_sanitized_and_temp_upload_removed(client, monkeypatch, tmp_path):
    seen = {}
    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["upload"] = command[-1]
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")
    monkeypatch.setattr(common.subprocess, "run", fake_run)
    client.post("/api/add", data={"dbase": "songs", "file": (io.BytesIO(b"audio"), "../../bad name.wav")})
    assert ".." not in seen["upload"]
    assert not __import__("pathlib").Path(seen["upload"]).exists()


def test_command_failure_returns_error(client, monkeypatch):
    monkeypatch.setattr(common.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=2, stdout="", stderr="bad audio"))
    response = client.post("/api/add", data={"dbase": "songs", "file": (io.BytesIO(b"audio"), "track.wav")})
    assert response.status_code == 422
    assert "bad audio" in response.json["error"]
