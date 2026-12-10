import os
import sqlite3
from pathlib import Path
from typing import Iterator

from fastapi import Request

DEFAULT_DATABASE = Path(__file__).resolve().parents[1] / "quizbox.db"


def database_path() -> Path:
    return Path(os.environ.get("QUIZBOX_DATABASE", str(DEFAULT_DATABASE))).resolve()


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS sections (
                id INTEGER PRIMARY KEY,
                department_id INTEGER NOT NULL REFERENCES departments(id),
                name TEXT NOT NULL,
                UNIQUE(department_id, name)
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('student', 'teacher', 'admin')),
                department_id INTEGER REFERENCES departments(id),
                section_id INTEGER REFERENCES sections(id),
                roll_number TEXT UNIQUE
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY,
                department_id INTEGER NOT NULL REFERENCES departments(id),
                plan_name TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending', 'active', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                activated_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_subscriptions_department
                ON subscriptions(department_id, status);
            CREATE TABLE IF NOT EXISTS payment_receipts (
                id INTEGER PRIMARY KEY,
                subscription_id INTEGER NOT NULL UNIQUE REFERENCES subscriptions(id),
                receipt_number TEXT NOT NULL UNIQUE,
                amount_cents INTEGER NOT NULL,
                payment_method TEXT NOT NULL,
                paid_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS quiz_cycles (
                id INTEGER PRIMARY KEY,
                section_id INTEGER NOT NULL REFERENCES sections(id),
                teacher_id INTEGER NOT NULL REFERENCES users(id),
                subscription_id INTEGER NOT NULL REFERENCES subscriptions(id),
                timezone TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_cycles_section ON quiz_cycles(section_id);
            CREATE TABLE IF NOT EXISTS cycle_students (
                cycle_id INTEGER NOT NULL REFERENCES quiz_cycles(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES users(id),
                roll_number TEXT NOT NULL,
                student_name TEXT NOT NULL,
                PRIMARY KEY(cycle_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY,
                cycle_id INTEGER NOT NULL REFERENCES quiz_cycles(id) ON DELETE CASCADE,
                week_number INTEGER NOT NULL CHECK(week_number BETWEEN 1 AND 5),
                topic TEXT NOT NULL,
                opens_at TEXT NOT NULL,
                deadline_at TEXT NOT NULL,
                max_points INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK(status IN ('scheduled', 'open', 'closed')),
                UNIQUE(cycle_id, week_number)
            );
            CREATE INDEX IF NOT EXISTS idx_quizzes_schedule ON quizzes(opens_at, deadline_at);
            CREATE TABLE IF NOT EXISTS quiz_questions (
                id INTEGER PRIMARY KEY,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                topic TEXT NOT NULL,
                choices_json TEXT NOT NULL,
                correct_index INTEGER NOT NULL,
                points INTEGER NOT NULL,
                UNIQUE(quiz_id, position)
            );
            CREATE TABLE IF NOT EXISTS quiz_submissions (
                id INTEGER PRIMARY KEY,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(id),
                student_id INTEGER NOT NULL REFERENCES users(id),
                answers_json TEXT NOT NULL,
                points_earned INTEGER NOT NULL,
                max_points INTEGER NOT NULL,
                submitted_at TEXT NOT NULL,
                UNIQUE(quiz_id, student_id)
            );
            CREATE INDEX IF NOT EXISTS idx_submissions_student ON quiz_submissions(student_id, quiz_id);
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS quiz_summaries (
                quiz_id INTEGER PRIMARY KEY REFERENCES quizzes(id),
                submitted_count INTEGER NOT NULL,
                roster_count INTEGER NOT NULL,
                points_earned INTEGER NOT NULL,
                points_possible INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS student_reports (
                id INTEGER PRIMARY KEY,
                cycle_id INTEGER NOT NULL REFERENCES quiz_cycles(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES users(id),
                report_json TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                UNIQUE(cycle_id, student_id)
            );
            CREATE INDEX IF NOT EXISTS idx_reports_cycle ON student_reports(cycle_id);
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                quiz_id INTEGER REFERENCES quizzes(id),
                kind TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, quiz_id, kind)
            );
            CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, created_at DESC);
            """
        )


def get_db_for_tests() -> sqlite3.Connection:
    return connect()
