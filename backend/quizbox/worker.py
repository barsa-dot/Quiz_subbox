import argparse
import logging
import time

from .database import connect, initialize_database
from .quizzes import process_due_quizzes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def run_once() -> dict[str, int]:
    initialize_database()
    with connect() as connection:
        counts = process_due_quizzes(connection)
    if counts["opened"] or counts["closed"]:
        logging.info("Quiz scheduler: %s opened, %s closed.", counts["opened"], counts["closed"])
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Run QuizBox's persistent quiz schedule worker.")
    parser.add_argument("--once", action="store_true", help="Process due quizzes once and exit.")
    parser.add_argument("--interval", type=int, default=15, help="Seconds between schedule checks.")
    arguments = parser.parse_args()
    if arguments.interval < 1:
        parser.error("--interval must be at least one second.")
    if arguments.once:
        run_once()
        return
    logging.info("Quiz schedule worker started (checking every %s seconds).", arguments.interval)
    while True:
        run_once()
        time.sleep(arguments.interval)


if __name__ == "__main__":
    main()
