from contextlib import closing
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.quizbox.cycles import TIMEZONE
from backend.quizbox.database import connect, initialize_database
from backend.quizbox.main import app
from backend.quizbox.quizzes import process_due_quizzes
from backend.quizbox.seed import seed

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("QUIZBOX_DATABASE", str(tmp_path / "delivery-test.db"))
    initialize_database()
    seed(reset=True)


def sign_in(username: str, password: str) -> dict[str, str]:
    response = client.post("/api/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def create_cycle(weighted: bool = False) -> dict:
    admin = sign_in("admin@quizbox.test", "admin123")
    teacher = sign_in("teacher@quizbox.test", "teacher123")
    pending = client.post("/api/admin/subscription", headers=admin, json={}).json()
    client.post(f"/api/admin/subscriptions/{pending['id']}/simulate-payment", headers=admin)
    start_date = (datetime.now(TIMEZONE).date() + timedelta(days=2)).isoformat()
    payload = {
        "start_date": start_date,
        "release_time": "09:00",
        "deadline_days": 6,
        "packs": [
            {
                "topic": f"Week {week} · Computing",
                "questions": [
                    {
                        "prompt": f"Week {week}, question {question_index + 1}",
                        "topic": f"Topic {question_index + 1}",
                        "choices": ["One", "Two", "Three", "Four"],
                        "correct_index": 1,
                        "points": points,
                    }
                    for question_index, points in enumerate([3, 2, 2, 2, 1] if weighted else [10])
                ],
            }
            for week in range(1, 6)
        ],
    }
    response = client.post("/api/teacher/cycles", headers=teacher, json=payload)
    assert response.status_code == 201, response.text
    return {"teacher": teacher, "schedule": response.json()["schedule"]}


def set_clock(value: str) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES ('clock_override', ?)",
            (value,),
        )


def test_release_submission_scoring_and_close_summary_are_persistent_and_idempotent() -> None:
    cycle = create_cycle()
    student = sign_in("anaya@quizbox.test", "student123")
    teacher = cycle["teacher"]
    first = cycle["schedule"][0]

    set_clock((datetime_from_iso(first["opens_at"]) - timedelta(minutes=1)).isoformat())
    assert tick()["opened"] == 0
    dashboard = client.get("/api/student/dashboard", headers=student).json()
    assert dashboard["weeks"][0]["status"] == "upcoming"

    set_clock(first["opens_at"])
    assert tick()["opened"] == 1
    quiz_id = dashboard["weeks"][0]["quiz_id"]
    quiz_response = client.get(f"/api/student/quizzes/{quiz_id}", headers=student)
    assert quiz_response.status_code == 200
    question = quiz_response.json()["questions"][0]
    assert "correct_index" not in question
    submission_payload = {"answers": [{"question_id": question["id"], "selected_index": 1}]}
    submitted = client.post(
        f"/api/student/quizzes/{quiz_id}/submit",
        headers=student,
        json=submission_payload,
    )
    assert submitted.status_code == 200
    assert submitted.json()["points_earned"] == 10
    assert client.post(
        f"/api/student/quizzes/{quiz_id}/submit",
        headers=student,
        json=submission_payload,
    ).status_code == 409

    roster = client.get("/api/teacher/roster", headers=teacher).json()
    anaya = next(item for item in roster["students"] if item["roll_number"] == "CS2401")
    assert anaya["weeks"][0]["status"] == "submitted_early"
    assert anaya["marks_possible"] == 0
    assert anaya["grade_percent"] is None

    set_clock(first["deadline_at"])
    assert tick()["closed"] == 1
    assert tick() == {"opened": 0, "closed": 0}
    roster = client.get("/api/teacher/roster", headers=teacher).json()
    anaya = next(item for item in roster["students"] if item["roll_number"] == "CS2401")
    zoya = next(item for item in roster["students"] if item["roll_number"] == "CS2405")
    assert (anaya["marks_earned"], anaya["marks_possible"], anaya["grade_percent"]) == (10, 10, 100)
    assert zoya["weeks"][0]["status"] == "missed"
    notifications = client.get("/api/teacher/notifications", headers=teacher).json()["notifications"]
    assert len(notifications) == 1
    assert "1 of 5 submitted" in notifications[0]["message"]


def test_students_cannot_open_another_sections_quiz() -> None:
    cycle = create_cycle()
    teacher = cycle["teacher"]
    admin = sign_in("admin@quizbox.test", "admin123")
    with closing(connect()) as connection:
        connection.execute("INSERT INTO departments(id, name) VALUES (2, 'Other department')")
        connection.execute("INSERT INTO sections(id, department_id, name) VALUES (2, 2, 'Other section')")
        connection.execute(
            """
            INSERT INTO users(username, password_hash, full_name, role, department_id, section_id, roll_number)
            SELECT 'outsider@quizbox.test', password_hash, 'Outside Student', 'student', 2, 2, 'OS0001'
            FROM users WHERE username = 'anaya@quizbox.test'
            """
        )
        outsider_id = connection.execute(
            "SELECT id FROM users WHERE username = 'outsider@quizbox.test'"
        ).fetchone()[0]
        connection.commit()
    outsider = sign_in("outsider@quizbox.test", "student123")
    set_clock(cycle["schedule"][0]["opens_at"])
    tick()
    with connect() as connection:
        quiz_id = connection.execute("SELECT id FROM quizzes ORDER BY id LIMIT 1").fetchone()[0]
    assert client.get(f"/api/student/quizzes/{quiz_id}", headers=outsider).status_code == 404
    assert client.get("/api/teacher/roster", headers=admin).status_code == 403
    assert client.get("/api/teacher/roster", headers=teacher).status_code == 200
    assert client.get(f"/api/teacher/students/{outsider_id}", headers=teacher).status_code == 404


def test_five_week_reports_match_readme_and_include_all_absent_students() -> None:
    cycle = create_cycle(weighted=True)
    teacher = cycle["teacher"]
    anaya = sign_in("anaya@quizbox.test", "student123")
    rohan = sign_in("rohan@quizbox.test", "student123")
    meera = sign_in("meera@quizbox.test", "student123")
    kabir = sign_in("kabir@quizbox.test", "student123")
    zoya = sign_in("zoya@quizbox.test", "student123")
    rohan_choices = [
        [1, 1, 1, 0, 1],
        [1, 1, 1, 0, 0],
        None,
        [1, 1, 1, 1, 0],
        [1, 1, 0, 0, 1],
    ]

    for week_index, scheduled_week in enumerate(cycle["schedule"]):
        set_clock(scheduled_week["opens_at"])
        tick()
        with closing(connect()) as connection:
            quiz_id = connection.execute(
                "SELECT id FROM quizzes WHERE week_number = ?", (week_index + 1,)
            ).fetchone()[0]
        quiz = client.get(f"/api/student/quizzes/{quiz_id}", headers=rohan).json()
        questions = quiz["questions"]

        def submit(headers: dict[str, str], selected: list[int]) -> None:
            response = client.post(
                f"/api/student/quizzes/{quiz_id}/submit",
                headers=headers,
                json={
                    "answers": [
                        {"question_id": question["id"], "selected_index": selected[index]}
                        for index, question in enumerate(questions)
                    ]
                },
            )
            assert response.status_code == 200, response.text

        submit(anaya, [1] * len(questions))
        if rohan_choices[week_index] is not None:
            submit(rohan, rohan_choices[week_index])
        if week_index == 0:
            submit(meera, [1, 1, 0, 0, 1])
        submit(kabir, [0] * len(questions))
        set_clock(scheduled_week["deadline_at"])
        tick()

    teacher_roster = client.get("/api/teacher/roster", headers=teacher).json()
    student_ids = {row["roll_number"]: row["id"] for row in teacher_roster["students"]}
    rohan_profile = client.get(
        f"/api/teacher/students/{student_ids['CS2402']}", headers=teacher
    ).json()
    assert rohan_profile["report_ready"] is True
    report = rohan_profile["report"]
    assert report["completion"] == {"submitted": 4, "total": 5, "percent": 80.0}
    assert report["grade"] == {"earned": 30, "possible": 50, "percent": 60.0}
    assert report["attempted_average"] == {"earned": 30, "possible": 40, "percent": 75.0}
    assert [week["marks_earned"] for week in report["weekly_results"]] == [8, 7, 0, 9, 6]
    assert report["weekly_results"][2]["status"] == "missed"
    assert sum(topic["earned"] for topic in report["topic_marks"]) == 30
    assert sum(topic["possible"] for topic in report["topic_marks"]) == 50

    zoya_profile = client.get(
        f"/api/teacher/students/{student_ids['CS2405']}", headers=teacher
    ).json()["report"]
    assert zoya_profile["completion"] == {"submitted": 0, "total": 5, "percent": 0.0}
    assert zoya_profile["grade"] == {"earned": 0, "possible": 50, "percent": 0.0}
    assert zoya_profile["attempted_average"] == {"earned": 0, "possible": 0, "percent": None}
    assert all(week["status"] == "missed" for week in zoya_profile["weekly_results"])

    kabir_profile = client.get(
        f"/api/teacher/students/{student_ids['CS2404']}", headers=teacher
    ).json()["report"]
    assert kabir_profile["completion"]["submitted"] == 5
    assert kabir_profile["grade"]["earned"] == 0
    assert all(week["status"] == "submitted" and week["marks_earned"] == 0 for week in kabir_profile["weekly_results"])

    assert tick() == {"opened": 0, "closed": 0}
    with closing(connect()) as connection:
        assert connection.execute("SELECT COUNT(*) FROM student_reports").fetchone()[0] == 5
        assert connection.execute(
            "SELECT COUNT(*) FROM notifications WHERE kind = 'cycle_report'"
        ).fetchone()[0] == 1


def datetime_from_iso(value: str):
    return datetime.fromisoformat(value)


def tick() -> dict[str, int]:
    with closing(connect()) as connection:
        return process_due_quizzes(connection)
