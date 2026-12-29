
from fastapi.testclient import TestClient

from queueforge.api import create_app


def test_dashboard_page(tmp_path):

    app = create_app(
        str(tmp_path / "dashboard.db")
    )

    with TestClient(app) as client:

        response = client.get("/dashboard")

        assert response.status_code == 200

        assert "QueueForge" in response.text

        assert 'id="jobs-table"' in response.text

        assert "text/html" in response.headers[
            "content-type"
        ]


def test_dashboard_css(tmp_path):

    app = create_app(
        str(tmp_path / "dashboard.db")
    )

    with TestClient(app) as client:

        response = client.get("/static/style.css")

        assert response.status_code == 200

        assert "metrics-grid" in response.text


def test_dashboard_javascript(tmp_path):

    app = create_app(
        str(tmp_path / "dashboard.db")
    )

    with TestClient(app) as client:

        response = client.get("/static/app.js")

        assert response.status_code == 200

        assert "refreshDashboard" in response.text


def test_original_api_still_works(tmp_path):

    app = create_app(
        str(tmp_path / "dashboard.db")
    )

    with TestClient(app) as client:

        response = client.get("/")

        assert response.status_code == 200

        assert response.json()["service"] == "QueueForge"
