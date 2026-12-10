import os
import logging
from datetime import datetime, timedelta
from pathlib import Path


def _signin(client, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/login", json={"username": username, "password": password})
    if response.status_code != 200:
        raise RuntimeError(f"Could not sign in demo account {username}: {response.text}")
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _set_clock(database, value: str) -> None:
    with database() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES ('clock_override', ?)",
            (value,),
        )


def run_demo() -> None:
    os.environ.setdefault(
        "QUIZBOX_DATABASE",
        str(Path(__file__).resolve().parents[1] / "quizbox-demo.db"),
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    from fastapi.testclient import TestClient

    from . import main
    from .cycles import TIMEZONE
    from .database import connect, database_path, initialize_database
    from .seed import seed
    from .worker import run_once

    initialize_database()
    seed(reset=True)
    with TestClient(main.app) as client:
        admin = _signin(client, "admin@quizbox.test", "admin123")
        teacher = _signin(client, "teacher@quizbox.test", "teacher123")
        payment = client.post("/api/admin/subscription", headers=admin, json={})
        if payment.status_code != 201:
            raise RuntimeError(f"Could not start demo subscription: {payment.text}")
        activated = client.post(
            f"/api/admin/subscriptions/{payment.json()['id']}/simulate-payment",
            headers=admin,
        )
        if activated.status_code != 200:
            raise RuntimeError(f"Could not complete simulated payment: {activated.text}")
        print(f"Simulated payment recorded: {activated.json()['receipt']['receipt_number']}")

        question_data = [
            ("Arrays", "What is the first index in a zero-indexed array?", ["-1", "0", "1", "n"]),
            ("Algorithms", "What is binary search's time complexity?", ["O(n)", "O(log n)", "O(n^2)", "O(1)"]),
            ("Databases", "Which SQL clause filters rows before grouping?", ["ORDER BY", "WHERE", "HAVING", "LIMIT"]),
            ("Web security", "Which protocol protects HTTP traffic?", ["FTP", "TLS", "SMTP", "DNS"]),
            ("Operating systems", "Which component selects the next process for the CPU?", ["I/O controller", "CPU scheduler", "page table", "compiler"]),
        ]
        question_points = [3, 2, 2, 2, 1]
        start_date = (datetime.now(TIMEZONE).date() + timedelta(days=2)).isoformat()
        cycle_payload = {
            "start_date": start_date,
            "release_time": "09:00",
            "deadline_days": 6,
            "packs": [
                {
                    "topic": f"Computing foundations - Week {week}",
                    "questions": [
                        {
                            "prompt": prompt,
                            "topic": topic,
                            "choices": choices,
                            "correct_index": 1,
                            "points": question_points[index],
                        }
                        for index, (topic, prompt, choices) in enumerate(question_data)
                    ],
                }
                for week in range(1, 6)
            ],
        }
        created = client.post("/api/teacher/cycles", headers=teacher, json=cycle_payload)
        if created.status_code != 201:
            raise RuntimeError(f"Could not create demo quiz cycle: {created.text}")
        cycle = created.json()

        accounts = {
            "anaya@quizbox.test": _signin(client, "anaya@quizbox.test", "student123"),
            "rohan@quizbox.test": _signin(client, "rohan@quizbox.test", "student123"),
            "meera@quizbox.test": _signin(client, "meera@quizbox.test", "student123"),
            "kabir@quizbox.test": _signin(client, "kabir@quizbox.test", "student123"),
        }
        rohan_answers = [[1, 1, 1, 0, 1], [1, 1, 1, 0, 0], None, [1, 1, 1, 1, 0], [1, 1, 0, 0, 1]]
        print("Advancing the simulated clock through the five weekly delivery windows:")
        for week_index, scheduled_week in enumerate(cycle["schedule"]):
            _set_clock(connect, scheduled_week["opens_at"])
            opened = run_once()
            if opened["opened"] != 1:
                raise RuntimeError(f"Week {week_index + 1} did not open exactly once.")
            quiz_id = client.get("/api/student/dashboard", headers=accounts["rohan@quizbox.test"]).json()["weeks"][week_index]["quiz_id"]
            quiz = client.get(f"/api/student/quizzes/{quiz_id}", headers=accounts["rohan@quizbox.test"])
            if quiz.status_code != 200:
                raise RuntimeError(f"Week {week_index + 1} quiz was not available: {quiz.text}")
            questions = quiz.json()["questions"]

            def submit(username: str, selected: list[int]) -> None:
                response = client.post(
                    f"/api/student/quizzes/{quiz_id}/submit",
                    headers=accounts[username],
                    json={
                        "answers": [
                            {"question_id": question["id"], "selected_index": selected[index]}
                            for index, question in enumerate(questions)
                        ]
                    },
                )
                if response.status_code != 200:
                    raise RuntimeError(f"{username} could not submit week {week_index + 1}: {response.text}")

            submit("anaya@quizbox.test", [1] * 5)
            if rohan_answers[week_index] is not None:
                submit("rohan@quizbox.test", rohan_answers[week_index])
            if week_index in (0, 2):
                submit("meera@quizbox.test", [1, 1, 0, 0, 1])
            submit("kabir@quizbox.test", [0] * 5)
            _set_clock(connect, scheduled_week["deadline_at"])
            closed = run_once()
            if closed["closed"] != 1:
                raise RuntimeError(f"Week {week_index + 1} did not close exactly once.")
            mark = "missed" if rohan_answers[week_index] is None else sum(
                points for points, selected in zip(question_points, rohan_answers[week_index]) if selected == 1
            )
            print(f"  Week {week_index + 1}: opened, submitted, closed | Rohan {mark}")

        roster = client.get("/api/teacher/roster", headers=teacher).json()
        rohan = next(student for student in roster["students"] if student["roll_number"] == "CS2402")
        profile_response = client.get(f"/api/teacher/students/{rohan['id']}", headers=teacher)
        if profile_response.status_code != 200:
            raise RuntimeError(f"Could not read final Rohan report: {profile_response.text}")
        report = profile_response.json()["report"]
        expected = {
            "completion": {"submitted": 4, "total": 5, "percent": 80.0},
            "grade": {"earned": 30, "possible": 50, "percent": 60.0},
            "attempted_average": {"earned": 30, "possible": 40, "percent": 75.0},
        }
        for key, value in expected.items():
            if report[key] != value:
                raise RuntimeError(f"Five-week example mismatch in {key}: {report[key]} != {value}")
        zoya = next(student for student in roster["students"] if student["roll_number"] == "CS2405")
        absent = client.get(f"/api/teacher/students/{zoya['id']}", headers=teacher).json()["report"]
        if absent["completion"]["submitted"] != 0 or absent["grade"] != {
            "earned": 0, "possible": 50, "percent": 0.0
        }:
            raise RuntimeError("The all-absent student's report does not match the expected zero marks.")
        if run_once() != {"opened": 0, "closed": 0}:
            raise RuntimeError("A worker restart duplicated a quiz close event.")
        with connect() as connection:
            reports_count = connection.execute("SELECT COUNT(*) FROM student_reports").fetchone()[0]
            report_notifications = connection.execute(
                "SELECT COUNT(*) FROM notifications WHERE kind = 'cycle_report'"
            ).fetchone()[0]
        if reports_count != 5 or report_notifications != 1:
            raise RuntimeError("Final reports or their notification were duplicated or missing.")

        print(f"Final report verified: 4 of 5 submitted; 30 of 50 marks (60%).")
        print("All-absent report verified: 0 of 5 submitted; 0 of 50 marks (0%).")
        print("Anaya completed all five; Meera completed some; Kabir submitted zero marks; Zoya attempted none.")
        print(f"One five-week report per student and one teacher report notification are saved in {database_path()}.")


if __name__ == "__main__":
    run_demo()
