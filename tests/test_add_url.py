"""Tests for src/ingest/add_url.py. No network: requests.head is replaced.

These need the ingest packages (requests, BeautifulSoup), so they run in the Windows venv
(python -m pytest -q) and are skipped in the API test image.
"""
import json

import pytest

pytest.importorskip("requests")
pytest.importorskip("bs4")

from src.ingest import add_url  # noqa: E402

URL = "https://f001.backblazeb2.com/file/drivestats/data_Q3_2026.zip"
OLD = {"file_name": "data_Q4_2025.zip", "url": "https://x.example/data_Q4_2025.zip", "year": 2025,
       "quarter": 4, "size_bytes": 1, "status": "downloaded", "sha256": "abc"}


class FakeResponse:
    def __init__(self, headers=None, error=None):
        self.headers = headers if headers is not None else {}
        self.error = error

    def raise_for_status(self):
        if self.error:
            raise self.error


@pytest.fixture
def manifest(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps([OLD]))
    return path


def run(monkeypatch, manifest, url, response=None):
    monkeypatch.setattr(add_url.requests, "head", lambda *a, **k: response or FakeResponse({"Content-Length": "123"}))
    monkeypatch.setattr("sys.argv", ["add_url", url, "--manifest", str(manifest)])
    add_url.main()


def test_adds_a_pending_entry_in_order(monkeypatch, manifest):
    run(monkeypatch, manifest, URL)
    entries = json.loads(manifest.read_text())
    assert [e["file_name"] for e in entries] == ["data_Q4_2025.zip", "data_Q3_2026.zip"]
    new = entries[-1]
    assert (new["year"], new["quarter"], new["size_bytes"]) == (2026, 3, 123)
    assert new["status"] == "pending"
    assert new["sha256"] is None


def test_a_url_already_in_the_manifest_is_not_added_again(monkeypatch, manifest, capsys):
    run(monkeypatch, manifest, URL)

    def must_not_be_called(*args, **kwargs):
        raise AssertionError("the server should not be asked again")

    monkeypatch.setattr(add_url.requests, "head", must_not_be_called)
    monkeypatch.setattr("sys.argv", ["add_url", URL, "--manifest", str(manifest)])
    add_url.main()
    assert len(json.loads(manifest.read_text())) == 2
    assert "already in the manifest" in capsys.readouterr().out


def test_a_name_that_is_not_a_drive_stats_zip_is_refused(monkeypatch, manifest):
    with pytest.raises(SystemExit) as stopped:
        run(monkeypatch, manifest, "https://example.com/notes.txt")
    assert "Not a Drive Stats zip name" in str(stopped.value)
    assert len(json.loads(manifest.read_text())) == 1


def test_a_missing_size_is_stored_as_none(monkeypatch, manifest):
    run(monkeypatch, manifest, URL, FakeResponse({}))
    assert json.loads(manifest.read_text())[-1]["size_bytes"] is None


def test_a_server_error_leaves_the_manifest_alone(monkeypatch, manifest):
    import requests
    with pytest.raises(requests.HTTPError):
        run(monkeypatch, manifest, URL, FakeResponse(error=requests.HTTPError("404")))
    assert len(json.loads(manifest.read_text())) == 1