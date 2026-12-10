import argparse

from .canteen import seed_canteen, seed_workplace_demo
from .database import connect, initialize_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed fictional Midnight Canteen demo accounts and menus.")
    parser.add_argument("--reset-canteen", action="store_true", help="Reset canteen demo data without deleting other app data.")
    parser.add_argument("--workplace-demo", action="store_true", help="Add an active pass and the 18/12 thirty-booking coordinator demo.")
    parser.add_argument("--simple-demo", action="store_true", help="Show Copper Kettle and assign its operator to the demo workplace.")
    arguments = parser.parse_args()
    initialize_database()
    with connect() as connection:
        if not arguments.simple_demo or arguments.reset_canteen or not connection.execute(
            "SELECT 1 FROM canteen_accounts WHERE username = 'copper@midnight.test'"
        ).fetchone():
            seed_canteen(connection, reset=arguments.reset_canteen)
        if arguments.simple_demo:
            connection.execute(
                """INSERT OR REPLACE INTO app_settings(key, value)
                   SELECT 'canteen_primary_restaurant', CAST(restaurant_id AS TEXT)
                   FROM canteen_accounts WHERE username = 'copper@midnight.test' AND role = 'restaurant_operator'"""
            )
            connection.execute(
                """UPDATE canteen_accounts SET workplace_id = (
                       SELECT workplace_id FROM canteen_accounts WHERE username = 'coordinator@midnight.test'
                   ) WHERE username = 'copper@midnight.test' AND role = 'restaurant_operator'"""
            )
        if arguments.workplace_demo:
            seed_workplace_demo(connection)
    print("Midnight Canteen demo accounts, menus, plans and pickup slots are ready.")
    if arguments.workplace_demo:
        print("The 30-booking workplace demo is ready (18 at 11 PM, 12 at 1 AM).")


if __name__ == "__main__":
    main()
