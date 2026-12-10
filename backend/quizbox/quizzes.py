import json
import sqlite3
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status

from .cycles import TIMEZONE


def current_time(connection: sqlite3.Connection) -> datetime:
    row = connection.execute(
        "SELECT value FROM app_settings WHERE key = 'clock_override'"
    ).fetchone()
    if row is None:
        return datetime.now(TIMEZONE)
    value = datetime.fromisoformat(row["value"])
    return value.replace(tzinfo=TIMEZONE) if value.tzinfo is None else value.astimezone(TIMEZONE)


def quiz_status(
    quiz: sqlite3.Row, submission: sqlite3.Row | None, now: datetime
) -> str:
    if submission is not None:
        return "submitted"
    if now < datetime.fromisoformat(quiz["opens_at"]):
        return "upcoming"
    if now < datetime.fromisoformat(quiz["deadline_at"]):
        return "open"
    return "missed"


def student_dashboard_data(
    connection: sqlite3.Connection, student: dict[str, Any]
) -> dict[str, Any]:
    now = current_time(connection)
    cycle = connection.execute(
        """
        SELECT c.id, s.name AS section_name FROM quiz_cycles c
        JOIN sections s ON s.id = c.section_id
        JOIN cycle_students cs ON cs.cycle_id = c.id
        WHERE cs.student_id = ?
        ORDER BY c.id DESC LIMIT 1
        """,
        (student["id"],),
    ).fetchone()
    weeks = []
    if cycle:
        quizzes = connection.execute(
            "SELECT * FROM quizzes WHERE cycle_id = ? ORDER BY week_number",
            (cycle["id"],),
        ).fetchall()
        for quiz in quizzes:
            submission = connection.execute(
                "SELECT points_earned, max_points, submitted_at FROM quiz_submissions WHERE quiz_id = ? AND student_id = ?",
                (quiz["id"], student["id"]),
            ).fetchone()
            status_value = quiz_status(quiz, submission, now)
            weeks.append({
                "quiz_id": quiz["id"],
                "week_number": quiz["week_number"],
                "topic": quiz["topic"],
                "opens_at": quiz["opens_at"],
                "deadline_at": quiz["deadline_at"],
                "max_points": quiz["max_points"],
                "status": status_value,
                "submitted_early": bool(
                    submission and now < datetime.fromisoformat(quiz["deadline_at"])
                ),
                "submission": dict(submission) if submission else None,
            })
    return {
        "student": {"name": student["full_name"], "roll_number": student["roll_number"]},
        "section": cycle["section_name"] if cycle else student["section_name"],
        "weeks": weeks,
    }


def get_open_quiz(
    connection: sqlite3.Connection, quiz_id: int, student: dict[str, Any]
) -> dict[str, Any]:
    quiz = connection.execute(
        """
        SELECT q.* FROM quizzes q
        JOIN cycle_students cs ON cs.cycle_id = q.cycle_id
        WHERE q.id = ? AND cs.student_id = ?
        """,
        (quiz_id, student["id"]),
    ).fetchone()
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    now = current_time(connection)
    submission = connection.execute(
        "SELECT id FROM quiz_submissions WHERE quiz_id = ? AND student_id = ?",
        (quiz_id, student["id"]),
    ).fetchone()
    if quiz_status(quiz, submission, now) != "open":
        raise HTTPException(status_code=409, detail="This quiz is not open for submissions.")
    questions = connection.execute(
        """
        SELECT id, position, prompt, topic, choices_json, points
        FROM quiz_questions WHERE quiz_id = ? ORDER BY position
        """,
        (quiz_id,),
    ).fetchall()
    return {
        "quiz_id": quiz["id"],
        "week_number": quiz["week_number"],
        "topic": quiz["topic"],
        "deadline_at": quiz["deadline_at"],
        "max_points": quiz["max_points"],
        "questions": [
            {
                "id": question["id"],
                "position": question["position"],
                "prompt": question["prompt"],
                "topic": question["topic"],
                "choices": json.loads(question["choices_json"]),
                "points": question["points"],
            }
            for question in questions
        ],
    }


def submit_quiz(
    connection: sqlite3.Connection,
    quiz_id: int,
    student: dict[str, Any],
    submitted_answers: list[dict[str, int]],
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        quiz = connection.execute(
            """
            SELECT q.* FROM quizzes q
            JOIN cycle_students cs ON cs.cycle_id = q.cycle_id
            WHERE q.id = ? AND cs.student_id = ?
            """,
            (quiz_id, student["id"]),
        ).fetchone()
        if quiz is None:
            raise HTTPException(status_code=404, detail="Quiz not found.")
        now = current_time(connection)
        if quiz_status(quiz, None, now) != "open":
            raise HTTPException(status_code=409, detail="The quiz is not accepting submissions.")
        if connection.execute(
            "SELECT 1 FROM quiz_submissions WHERE quiz_id = ? AND student_id = ?",
            (quiz_id, student["id"]),
        ).fetchone():
            raise HTTPException(status_code=409, detail="This quiz has already been submitted.")

        questions = connection.execute(
            """
            SELECT id, correct_index, points FROM quiz_questions
            WHERE quiz_id = ? ORDER BY position
            """,
            (quiz_id,),
        ).fetchall()
        question_ids = {question["id"] for question in questions}
        answers_by_id = {answer["question_id"]: answer["selected_index"] for answer in submitted_answers}
        if len(answers_by_id) != len(submitted_answers) or set(answers_by_id) != question_ids:
            raise HTTPException(status_code=422, detail="Answer every question exactly once before submitting.")
        if any(
            answer_index < 0
            or answer_index >= len(json.loads(connection.execute(
                "SELECT choices_json FROM quiz_questions WHERE id = ?", (question_id,)
            ).fetchone()["choices_json"]))
            for question_id, answer_index in answers_by_id.items()
        ):
            raise HTTPException(status_code=422, detail="One or more selected choices are invalid.")
        earned = sum(
            question["points"]
            for question in questions
            if answers_by_id[question["id"]] == question["correct_index"]
        )
        answer_payload = [
            {"question_id": question_id, "selected_index": answers_by_id[question_id]}
            for question_id in sorted(answers_by_id)
        ]
        connection.execute(
            """
            INSERT INTO quiz_submissions(
                quiz_id, student_id, answers_json, points_earned, max_points, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                student["id"],
                json.dumps(answer_payload),
                earned,
                quiz["max_points"],
                now.isoformat(),
            ),
        )
        connection.commit()
        return {
            "quiz_id": quiz_id,
            "status": "submitted",
            "points_earned": earned,
            "max_points": quiz["max_points"],
            "submitted_at": now.isoformat(),
        }
    except HTTPException:
        connection.rollback()
        raise
    except sqlite3.IntegrityError as error:
        connection.rollback()
        raise HTTPException(status_code=409, detail="This quiz has already been submitted.") from error


def process_due_quizzes(connection: sqlite3.Connection) -> dict[str, int]:
    now = current_time(connection)
    now_value = now.isoformat()
    opened = connection.execute(
        """
        UPDATE quizzes SET status = 'open'
        WHERE status = 'scheduled' AND opens_at <= ? AND deadline_at > ?
        """,
        (now_value, now_value),
    ).rowcount
    closed_quizzes = connection.execute(
        """
        SELECT q.id, q.week_number, q.max_points, q.cycle_id, c.teacher_id
        FROM quizzes q JOIN quiz_cycles c ON c.id = q.cycle_id
        WHERE q.status != 'closed' AND q.deadline_at <= ?
        """,
        (now_value,),
    ).fetchall()
    closed = 0
    with connection:
        for quiz in closed_quizzes:
            roster_count = connection.execute(
                "SELECT COUNT(*) FROM cycle_students WHERE cycle_id = ?",
                (quiz["cycle_id"],),
            ).fetchone()[0]
            submission_stats = connection.execute(
                """
                SELECT COUNT(*) AS submitted, COALESCE(SUM(points_earned), 0) AS earned
                FROM quiz_submissions WHERE quiz_id = ?
                """,
                (quiz["id"],),
            ).fetchone()
            possible = quiz["max_points"] * roster_count
            connection.execute("UPDATE quizzes SET status = 'closed' WHERE id = ?", (quiz["id"],))
            connection.execute(
                """
                INSERT OR IGNORE INTO quiz_summaries(
                    quiz_id, submitted_count, roster_count, points_earned, points_possible, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz["id"],
                    submission_stats["submitted"],
                    roster_count,
                    submission_stats["earned"],
                    possible,
                    now_value,
                ),
            )
            message = (
                f"Week {quiz['week_number']} closed: {submission_stats['submitted']} of "
                f"{roster_count} submitted | {submission_stats['earned']} of {possible} class marks."
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO notifications(user_id, quiz_id, kind, message, created_at)
                VALUES (?, ?, 'weekly_summary', ?, ?)
                """,
                (quiz["teacher_id"], quiz["id"], message, now_value),
            )
            closed += 1
        generate_completed_cycle_reports(connection, now_value)
    return {"opened": opened, "closed": closed}


def _build_student_report(
    connection: sqlite3.Connection,
    student: sqlite3.Row,
    quizzes: list[sqlite3.Row],
    generated_at: str,
) -> dict[str, Any]:
    weekly_results = []
    topic_totals: dict[str, dict[str, int]] = {}
    submitted_count = 0
    earned_total = 0
    possible_total = 0
    attempted_earned = 0
    attempted_possible = 0
    for quiz in quizzes:
        submission = connection.execute(
            """
            SELECT points_earned, max_points, answers_json, submitted_at
            FROM quiz_submissions WHERE quiz_id = ? AND student_id = ?
            """,
            (quiz["id"], student["student_id"]),
        ).fetchone()
        answers = {}
        if submission:
            submitted_count += 1
            answers = {
                answer["question_id"]: answer["selected_index"]
                for answer in json.loads(submission["answers_json"])
            }
            attempted_earned += submission["points_earned"]
            attempted_possible += submission["max_points"]
        possible_total += quiz["max_points"]
        points_earned = submission["points_earned"] if submission else 0
        earned_total += points_earned
        weekly_results.append({
            "week_number": quiz["week_number"],
            "topic": quiz["topic"],
            "status": "submitted" if submission else "missed",
            "marks_earned": points_earned,
            "marks_possible": quiz["max_points"],
            "submitted_at": submission["submitted_at"] if submission else None,
        })

        questions = connection.execute(
            "SELECT topic, points, id, correct_index FROM quiz_questions WHERE quiz_id = ?",
            (quiz["id"],),
        ).fetchall()
        for question in questions:
            topic = question["topic"]
            totals = topic_totals.setdefault(topic, {"earned": 0, "possible": 0})
            totals["possible"] += question["points"]
            if answers.get(question["id"]) == question["correct_index"]:
                totals["earned"] += question["points"]

    return {
        "student": {
            "id": student["student_id"],
            "name": student["student_name"],
            "roll_number": student["roll_number"],
        },
        "completion": {
            "submitted": submitted_count,
            "total": 5,
            "percent": round(submitted_count / 5 * 100, 1),
        },
        "grade": {
            "earned": earned_total,
            "possible": possible_total,
            "percent": round(earned_total / possible_total * 100, 1) if possible_total else 0,
        },
        "attempted_average": {
            "earned": attempted_earned,
            "possible": attempted_possible,
            "percent": round(attempted_earned / attempted_possible * 100, 1)
            if attempted_possible
            else None,
        },
        "weekly_results": weekly_results,
        "topic_marks": [
            {"topic": topic, "earned": totals["earned"], "possible": totals["possible"]}
            for topic, totals in sorted(topic_totals.items())
        ],
        "generated_at": generated_at,
    }


def generate_completed_cycle_reports(
    connection: sqlite3.Connection, generated_at: str
) -> int:
    completed_cycles = connection.execute(
        """
        SELECT c.id, c.teacher_id
        FROM quiz_cycles c
        WHERE (SELECT COUNT(*) FROM quizzes q WHERE q.cycle_id = c.id) = 5
          AND (SELECT COUNT(*) FROM quizzes q WHERE q.cycle_id = c.id AND q.status = 'closed') = 5
        ORDER BY c.id
        """
    ).fetchall()
    generated = 0
    for cycle in completed_cycles:
        quizzes = connection.execute(
            "SELECT * FROM quizzes WHERE cycle_id = ? ORDER BY week_number",
            (cycle["id"],),
        ).fetchall()
        students = connection.execute(
            """
            SELECT student_id, student_name, roll_number FROM cycle_students
            WHERE cycle_id = ? ORDER BY student_name COLLATE NOCASE
            """,
            (cycle["id"],),
        ).fetchall()
        for student in students:
            report = _build_student_report(
                connection, student, quizzes, generated_at
            )
            result = connection.execute(
                """
                INSERT OR IGNORE INTO student_reports(cycle_id, student_id, report_json, generated_at)
                VALUES (?, ?, ?, ?)
                """,
                (cycle["id"], student["student_id"], json.dumps(report), generated_at),
            )
            generated += result.rowcount
        if students:
            fifth_quiz = quizzes[-1]
            connection.execute(
                """
                INSERT OR IGNORE INTO notifications(user_id, quiz_id, kind, message, created_at)
                VALUES (?, ?, 'cycle_report', ?, ?)
                """,
                (
                    cycle["teacher_id"],
                    fifth_quiz["id"],
                    f"Five-week reports are ready for {len(students)} students in the section.",
                    generated_at,
                ),
            )
    return generated


def teacher_roster_data(
    connection: sqlite3.Connection, teacher: dict[str, Any]
) -> dict[str, Any]:
    cycle = connection.execute(
        """
        SELECT id FROM quiz_cycles
        WHERE section_id = ? AND teacher_id = ? ORDER BY id DESC LIMIT 1
        """,
        (teacher["section_id"], teacher["id"]),
    ).fetchone()
    if cycle:
        students = connection.execute(
            """
            SELECT cs.student_id AS id, cs.student_name AS full_name, cs.roll_number
            FROM cycle_students cs WHERE cs.cycle_id = ?
            ORDER BY cs.student_name COLLATE NOCASE
            """,
            (cycle["id"],),
        ).fetchall()
    else:
        students = connection.execute(
            """
            SELECT id, full_name, roll_number FROM users
            WHERE role = 'student' AND section_id = ?
            ORDER BY full_name COLLATE NOCASE
            """,
            (teacher["section_id"],),
        ).fetchall()
    now = current_time(connection)
    weeks = []
    quizzes = []
    if cycle:
        quizzes = connection.execute(
            "SELECT * FROM quizzes WHERE cycle_id = ? ORDER BY week_number",
            (cycle["id"],),
        ).fetchall()
        weeks = [
            {
                "week_number": quiz["week_number"],
                "topic": quiz["topic"],
                "opens_at": quiz["opens_at"],
                "deadline_at": quiz["deadline_at"],
                "max_points": quiz["max_points"],
            }
            for quiz in quizzes
        ]

    roster = []
    for student in students:
        student_weeks = []
        completed = 0
        closed_possible = 0
        closed_earned = 0
        for quiz in quizzes:
            submission = connection.execute(
                """
                SELECT points_earned, max_points, submitted_at FROM quiz_submissions
                WHERE quiz_id = ? AND student_id = ?
                """,
                (quiz["id"], student["id"]),
            ).fetchone()
            status_value = quiz_status(quiz, submission, now)
            if submission:
                completed += 1
                if now < datetime.fromisoformat(quiz["deadline_at"]):
                    status_value = "submitted_early"
            deadline_passed = now >= datetime.fromisoformat(quiz["deadline_at"])
            if deadline_passed:
                closed_possible += quiz["max_points"]
                if submission:
                    closed_earned += submission["points_earned"]
            student_weeks.append({
                "week_number": quiz["week_number"],
                "topic": quiz["topic"],
                "status": status_value,
                "marks": submission["points_earned"] if submission else None,
                "max_points": quiz["max_points"],
                "submitted_at": submission["submitted_at"] if submission else None,
            })
        roster.append({
            "id": student["id"],
            "full_name": student["full_name"],
            "roll_number": student["roll_number"],
            "weeks": student_weeks,
            "completion_count": completed,
            "cycle_count": len(quizzes),
            "closed_count": sum(
                now >= datetime.fromisoformat(quiz["deadline_at"]) for quiz in quizzes
            ),
            "marks_earned": closed_earned,
            "marks_possible": closed_possible,
            "grade_percent": round(closed_earned / closed_possible * 100, 1) if closed_possible else None,
        })
    return {
        "section": teacher["section_name"],
        "weeks": weeks,
        "students": roster,
        "next_deadline": next(
            (
                quiz["deadline_at"]
                for quiz in quizzes
                if now < datetime.fromisoformat(quiz["deadline_at"])
            ),
            None,
        ),
    }


def teacher_notifications(
    connection: sqlite3.Connection, user_id: int
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT id, kind, message, created_at, quiz_id
        FROM notifications WHERE user_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def teacher_student_profile(
    connection: sqlite3.Connection,
    teacher: dict[str, Any],
    student_id: int,
) -> dict[str, Any]:
    cycle = connection.execute(
        """
        SELECT id FROM quiz_cycles
        WHERE section_id = ? AND teacher_id = ? ORDER BY id DESC LIMIT 1
        """,
        (teacher["section_id"], teacher["id"]),
    ).fetchone()
    if cycle:
        member = connection.execute(
            """
            SELECT student_id FROM cycle_students
            WHERE cycle_id = ? AND student_id = ?
            """,
            (cycle["id"], student_id),
        ).fetchone()
    else:
        member = connection.execute(
            """
            SELECT id AS student_id FROM users
            WHERE id = ? AND role = 'student' AND section_id = ?
            """,
            (student_id, teacher["section_id"]),
        ).fetchone()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    if cycle:
        report_row = connection.execute(
            """
            SELECT report_json FROM student_reports
            WHERE cycle_id = ? AND student_id = ?
            """,
            (cycle["id"], student_id),
        ).fetchone()
        if report_row:
            return {"report_ready": True, "report": json.loads(report_row["report_json"])}

    student = connection.execute(
        """
        SELECT id, full_name, roll_number FROM users
        WHERE id = ? AND role = 'student'
        """,
        (student_id,),
    ).fetchone()
    live_roster = teacher_roster_data(connection, teacher)
    live_student = next(row for row in live_roster["students"] if row["id"] == student_id)
    return {
        "report_ready": False,
        "student": dict(student),
        "weekly_results": live_student["weeks"],
        "completion": {
            "submitted": live_student["completion_count"],
            "total": live_student["cycle_count"] or 5,
            "percent": round(live_student["completion_count"] / (live_student["cycle_count"] or 5) * 100, 1),
        },
        "grade": {
            "earned": live_student["marks_earned"],
            "possible": live_student["marks_possible"],
            "percent": live_student["grade_percent"],
        },
        "attempted_average": None,
        "topic_marks": [],
    }
