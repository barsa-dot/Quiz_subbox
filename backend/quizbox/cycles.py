import json
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

TIMEZONE = ZoneInfo("Asia/Kolkata")
TIMEZONE_NAME = "Asia/Kolkata"


def build_schedule(start_date: str, release_time: str, deadline_days: int) -> list[dict[str, str]]:
    try:
        first_date = date.fromisoformat(start_date)
        local_time = time.fromisoformat(release_time)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Enter a valid start date and release time.") from error
    if local_time.tzinfo is not None:
        raise HTTPException(status_code=422, detail="Release time must be local Asia/Kolkata time.")
    if not 1 <= deadline_days <= 6:
        raise HTTPException(status_code=422, detail="Each weekly quiz must remain open for 1 to 6 days.")

    now = datetime.now(TIMEZONE)
    schedule: list[dict[str, str]] = []
    for week in range(5):
        opens_at = datetime.combine(
            first_date + timedelta(days=7 * week), local_time, tzinfo=TIMEZONE
        )
        deadline_at = opens_at + timedelta(days=deadline_days)
        if opens_at <= now:
            raise HTTPException(
                status_code=422,
                detail="The first release must be scheduled in the future.",
            )
        schedule.append({
            "week": str(week + 1),
            "opens_at": opens_at.isoformat(),
            "deadline_at": deadline_at.isoformat(),
            "opens_label": opens_at.strftime("%a, %d %b %Y · %I:%M %p"),
            "deadline_label": deadline_at.strftime("%a, %d %b %Y · %I:%M %p"),
        })
    return schedule


def active_subscription(
    connection: sqlite3.Connection, department_id: int
) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT id, plan_name, amount_cents, status
        FROM subscriptions
        WHERE department_id = ? AND status = 'active'
        ORDER BY activated_at DESC, id DESC
        LIMIT 1
        """,
        (department_id,),
    ).fetchone()


def create_cycle(
    connection: sqlite3.Connection,
    teacher: dict[str, Any],
    start_date: str,
    release_time: str,
    deadline_days: int,
    packs: list[dict[str, Any]],
) -> dict[str, Any]:
    if teacher["section_id"] is None:
        raise HTTPException(status_code=403, detail="No section is assigned to this teacher.")
    subscription = active_subscription(connection, teacher["department_id"])
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An active department subscription is required.")
    if len(packs) != 5:
        raise HTTPException(status_code=422, detail="A cycle must contain exactly five weekly quiz packs.")

    schedule = build_schedule(start_date, release_time, deadline_days)
    normalized_packs: list[tuple[str, list[dict[str, Any]], int]] = []
    for index, pack in enumerate(packs):
        topic = pack["topic"].strip()
        questions = pack["questions"]
        if not topic or not questions:
            raise HTTPException(status_code=422, detail=f"Week {index + 1} needs a topic and at least one question.")
        max_points = 0
        normalized_questions = []
        for question_index, question in enumerate(questions):
            prompt = question["prompt"].strip()
            question_topic = question["topic"].strip()
            choices = [choice.strip() for choice in question["choices"]]
            correct_index = question["correct_index"]
            points = question["points"]
            if not prompt or not question_topic or any(not choice for choice in choices):
                raise HTTPException(status_code=422, detail=f"Week {index + 1}, question {question_index + 1} has an empty field.")
            if correct_index >= len(choices):
                raise HTTPException(status_code=422, detail=f"Week {index + 1}, question {question_index + 1} has an invalid answer key.")
            normalized_questions.append({
                "prompt": prompt,
                "topic": question_topic,
                "choices": choices,
                "correct_index": correct_index,
                "points": points,
            })
            max_points += points
        normalized_packs.append((topic, normalized_questions, max_points))

    with connection:
        cursor = connection.execute(
            """
            INSERT INTO quiz_cycles(section_id, teacher_id, subscription_id, timezone)
            VALUES (?, ?, ?, ?)
            """,
            (teacher["section_id"], teacher["id"], subscription["id"], TIMEZONE_NAME),
        )
        cycle_id = cursor.lastrowid
        students = connection.execute(
            """
            SELECT id, full_name, roll_number FROM users
            WHERE role = 'student' AND section_id = ?
            ORDER BY id
            """,
            (teacher["section_id"],),
        ).fetchall()
        for student in students:
            connection.execute(
                """
                INSERT INTO cycle_students(cycle_id, student_id, roll_number, student_name)
                VALUES (?, ?, ?, ?)
                """,
                (cycle_id, student["id"], student["roll_number"], student["full_name"]),
            )

        for week_index, (pack, dates) in enumerate(zip(normalized_packs, schedule), start=1):
            topic, questions, max_points = pack
            quiz_cursor = connection.execute(
                """
                INSERT INTO quizzes(cycle_id, week_number, topic, opens_at, deadline_at, max_points)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cycle_id, week_index, topic, dates["opens_at"], dates["deadline_at"], max_points),
            )
            quiz_id = quiz_cursor.lastrowid
            for position, question in enumerate(questions, start=1):
                connection.execute(
                    """
                    INSERT INTO quiz_questions(
                        quiz_id, position, prompt, topic, choices_json, correct_index, points
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        quiz_id,
                        position,
                        question["prompt"],
                        question["topic"],
                        json.dumps(question["choices"]),
                        question["correct_index"],
                        question["points"],
                    ),
                )
    return {
        "id": cycle_id,
        "section_id": teacher["section_id"],
        "section_name": teacher["section_name"],
        "roster_size": len(students),
        "timezone": TIMEZONE_NAME,
        "schedule": schedule,
    }
