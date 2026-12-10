import os
import sqlite3
from pathlib import Path
from typing import Iterator

from fastapi import HTTPException, Request

DEFAULT_DATABASE = Path(__file__).resolve().parents[1] / "quizbox.db"


def database_path() -> Path:
    return Path(os.environ.get("QUIZBOX_DATABASE", str(DEFAULT_DATABASE))).resolve()


def connect() -> sqlite3.Connection:
    if url := os.environ.get("TURSO_DATABASE_URL"):
        from .turso_database import Connection

        return Connection(url, os.environ["TURSO_AUTH_TOKEN"])
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    if os.environ.get("VERCEL") and not (
        os.environ.get("TURSO_DATABASE_URL") and os.environ.get("TURSO_AUTH_TOKEN")
    ):
        raise HTTPException(503, "The hosted database is not configured.")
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
            CREATE TABLE IF NOT EXISTS workplaces (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                delivery_point TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS restaurants (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL,
                pickup_location TEXT NOT NULL,
                owner_account_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS canteen_accounts (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN (
                    'employee', 'coordinator', 'kitchen', 'customer', 'restaurant_operator'
                )),
                workplace_id INTEGER REFERENCES workplaces(id),
                restaurant_id INTEGER REFERENCES restaurants(id),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS canteen_sessions (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES canteen_accounts(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_canteen_sessions_account
                ON canteen_sessions(account_id);
            CREATE TABLE IF NOT EXISTS meal_plans (
                id INTEGER PRIMARY KEY,
                channel TEXT NOT NULL CHECK(channel IN ('workplace', 'restaurant')),
                workplace_id INTEGER REFERENCES workplaces(id),
                restaurant_id INTEGER REFERENCES restaurants(id),
                name TEXT NOT NULL,
                price_cents INTEGER NOT NULL CHECK(price_cents > 0),
                included_meals INTEGER NOT NULL CHECK(included_meals > 0),
                validity_days INTEGER NOT NULL CHECK(validity_days > 0),
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                CHECK(
                    (channel = 'workplace' AND workplace_id IS NOT NULL AND restaurant_id IS NULL)
                    OR (channel = 'restaurant' AND restaurant_id IS NOT NULL AND workplace_id IS NULL)
                )
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_workplace_plan
                ON meal_plans(workplace_id, name) WHERE channel = 'workplace';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_restaurant_plan
                ON meal_plans(restaurant_id, name) WHERE channel = 'restaurant';
            CREATE INDEX IF NOT EXISTS idx_meal_plans_vendor
                ON meal_plans(channel, workplace_id, restaurant_id, active);
            CREATE TABLE IF NOT EXISTS meal_passes (
                id INTEGER PRIMARY KEY,
                plan_id INTEGER NOT NULL REFERENCES meal_plans(id),
                buyer_account_id INTEGER NOT NULL REFERENCES canteen_accounts(id),
                channel TEXT NOT NULL CHECK(channel IN ('workplace', 'restaurant')),
                workplace_id INTEGER REFERENCES workplaces(id),
                restaurant_id INTEGER REFERENCES restaurants(id),
                receipt_number TEXT NOT NULL UNIQUE,
                meal_credits INTEGER NOT NULL,
                initial_meals INTEGER NOT NULL,
                valid_from TEXT NOT NULL,
                valid_until TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(id, buyer_account_id)
            );
            CREATE INDEX IF NOT EXISTS idx_meal_passes_buyer
                ON meal_passes(buyer_account_id, channel, valid_until);
            CREATE TABLE IF NOT EXISTS canteen_payments (
                id INTEGER PRIMARY KEY,
                buyer_account_id INTEGER NOT NULL REFERENCES canteen_accounts(id),
                plan_id INTEGER NOT NULL REFERENCES meal_plans(id),
                pass_id INTEGER NOT NULL UNIQUE REFERENCES meal_passes(id),
                idempotency_key TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                receipt_number TEXT NOT NULL UNIQUE,
                payment_method TEXT NOT NULL,
                paid_at TEXT NOT NULL,
                UNIQUE(buyer_account_id, idempotency_key)
            );
            CREATE TABLE IF NOT EXISTS menu_dishes (
                id INTEGER PRIMARY KEY,
                channel TEXT NOT NULL CHECK(channel IN ('workplace', 'restaurant')),
                workplace_id INTEGER REFERENCES workplaces(id),
                restaurant_id INTEGER REFERENCES restaurants(id),
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
                CHECK(
                    (channel = 'workplace' AND workplace_id IS NOT NULL AND restaurant_id IS NULL)
                    OR (channel = 'restaurant' AND restaurant_id IS NOT NULL AND workplace_id IS NULL)
                )
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_workplace_dish
                ON menu_dishes(workplace_id, name) WHERE channel = 'workplace';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_restaurant_dish
                ON menu_dishes(restaurant_id, name) WHERE channel = 'restaurant';
            CREATE TABLE IF NOT EXISTS meal_shifts (
                id INTEGER PRIMARY KEY,
                channel TEXT NOT NULL CHECK(channel IN ('workplace', 'restaurant')),
                workplace_id INTEGER REFERENCES workplaces(id),
                restaurant_id INTEGER REFERENCES restaurants(id),
                shift_date TEXT NOT NULL,
                UNIQUE(channel, workplace_id, restaurant_id, shift_date),
                CHECK(
                    (channel = 'workplace' AND workplace_id IS NOT NULL AND restaurant_id IS NULL)
                    OR (channel = 'restaurant' AND restaurant_id IS NOT NULL AND workplace_id IS NULL)
                )
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_workplace_shift
                ON meal_shifts(workplace_id, shift_date) WHERE channel = 'workplace';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_restaurant_shift
                ON meal_shifts(restaurant_id, shift_date) WHERE channel = 'restaurant';
            CREATE TABLE IF NOT EXISTS service_slots (
                id INTEGER PRIMARY KEY,
                shift_id INTEGER NOT NULL REFERENCES meal_shifts(id),
                service_at TEXT NOT NULL,
                cutoff_at TEXT NOT NULL,
                location TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK(capacity > 0),
                locked_at TEXT,
                UNIQUE(shift_id, service_at)
            );
            CREATE INDEX IF NOT EXISTS idx_slots_service_time ON service_slots(service_at, cutoff_at);
            CREATE TABLE IF NOT EXISTS slot_stock (
                slot_id INTEGER NOT NULL REFERENCES service_slots(id) ON DELETE CASCADE,
                dish_id INTEGER NOT NULL REFERENCES menu_dishes(id),
                available_portions INTEGER NOT NULL CHECK(available_portions >= 0),
                PRIMARY KEY(slot_id, dish_id)
            );
            CREATE TABLE IF NOT EXISTS meal_bookings (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES canteen_accounts(id),
                pass_id INTEGER NOT NULL REFERENCES meal_passes(id),
                shift_id INTEGER NOT NULL REFERENCES meal_shifts(id),
                slot_id INTEGER NOT NULL REFERENCES service_slots(id),
                dish_id INTEGER NOT NULL REFERENCES menu_dishes(id),
                channel TEXT NOT NULL CHECK(channel IN ('workplace', 'restaurant')),
                status TEXT NOT NULL CHECK(status IN (
                    'booked', 'packing', 'dispatched', 'delivered', 'ready', 'collected', 'cancelled'
                )),
                booked_at TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0),
                cancelled_at TEXT,
                credit_restored INTEGER NOT NULL DEFAULT 0 CHECK(credit_restored IN (0, 1))
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_meal_per_shift
                ON meal_bookings(account_id, shift_id)
                WHERE status != 'cancelled';
            CREATE INDEX IF NOT EXISTS idx_bookings_slot_status
                ON meal_bookings(slot_id, status);
            CREATE TABLE IF NOT EXISTS meal_move_audit (
                id INTEGER PRIMARY KEY,
                booking_id INTEGER NOT NULL REFERENCES meal_bookings(id),
                from_slot_id INTEGER NOT NULL REFERENCES service_slots(id),
                to_slot_id INTEGER NOT NULL REFERENCES service_slots(id),
                moved_by INTEGER NOT NULL REFERENCES canteen_accounts(id),
                moved_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meal_history_snapshots (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES canteen_accounts(id),
                workplace_id INTEGER NOT NULL REFERENCES workplaces(id),
                week_start TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                UNIQUE(account_id, workplace_id, week_start)
            );
            """
        )
        migrate_booking_quantity(connection)


def migrate_booking_quantity(connection: sqlite3.Connection) -> None:
    columns = connection.execute("PRAGMA table_info(meal_bookings)").fetchall()
    if not any(column["name"] == "quantity" for column in columns):
        connection.execute(
            "ALTER TABLE meal_bookings ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0)"
        )


def get_db_for_tests() -> sqlite3.Connection:
    return connect()
