from httpx import AsyncClient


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
