import secrets
import sqlite3
from datetime import datetime
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel, Field

from .cycles import TIMEZONE, active_subscription, build_schedule, create_cycle
from .database import get_db, initialize_database
from .quizzes import (
    get_open_quiz,
    process_due_quizzes,
    student_dashboard_data,
    submit_quiz,
    teacher_notifications,
    teacher_roster_data,
)
from .security import require_role, token_digest, verify_password

initialize_database()
app = FastAPI(title="QuizBox API", version="1.0.0")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class SchedulePreviewRequest(BaseModel):
    start_date: str = Field(min_length=10, max_length=10)
    release_time: str = Field(min_length=4, max_length=8)
    deadline_days: int = Field(default=6, ge=1, le=6)


class QuizQuestionInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)
    topic: str = Field(min_length=1, max_length=120)
    choices: list[str] = Field(min_length=2, max_length=6)
    correct_index: int = Field(ge=0, le=5)
    points: int = Field(ge=1, le=100)


class QuizPackInput(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    questions: list[QuizQuestionInput] = Field(min_length=1, max_length=20)


class CycleCreateRequest(SchedulePreviewRequest):
    packs: list[QuizPackInput] = Field(min_length=5, max_length=5)


class QuestionAnswer(BaseModel):
    question_id: int = Field(gt=0)
    selected_index: int = Field(ge=0, le=5)


class QuizSubmissionRequest(BaseModel):
    answers: list[QuestionAnswer] = Field(min_length=1, max_length=20)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/login")
def login(payload: LoginRequest, connection=Depends(get_db)) -> dict[str, Any]:
    row = connection.execute(
        "SELECT id, password_hash FROM users WHERE username = ?", (payload.username.strip(),)
    ).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO sessions(token_hash, user_id) VALUES (?, ?)",
        (token_digest(token), row["id"]),
    )
    connection.commit()
    user = _load_user(connection, row["id"])
    return {"token": token, "user": user}


@app.post("/api/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    user: dict[str, Any] = Depends(require_role("student", "teacher", "admin")),
    connection=Depends(get_db),
    authorization: str | None = Header(default=None),
) -> Response:
    del user
    if authorization and authorization.lower().startswith("bearer "):
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest(authorization[7:]),))
        connection.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _load_user(connection: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    row = connection.execute(
        """
        SELECT u.id, u.username, u.full_name, u.role, u.department_id, u.section_id,
               u.roll_number, d.name AS department_name, s.name AS section_name
        FROM users u
        LEFT JOIN departments d ON d.id = u.department_id
        LEFT JOIN sections s ON s.id = u.section_id
        WHERE u.id = ?
        """,
        (user_id,),
    ).fetchone()
    return dict(row)


@app.get("/api/me")
def me(user: dict[str, Any] = Depends(require_role("student", "teacher", "admin"))) -> dict[str, Any]:
    return user


@app.get("/api/student/dashboard")
def student_dashboard(
    user: dict[str, Any] = Depends(require_role("student")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return student_dashboard_data(connection, user)


@app.get("/api/student/quizzes/{quiz_id}")
def student_quiz(
    quiz_id: int,
    user: dict[str, Any] = Depends(require_role("student")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return get_open_quiz(connection, quiz_id, user)


@app.post("/api/student/quizzes/{quiz_id}/submit")
def student_submit_quiz(
    quiz_id: int,
    payload: QuizSubmissionRequest,
    user: dict[str, Any] = Depends(require_role("student")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return submit_quiz(
        connection,
        quiz_id,
        user,
        [answer.model_dump() for answer in payload.answers],
    )


@app.get("/api/teacher/roster")
def teacher_roster(
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return teacher_roster_data(connection, user)


@app.get("/api/teacher/notifications")
def teacher_notification_list(
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return {"notifications": teacher_notifications(connection, user["id"])}


@app.get("/api/teacher/students/{student_id}")
def teacher_student_profile(
    student_id: int,
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    row = connection.execute(
        """
        SELECT id, full_name, roll_number, section_id
        FROM users
        WHERE id = ? AND role = 'student'
        """,
        (student_id,),
    ).fetchone()
    if row is None or row["section_id"] != user["section_id"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return {"id": row["id"], "name": row["full_name"], "roll_number": row["roll_number"]}


@app.get("/api/admin/dashboard")
def admin_dashboard(
    user: dict[str, Any] = Depends(require_role("admin")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    subscription = connection.execute(
        """
        SELECT id, plan_name, amount_cents, status, created_at, activated_at
        FROM subscriptions
        WHERE department_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (user["department_id"],),
    ).fetchone()
    receipt = None
    sections = []
    if subscription:
        receipt_row = connection.execute(
            """
            SELECT receipt_number, amount_cents, payment_method, paid_at
            FROM payment_receipts WHERE subscription_id = ?
            """,
            (subscription["id"],),
        ).fetchone()
        receipt = dict(receipt_row) if receipt_row else None
        sections = [
            dict(row)
            for row in connection.execute(
                "SELECT id, name FROM sections WHERE department_id = ? ORDER BY name",
                (user["department_id"],),
            ).fetchall()
        ] if subscription["status"] == "active" else []
    return {
        "department": user["department_name"],
        "subscription": dict(subscription) if subscription else {"status": "inactive"},
        "receipt": receipt,
        "sections": sections,
    }


@app.post("/api/admin/subscription", status_code=status.HTTP_201_CREATED)
def create_subscription(
    user: dict[str, Any] = Depends(require_role("admin")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    existing = connection.execute(
        """
        SELECT id, status FROM subscriptions
        WHERE department_id = ? AND status IN ('pending', 'active')
        ORDER BY id DESC LIMIT 1
        """,
        (user["department_id"],),
    ).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail="A pending or active subscription already exists.")
    cursor = connection.execute(
        """
        INSERT INTO subscriptions(department_id, plan_name, amount_cents, status)
        VALUES (?, ?, ?, 'pending')
        """,
        (user["department_id"], "Digital Weekly Quiz Pack · Five Weeks", 299900),
    )
    connection.commit()
    return {"id": cursor.lastrowid, "status": "pending", "amount_cents": 299900}


@app.post("/api/admin/subscriptions/{subscription_id}/simulate-payment")
def simulate_payment(
    subscription_id: int,
    user: dict[str, Any] = Depends(require_role("admin")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    subscription = connection.execute(
        """
        SELECT id, amount_cents, status FROM subscriptions
        WHERE id = ? AND department_id = ?
        """,
        (subscription_id, user["department_id"]),
    ).fetchone()
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    if subscription["status"] != "pending":
        raise HTTPException(status_code=409, detail="Only a pending subscription can be paid.")
    receipt_number = f"QB-{datetime.now(TIMEZONE):%Y%m%d}-{secrets.token_hex(3).upper()}"
    paid_at = datetime.now(TIMEZONE).isoformat()
    with connection:
        connection.execute(
            """
            UPDATE subscriptions SET status = 'active', activated_at = ?
            WHERE id = ? AND department_id = ? AND status = 'pending'
            """,
            (paid_at, subscription_id, user["department_id"]),
        )
        connection.execute(
            """
            INSERT INTO payment_receipts(
                subscription_id, receipt_number, amount_cents, payment_method, paid_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (subscription_id, receipt_number, subscription["amount_cents"], "Simulated UPI", paid_at),
        )
    return {
        "status": "active",
        "receipt": {
            "receipt_number": receipt_number,
            "amount_cents": subscription["amount_cents"],
            "payment_method": "Simulated UPI",
            "paid_at": paid_at,
        },
    }


@app.get("/api/teacher/setup")
def teacher_setup(
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    subscription = active_subscription(connection, user["department_id"])
    section = connection.execute(
        """
        SELECT id, name FROM sections
        WHERE id = ? AND department_id = ?
        """,
        (user["section_id"], user["department_id"]),
    ).fetchone()
    if section is None:
        raise HTTPException(status_code=404, detail="Assigned section not found.")
    return {
        "section": dict(section),
        "subscription": {
            "status": subscription["status"] if subscription else "inactive",
            "plan_name": subscription["plan_name"] if subscription else None,
        },
    }


@app.post("/api/teacher/cycles/preview")
def preview_cycle(
    payload: SchedulePreviewRequest,
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    if active_subscription(connection, user["department_id"]) is None:
        raise HTTPException(status_code=409, detail="An active department subscription is required.")
    return {"timezone": "Asia/Kolkata", "schedule": build_schedule(
        payload.start_date, payload.release_time, payload.deadline_days
    )}


@app.post("/api/teacher/cycles", status_code=status.HTTP_201_CREATED)
def publish_cycle(
    payload: CycleCreateRequest,
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    return create_cycle(
        connection,
        user,
        payload.start_date,
        payload.release_time,
        payload.deadline_days,
        [pack.model_dump() for pack in payload.packs],
    )
