from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_home_page_renders_service_landing_page() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Индивидуальная разработка AI-ботов" in response.text
    assert 'href="#contact"' in response.text
    assert 'href="#demo"' in response.text


def test_health_endpoint_reports_process_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
