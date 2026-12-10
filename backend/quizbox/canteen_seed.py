import argparse

from .canteen import seed_canteen, seed_workplace_demo
from .database import connect, initialize_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed fictional Midnight Canteen demo accounts and menus.")
    parser.add_argument("--reset-canteen", action="store_true", help="Reset canteen demo data without deleting other app data.")
    parser.add_argument("--workplace-demo", action="store_true", help="Add an active pass and the 18/12 thirty-booking coordinator demo.")
    arguments = parser.parse_args()
    initialize_database()
    with connect() as connection:
        seed_canteen(connection, reset=arguments.reset_canteen)
        if arguments.workplace_demo:
            seed_workplace_demo(connection)
    print("Midnight Canteen demo accounts, menus, plans and pickup slots are ready.")
    if arguments.workplace_demo:
        print("The 30-booking workplace demo is ready (18 at 11 PM, 12 at 1 AM).")


if __name__ == "__main__":
    main()
