import shutil
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import AsyncClient

from app.core.config import get_settings
from app.main import create_app


async def test_health_check_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "ok"
    assert payload["app"] == "Scent Scrapper API"
    assert payload["version"] == "0.1.0"
    assert "timestamp" in payload


async def test_openapi_schema_is_accessible(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert "/api/health" in schema["paths"]
    assert "/api/perfumes/search" in schema["paths"]
    assert "/api/perfumes/{perfume_id}" in schema["paths"]
    assert "/api/brands" in schema["paths"]
    assert "/api/stores" in schema["paths"]


def test_spa_static_serving_and_api_404(monkeypatch) -> None:
    dist_dir = Path(__file__).resolve().parent / f".tmp_spa_{uuid.uuid4().hex}"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (dist_dir / "index.html").write_text('<div id="root"></div>', encoding="utf-8")

    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app) as sync_client:
            root_resp = sync_client.get("/")
            assert root_resp.status_code == 200
            assert '<div id="root"></div>' in root_resp.text

            spa_route = sync_client.get("/watchlist")
            assert spa_route.status_code == 200
            assert '<div id="root"></div>' in spa_route.text

            asset_resp = sync_client.get("/assets/app.js")
            assert asset_resp.status_code == 200
            assert "console.log('ok');" in asset_resp.text

            api_404 = sync_client.get("/api/inexistente")
            assert api_404.status_code == 404
            assert api_404.json()["detail"] == "Not Found"
    finally:
        get_settings.cache_clear()
        shutil.rmtree(dist_dir, ignore_errors=True)
