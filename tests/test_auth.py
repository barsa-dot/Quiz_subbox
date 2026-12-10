from fastapi.testclient import TestClient
import pytest

from backend.quizbox.database import initialize_database
from backend.quizbox.main import app
from backend.quizbox.seed import seed

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("QUIZBOX_DATABASE", str(tmp_path / "test-quizbox.db"))
    initialize_database()
    seed(reset=True)


def sign_in(username: str, password: str) -> dict[str, str]:
    response = client.post("/api/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_student_cannot_access_teacher_or_admin_pages() -> None:
    headers = sign_in("anaya@quizbox.test", "student123")

    assert client.get("/api/teacher/roster", headers=headers).status_code == 403
    assert client.get("/api/admin/dashboard", headers=headers).status_code == 403


def test_teacher_can_only_open_students_in_their_section() -> None:
    headers = sign_in("teacher@quizbox.test", "teacher123")
    roster = client.get("/api/teacher/roster", headers=headers)
    assert roster.status_code == 200
    student_id = roster.json()["students"][0]["id"]

    assert client.get(f"/api/teacher/students/{student_id}", headers=headers).status_code == 200
    assert client.get("/api/teacher/students/99999", headers=headers).status_code == 404


def test_invalid_credentials_and_missing_session_are_rejected() -> None:
    assert client.post(
        "/api/login",
        json={"username": "anaya@quizbox.test", "password": "wrong-password"},
    ).status_code == 401
    assert client.get("/api/me").status_code == 401
