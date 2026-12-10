import secrets
import sqlite3
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel, Field

from .database import get_db, initialize_database
from .security import hash_password, require_role, token_digest, verify_password

initialize_database()
app = FastAPI(title="QuizBox API", version="1.0.0")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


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
def student_dashboard(user: dict[str, Any] = Depends(require_role("student"))) -> dict[str, Any]:
    return {
        "student": {"name": user["full_name"], "roll_number": user["roll_number"]},
        "section": user["section_name"],
        "weeks": [],
    }


@app.get("/api/teacher/roster")
def teacher_roster(
    user: dict[str, Any] = Depends(require_role("teacher")),
    connection=Depends(get_db),
) -> dict[str, Any]:
    rows = connection.execute(
        """
        SELECT id, full_name, roll_number
        FROM users
        WHERE role = 'student' AND section_id = ?
        ORDER BY full_name COLLATE NOCASE
        """,
        (user["section_id"],),
    ).fetchall()
    return {"section": user["section_name"], "students": [dict(row) for row in rows]}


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
def admin_dashboard(user: dict[str, Any] = Depends(require_role("admin"))) -> dict[str, Any]:
    return {
        "department": user["department_name"],
        "subscription": {"status": "inactive", "sections": []},
    }
