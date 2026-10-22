from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings


def make_client(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Assistant</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("not for the web")
    settings = Settings(data_dir=tmp_path / "data", allowed_hosts=["testserver"], web_dist=dist)
    return TestClient(create_app(settings))


def test_client_routes_fall_back_to_the_app(tmp_path):
    with make_client(tmp_path) as client:
        assert "Assistant" in client.get("/library/notes/abc").text
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/v1/health").json()["ok"] is True


def test_unknown_api_routes_stay_json_404s(tmp_path):
    with make_client(tmp_path) as client:
        response = client.get("/api/v1/nope")
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}


def test_paths_cannot_escape_the_build_folder(tmp_path):
    with make_client(tmp_path) as client:
        assert "not for the web" not in client.get("/../secret.txt").text
        assert "not for the web" not in client.get("/%2e%2e/secret.txt").text


def test_no_build_means_no_web_routes(tmp_path):
    settings = Settings(data_dir=tmp_path, allowed_hosts=["testserver"], web_dist=tmp_path / "x")
    with TestClient(create_app(settings)) as client:
        assert client.get("/library").status_code == 404


def test_installable_app_files_have_the_right_types_and_freshness(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Assistant</title>")
    (dist / "manifest.webmanifest").write_text('{"name": "Assistant"}')
    (dist / "sw.js").write_text("self.addEventListener('fetch', () => {});")
    settings = Settings(data_dir=tmp_path / "data", allowed_hosts=["testserver"], web_dist=dist)
    with TestClient(create_app(settings)) as client:
        manifest = client.get("/manifest.webmanifest")
        assert manifest.headers["content-type"].startswith("application/manifest+json")
        worker = client.get("/sw.js")
        assert "javascript" in worker.headers["content-type"]
        assert worker.headers["cache-control"] == "no-cache"
        page = client.get("/today")
        assert page.headers["cache-control"] == "no-cache"  # a new build shows at once
