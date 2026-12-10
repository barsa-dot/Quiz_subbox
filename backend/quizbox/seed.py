from .database import connect, initialize_database
from .security import hash_password


def seed(reset: bool = False) -> None:
    initialize_database()
    with connect() as connection:
        if reset:
            connection.execute("DELETE FROM notifications")
            connection.execute("DELETE FROM student_reports")
            connection.execute("DELETE FROM quiz_summaries")
            connection.execute("DELETE FROM quiz_submissions")
            connection.execute("DELETE FROM quiz_questions")
            connection.execute("DELETE FROM quizzes")
            connection.execute("DELETE FROM cycle_students")
            connection.execute("DELETE FROM quiz_cycles")
            connection.execute("DELETE FROM payment_receipts")
            connection.execute("DELETE FROM subscriptions")
            connection.execute("DELETE FROM app_settings")
            connection.execute("DELETE FROM sessions")
            connection.execute("DELETE FROM users")
            connection.execute("DELETE FROM sections")
            connection.execute("DELETE FROM departments")
        connection.execute(
            "INSERT OR IGNORE INTO departments(id, name) VALUES (1, 'Northbridge University · Computing')"
        )
        connection.execute(
            "INSERT OR IGNORE INTO sections(id, department_id, name) VALUES (1, 1, 'BSc Computer Science · Year 2')"
        )
        accounts = [
            ("admin", "admin@quizbox.test", "Nisha Rao", 1, None, None),
            ("teacher", "teacher@quizbox.test", "Dr. Arjun Mehta", 1, 1, None),
            ("student", "anaya@quizbox.test", "Anaya Sharma", 1, 1, "CS2401"),
            ("student", "rohan@quizbox.test", "Rohan Kapoor", 1, 1, "CS2402"),
            ("student", "meera@quizbox.test", "Meera Iyer", 1, 1, "CS2403"),
            ("student", "kabir@quizbox.test", "Kabir Shah", 1, 1, "CS2404"),
            ("student", "zoya@quizbox.test", "Zoya Fernandes", 1, 1, "CS2405"),
        ]
        for role, username, name, department_id, section_id, roll_number in accounts:
            password = "admin123" if role == "admin" else "teacher123" if role == "teacher" else "student123"
            connection.execute(
                """
                INSERT OR IGNORE INTO users(
                    username, password_hash, full_name, role, department_id, section_id, roll_number
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (username, hash_password(password), name, role, department_id, section_id, roll_number),
            )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Create QuizBox's fictional demo accounts.")
    parser.add_argument("--reset", action="store_true", help="Replace the existing local demo data.")
    arguments = parser.parse_args()
    seed(reset=arguments.reset)
    print("QuizBox demo accounts are ready.")
