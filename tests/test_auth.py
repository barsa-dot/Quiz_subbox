from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from backend.quizbox.database import connect, initialize_database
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


def test_admin_payment_activates_pack_and_teacher_can_publish_five_quizzes() -> None:
    admin_headers = sign_in("admin@quizbox.test", "admin123")
    teacher_headers = sign_in("teacher@quizbox.test", "teacher123")

    pending = client.post("/api/admin/subscription", headers=admin_headers, json={})
    assert pending.status_code == 201
    assert pending.json()["status"] == "pending"
    schedule_request = {
        "start_date": (date.today() + timedelta(days=2)).isoformat(),
        "release_time": "09:00",
        "deadline_days": 6,
    }
    assert client.post("/api/teacher/cycles/preview", headers=teacher_headers, json=schedule_request).status_code == 409

    payment = client.post(
        f"/api/admin/subscriptions/{pending.json()['id']}/simulate-payment",
        headers=admin_headers,
    )
    assert payment.status_code == 200
    assert payment.json()["status"] == "active"
    assert payment.json()["receipt"]["receipt_number"].startswith("QB-")
    assert client.post("/api/teacher/cycles/preview", headers=teacher_headers, json=schedule_request).status_code == 200

    payload = {
        **schedule_request,
        "packs": [
            {
                "topic": f"Week {week} topic",
                "questions": [{
                    "prompt": f"Question {week}?",
                    "topic": "Foundations",
                    "choices": ["A", "B", "C", "D"],
                    "correct_index": 1,
                    "points": 10,
                }],
            }
            for week in range(1, 6)
        ],
    }
    published = client.post("/api/teacher/cycles", headers=teacher_headers, json=payload)
    assert published.status_code == 201, published.text
    result = published.json()
    assert result["roster_size"] == 5
    assert len(result["schedule"]) == 5

    with connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0] == 5
        assert connection.execute("SELECT COUNT(*) FROM cycle_students").fetchone()[0] == 5
        assert connection.execute(
            "SELECT correct_index FROM quiz_questions LIMIT 1"
        ).fetchone()[0] == 1


def test_subscription_and_cycle_operations_are_role_and_department_scoped() -> None:
    student_headers = sign_in("anaya@quizbox.test", "student123")
    assert client.post("/api/admin/subscription", headers=student_headers, json={}).status_code == 403

    admin_headers = sign_in("admin@quizbox.test", "admin123")
    pending = client.post("/api/admin/subscription", headers=admin_headers, json={}).json()
    with connect() as connection:
        connection.execute("INSERT INTO departments(id, name) VALUES (2, 'Other department')")
        connection.execute(
            """
            INSERT INTO subscriptions(id, department_id, plan_name, amount_cents, status)
            VALUES (?, 2, 'Other pack', 299900, 'pending')
            """,
            (pending["id"] + 100,),
        )
        connection.commit()
    assert client.post(
        f"/api/admin/subscriptions/{pending['id'] + 100}/simulate-payment",
        headers=admin_headers,
    ).status_code == 404


def test_schedule_rejects_releases_in_the_past() -> None:
    admin_headers = sign_in("admin@quizbox.test", "admin123")
    teacher_headers = sign_in("teacher@quizbox.test", "teacher123")
    subscription = client.post("/api/admin/subscription", headers=admin_headers, json={}).json()
    client.post(f"/api/admin/subscriptions/{subscription['id']}/simulate-payment", headers=admin_headers)

    response = client.post(
        "/api/teacher/cycles/preview",
        headers=teacher_headers,
        json={"start_date": "2020-01-01", "release_time": "09:00", "deadline_days": 6},
    )
    assert response.status_code == 422


def test_parallel_requests_use_independent_thread_safe_database_connections() -> None:
    headers = sign_in("teacher@quizbox.test", "teacher123")
    paths = ["/api/teacher/roster", "/api/teacher/notifications"] * 4
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(
            lambda path: client.get(path, headers=headers),
            paths,
        ))

    assert [response.status_code for response in responses] == [200] * len(paths)
