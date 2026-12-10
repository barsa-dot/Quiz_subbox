from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.quizbox.canteen import IST, seed_canteen, seed_workplace_demo
from backend.quizbox.canteen_seed import main as seed_demo
from backend.quizbox.database import connect, initialize_database
from backend.quizbox.main import app
from backend.quizbox.seed import seed as seed_quizbox

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("QUIZBOX_DATABASE", str(tmp_path / "canteen-test.db"))
    initialize_database()
    seed_quizbox(reset=True)
    with connect() as connection:
        seed_canteen(connection, reset=True)


def sign_in(username: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/canteen/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def restaurant_plan(restaurant_id: int) -> tuple[dict, dict]:
    response = client.get("/api/canteen/restaurants")
    assert response.status_code == 200
    restaurant = next(
        item for item in response.json()["restaurants"] if item["id"] == restaurant_id
    )
    return restaurant, restaurant["plan"]


def buy_pass(headers: dict[str, str], plan_id: int, key: str = "demo-pass-key-0001") -> dict:
    response = client.post(
        "/api/canteen/passes",
        headers=headers,
        json={"plan_id": plan_id, "idempotency_key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def purchase_restaurant(headers: dict[str, str], restaurant_id: int, key: str = "demo-pass-key-0001") -> dict:
    _, plan = restaurant_plan(restaurant_id)
    return buy_pass(headers, plan["id"], key)


def test_simple_demo_lists_one_kitchen_and_assigns_its_operator_to_workplace(monkeypatch) -> None:
    _, second_plan = restaurant_plan(2)
    monkeypatch.setattr("sys.argv", ["canteen_seed", "--simple-demo", "--workplace-demo"])
    seed_demo()

    restaurants = client.get("/api/canteen/restaurants").json()["restaurants"]
    assert [restaurant["name"] for restaurant in restaurants] == ["Copper Kettle Kitchen"]
    customer = sign_in("customer@midnight.test", "customer123")
    assert client.post(
        "/api/canteen/passes",
        headers=customer,
        json={"plan_id": second_plan["id"], "idempotency_key": "hidden-restaurant-plan"},
    ).status_code == 404

    kitchen = sign_in("copper@midnight.test", "restaurant123")
    deliveries = client.get("/api/canteen/dashboard", headers=kitchen).json()["workplace_packing_list"]
    path = f"/api/canteen/kitchen/bookings/{deliveries[0]['id']}/status"
    other_operator = sign_in("nightowl@midnight.test", "restaurant123")
    assert client.post(path, headers=other_operator, json={"status": "packing"}).status_code == 404
    assert client.post(path, headers=kitchen, json={"status": "packing"}).status_code == 200


def test_coordinator_can_add_a_kitchen_with_live_portion_counts(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["canteen_seed", "--simple-demo"])
    seed_demo()
    customer = sign_in("customer@midnight.test", "customer123")
    coordinator = sign_in("coordinator@midnight.test", "coordinator123")
    path = "/api/canteen/coordinator/kitchens"
    payload = {
        "name": "Midtown Kitchen",
        "pickup_location": "3 Station Road",
        "email": "midtown@midnight.test",
        "password": "midtown-test-password",
    }
    assert client.post(path, headers=customer, json=payload).status_code == 403
    created = client.post(path, headers=coordinator, json=payload)
    assert created.status_code == 201, created.text
    assert client.post(path, headers=coordinator, json=payload).status_code == 409
    kitchen_id = created.json()["id"]
    operator = sign_in(payload["email"], payload["password"])
    dish = client.post("/api/canteen/restaurant/menu", headers=operator, json={"name": "Wrap"}).json()
    plan = client.post("/api/canteen/restaurant/plans", headers=operator, json={
        "name": "Wrap pass", "price_cents": 5000, "included_meals": 5, "validity_days": 7,
    }).json()
    tomorrow = (datetime.now(IST) + timedelta(days=1)).replace(hour=23, minute=0, second=0, microsecond=0)
    response = client.post("/api/canteen/restaurant/slots", headers=operator, json={
        "shift_date": tomorrow.date().isoformat(),
        "stock_per_dish": 2,
        "breaks": [{"service_at": tomorrow.isoformat(), "location": payload["pickup_location"], "capacity": 10}],
    })
    assert response.status_code == 200, response.text
    restaurant, _ = restaurant_plan(kitchen_id)
    slot = restaurant["slots"][0]["id"]
    assert restaurant["slots"][0]["dishes"][0]["remaining"] == 2
    for username in ("customer@midnight.test", "customer2@midnight.test"):
        headers = sign_in(username, "customer123")
        buy_pass(headers, plan["id"])
        booked = client.post("/api/canteen/bookings", headers=headers, json={"slot_id": slot, "dish_id": dish["id"]})
        assert booked.status_code == 201, booked.text
        if username == "customer@midnight.test":
            assert restaurant_plan(kitchen_id)[0]["slots"][0]["dishes"][0]["remaining"] == 1
    assert restaurant_plan(kitchen_id)[0]["slots"][0]["dishes"][0]["remaining"] == 0
    booking_id = booked.json()["booking"]["id"]
    assert client.post(f"/api/canteen/bookings/{booking_id}/cancel", headers=headers).status_code == 200
    assert restaurant_plan(kitchen_id)[0]["slots"][0]["dishes"][0]["remaining"] == 1


def test_quantity_stock_and_coordinator_emergency_controls() -> None:
    customer = sign_in("customer@midnight.test", "customer123")
    coordinator = sign_in("coordinator@midnight.test", "coordinator123")
    restaurant, plan = restaurant_plan(1)
    first, second = restaurant["slots"][:2]
    dish_id = first["dishes"][0]["id"]
    with connect() as connection:
        connection.execute(
            "UPDATE slot_stock SET available_portions = 10 WHERE slot_id IN (?, ?) AND dish_id = ?",
            (first["id"], second["id"], dish_id),
        )
    buy_pass(customer, plan["id"])
    base = "/api/canteen/coordinator/kitchens/1"
    availability = f"{base}/availability"
    dish = f"{base}/dishes/{dish_id}"
    order = {"slot_id": first["id"], "dish_id": dish_id, "quantity": 2}

    assert client.patch(availability, headers=customer, json={"closed": True}).status_code == 403
    assert client.patch(availability, headers=coordinator, json={"closed": True}).status_code == 200
    assert restaurant_plan(1)[0]["closed"] is True
    assert restaurant_plan(1)[0]["slots"] == []
    assert client.post("/api/canteen/bookings", headers=customer, json=order).status_code == 409
    assert client.patch(availability, headers=coordinator, json={"closed": False}).status_code == 200
    assert client.patch(dish, headers=coordinator, json={"available": False}).status_code == 200
    assert all(d["id"] != dish_id for d in restaurant_plan(1)[0]["dishes"])
    assert client.post("/api/canteen/bookings", headers=customer, json=order).status_code == 404
    assert client.patch(dish, headers=coordinator, json={"available": True}).status_code == 200

    def stock(index):
        return next(d["remaining"] for d in restaurant_plan(1)[0]["slots"][index]["dishes"] if d["id"] == dish_id)

    booked = client.post("/api/canteen/bookings", headers=customer, json=order)
    assert booked.status_code == 201, booked.text
    assert booked.json()["remaining_meals"] == 3
    assert booked.json()["booking"]["quantity"] == 2
    assert stock(0) == 8
    booking_url = f"/api/canteen/bookings/{booked.json()['booking']['id']}"
    moved = client.post(f"{booking_url}/reschedule", headers=customer, json={"slot_id": second["id"]})
    assert moved.status_code == 200, moved.text
    assert (stock(0), stock(1)) == (10, 8)
    assert client.patch(availability, headers=coordinator, json={"closed": True}).status_code == 200
    assert client.post(f"{booking_url}/cancel", headers=customer).json()["remaining_meals"] == 5
    assert client.patch(availability, headers=coordinator, json={"closed": False}).status_code == 200
    assert stock(1) == 10


def test_seeded_canteen_is_additive_and_restaurant_owners_are_isolated() -> None:
    with connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 7
        assert connection.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM restaurants WHERE owner_account_id IS NOT NULL"
        ).fetchone()[0] == 2

    customer = sign_in("customer@midnight.test", "customer123")
    catalog = client.get("/api/canteen/restaurants").json()["restaurants"]
    assert [item["name"] for item in catalog] == ["Copper Kettle Kitchen", "Night Owl Tiffin House"]
    assert all(item["plan"]["included_meals"] == 5 for item in catalog)
    assert catalog[0]["pickup_location"] != catalog[1]["pickup_location"]
    assert client.get("/api/canteen/dashboard", headers=customer).status_code == 200


def test_workplace_demo_seeding_is_repeatable_and_keeps_quizbox_records() -> None:
    with connect() as connection:
        seed_workplace_demo(connection)
        seed_workplace_demo(connection)
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 7
        assert connection.execute(
            "SELECT COUNT(*) FROM meal_bookings WHERE channel = 'workplace'"
        ).fetchone()[0] == 30
        shift = connection.execute(
            "SELECT shift_id FROM meal_bookings WHERE channel = 'workplace' LIMIT 1"
        ).fetchone()[0]
        counts = connection.execute(
            """
            SELECT s.service_at, COUNT(b.id) AS booked
            FROM service_slots s LEFT JOIN meal_bookings b
                ON b.slot_id = s.id AND b.status != 'cancelled'
            WHERE s.shift_id = ? GROUP BY s.id ORDER BY s.service_at
            """,
            (shift,),
        ).fetchall()
        assert [row["booked"] for row in counts] == [18, 12]
        assert connection.execute(
            "SELECT COUNT(*) FROM canteen_payments WHERE receipt_number = 'MC-W-DEMO-FIVE-WEEK'"
        ).fetchone()[0] == 1


def test_personal_pass_payment_booking_reschedule_cancel_and_retry_are_idempotent() -> None:
    customer = sign_in("customer@midnight.test", "customer123")
    restaurant, plan = restaurant_plan(1)
    paid = buy_pass(customer, plan["id"])
    assert paid["pass"]["initial_meals"] == 5
    assert paid["receipt"]["amount_cents"] == plan["price_cents"]
    retry = buy_pass(customer, plan["id"])
    assert retry["replayed"] is True
    assert retry["pass"]["id"] == paid["pass"]["id"]
    assert retry["receipt"]["receipt_number"] == paid["receipt"]["receipt_number"]

    slot_11pm, slot_1am = restaurant["slots"][:2]
    assert slot_11pm["shift_date"] == slot_1am["shift_date"]
    assert slot_11pm["shift_id"] == slot_1am["shift_id"]
    assert datetime.fromisoformat(slot_11pm["service_at"]).date() != datetime.fromisoformat(slot_1am["service_at"]).date()
    dish_id = restaurant["dishes"][0]["id"]
    booked = client.post(
        "/api/canteen/bookings",
        headers=customer,
        json={"slot_id": slot_11pm["id"], "dish_id": dish_id},
    )
    assert booked.status_code == 201, booked.text
    booking = booked.json()["booking"]
    assert booked.json()["remaining_meals"] == 4
    moved = client.post(
        f"/api/canteen/bookings/{booking['id']}/reschedule",
        headers=customer,
        json={"slot_id": slot_1am["id"]},
    )
    assert moved.status_code == 200
    assert moved.json()["booking"]["slot_id"] == slot_1am["id"]
    dashboard = client.get("/api/canteen/dashboard", headers=customer).json()
    assert dashboard["passes"][0]["meal_credits"] == 4

    cancelled = client.post(
        f"/api/canteen/bookings/{booking['id']}/cancel", headers=customer
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["remaining_meals"] == 5
    duplicate_cancel = client.post(
        f"/api/canteen/bookings/{booking['id']}/cancel", headers=customer
    )
    assert duplicate_cancel.status_code == 200
    assert duplicate_cancel.json()["remaining_meals"] == 5
    assert duplicate_cancel.json()["replayed"] is True


def test_restaurant_kitchen_status_updates_customer_from_ready_to_rider_delivery() -> None:
    customer = sign_in("customer@midnight.test", "customer123")
    restaurant, plan = restaurant_plan(1)
    buy_pass(customer, plan["id"])
    operator = sign_in("copper@midnight.test", "restaurant123")
    new_dish = client.post(
        "/api/canteen/restaurant/menu",
        headers=operator,
        json={"name": "Tomato wrap", "initial_portions": 4},
    )
    assert new_dish.status_code == 200, new_dish.text
    updated_catalog = client.get("/api/canteen/dashboard", headers=customer).json()["restaurant_catalog"]
    kitchen = next(item for item in updated_catalog if item["id"] == 1)
    assert next(dish for dish in kitchen["slots"][0]["dishes"] if dish["id"] == new_dish.json()["id"])["remaining"] == 4

    pickup = client.post(
        "/api/canteen/bookings",
        headers=customer,
        json={"slot_id": restaurant["slots"][0]["id"], "dish_id": new_dish.json()["id"]},
    ).json()["booking"]
    for status in ("packing", "ready"):
        response = client.post(
            f"/api/canteen/kitchen/bookings/{pickup['id']}/status",
            headers=operator,
            json={"status": status},
        )
        assert response.status_code == 200, response.text
        visible = client.get("/api/canteen/dashboard", headers=customer).json()
        assert next(item for item in visible["bookings"] if item["id"] == pickup["id"])["status"] == status
    collected = client.post(
        f"/api/canteen/bookings/{pickup['id']}/collect", headers=customer
    )
    assert collected.status_code == 200
    assert collected.json()["booking"]["status"] == "collected"

    delivery = client.post(
        "/api/canteen/bookings",
        headers=customer,
        json={"slot_id": restaurant["slots"][2]["id"], "dish_id": restaurant["dishes"][0]["id"]},
    ).json()["booking"]
    for status in ("ready", "dispatched"):
        response = client.post(
            f"/api/canteen/kitchen/bookings/{delivery['id']}/status",
            headers=operator,
            json={"status": status},
        )
        assert response.status_code == 200, response.text
    visible = client.get("/api/canteen/dashboard", headers=customer).json()
    assert next(item for item in visible["bookings"] if item["id"] == delivery["id"])["status"] == "dispatched"
    delivered = client.post(
        f"/api/canteen/bookings/{delivery['id']}/collect", headers=customer
    )
    assert delivered.status_code == 200
    assert delivered.json()["booking"]["status"] == "delivered"


def test_active_pass_rejects_another_restaurant_and_expired_pass() -> None:
    customer = sign_in("customer@midnight.test", "customer123")
    copper, _ = restaurant_plan(1)
    night_owl, _ = restaurant_plan(2)
    pass_result = purchase_restaurant(customer, 1)
    copper_slot = copper["slots"][0]
    night_owl_slot = night_owl["slots"][0]
    wrong_vendor = client.post(
        "/api/canteen/bookings",
        headers=customer,
        json={"slot_id": night_owl_slot["id"], "dish_id": night_owl["dishes"][0]["id"]},
    )
    assert wrong_vendor.status_code == 409

    expires = datetime.fromisoformat(pass_result["pass"]["valid_until"]) + timedelta(seconds=1)
    with connect() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES ('canteen_clock_override', ?)",
            (expires.isoformat(),),
        )
    expired = client.post(
        "/api/canteen/bookings",
        headers=customer,
        json={"slot_id": copper_slot["id"], "dish_id": copper["dishes"][0]["id"]},
    )
    assert expired.status_code == 409


def test_two_customers_cannot_reserve_the_last_portion_and_failed_bookings_do_not_spend_credits() -> None:
    maya = sign_in("customer@midnight.test", "customer123")
    arjun = sign_in("customer2@midnight.test", "customer123")
    restaurant, plan = restaurant_plan(1)
    buy_pass(maya, plan["id"])
    buy_pass(arjun, plan["id"], "customer-two-key-0001")
    slot = restaurant["slots"][0]
    dish_id = restaurant["dishes"][0]["id"]
    with connect() as connection:
        connection.execute(
            "UPDATE service_slots SET capacity = 1 WHERE id = ?", (slot["id"],)
        )
        connection.execute(
            "UPDATE slot_stock SET available_portions = 1 WHERE slot_id = ? AND dish_id = ?",
            (slot["id"], dish_id),
        )
    def book(headers: dict[str, str]) -> int:
        response = client.post(
            "/api/canteen/bookings",
            headers=headers,
            json={"slot_id": slot["id"], "dish_id": dish_id},
        )
        return response.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(book, (maya, arjun)))
    assert sorted(statuses) == [201, 409]
    dashboard_maya = client.get("/api/canteen/dashboard", headers=maya).json()
    dashboard_arjun = client.get("/api/canteen/dashboard", headers=arjun).json()
    assert sum(item["meal_credits"] for item in dashboard_maya["passes"]) + sum(
        item["meal_credits"] for item in dashboard_arjun["passes"]
    ) == 9


def test_restaurant_operator_cannot_read_or_change_another_restaurants_orders() -> None:
    maya = sign_in("customer@midnight.test", "customer123")
    copper, _ = restaurant_plan(1)
    purchase_restaurant(maya, 1)
    booked = client.post(
        "/api/canteen/bookings",
        headers=maya,
        json={"slot_id": copper["slots"][0]["id"], "dish_id": copper["dishes"][0]["id"]},
    ).json()["booking"]
    night_owl_operator = sign_in("nightowl@midnight.test", "restaurant123")
    own_dashboard = client.get("/api/canteen/restaurant/dashboard", headers=night_owl_operator)
    assert own_dashboard.status_code == 200
    assert own_dashboard.json()["restaurant"]["id"] == 2
    assert own_dashboard.json()["orders"] == []
    leaked = client.post(
        f"/api/canteen/kitchen/bookings/{booked['id']}/status",
        headers=night_owl_operator,
        json={"status": "packing"},
    )
    assert leaked.status_code == 404


def test_workplace_purchase_booking_and_kitchen_delivery_remain_operational() -> None:
    coordinator = sign_in("coordinator@midnight.test", "coordinator123")
    employee = sign_in("employee@midnight.test", "employee123")
    kitchen = sign_in("kitchen@midnight.test", "kitchen123")
    board = client.get("/api/canteen/coordinator/board", headers=coordinator).json()
    assert board["workplace"]["name"] == "Harbourlight Support Centre"
    bought = buy_pass(coordinator, board["plans"][0]["id"])
    assert bought["pass"]["channel"] == "workplace"
    slot = next(item for item in board["slots"] if item["service_at"].endswith("23:00:00+05:30"))
    with connect() as connection:
        dish_id = connection.execute(
            "SELECT id FROM menu_dishes WHERE channel = 'workplace' ORDER BY id LIMIT 1"
        ).fetchone()[0]
    booking = client.post(
        "/api/canteen/bookings",
        headers=employee,
        json={"slot_id": slot["id"], "dish_id": dish_id},
    )
    assert booking.status_code == 201
    assert booking.json()["remaining_meals"] == 149
    assert client.get("/api/canteen/kitchen/board", headers=kitchen).json()["packing_list"][0]["channel"] == "workplace"
    booking_id = booking.json()["booking"]["id"]
    packing = client.post(
        f"/api/canteen/kitchen/bookings/{booking_id}/status",
        headers=kitchen,
        json={"status": "packing"},
    )
    assert packing.status_code == 200
    dispatched = client.post(
        f"/api/canteen/kitchen/bookings/{booking_id}/status",
        headers=kitchen,
        json={"status": "dispatched"},
    )
    assert dispatched.status_code == 200
    delivered = client.post(
        f"/api/canteen/kitchen/bookings/{booking_id}/status",
        headers=kitchen,
        json={"status": "delivered"},
    )
    assert delivered.status_code == 200


def _insert_workplace_demo_bookings() -> tuple[dict[str, str], list[int], int, int]:
    coordinator = sign_in("coordinator@midnight.test", "coordinator123")
    board = client.get("/api/canteen/coordinator/board", headers=coordinator).json()
    plan = buy_pass(coordinator, board["plans"][0]["id"], "workplace-plan-demo-0001")
    slots = sorted(
        {item["id"]: item for item in board["slots"]}.values(),
        key=lambda item: item["service_at"],
    )
    first = next(item for item in slots if datetime.fromisoformat(item["service_at"]).hour == 23)
    second = next(
        item for item in slots
        if item["shift_id"] == first["shift_id"] and datetime.fromisoformat(item["service_at"]).hour == 1
    )
    with connect() as connection:
        dish_id = min(
            row[0]
            for row in connection.execute(
                "SELECT id FROM menu_dishes WHERE channel = 'workplace'"
            ).fetchall()
        )
        employee_hash = connection.execute(
            "SELECT password_hash FROM canteen_accounts WHERE username = 'employee@midnight.test'"
        ).fetchone()[0]
        employee_ids = []
        for index in range(30):
            cursor = connection.execute(
                """
                INSERT INTO canteen_accounts(username, password_hash, full_name, role, workplace_id)
                VALUES (?, ?, ?, 'employee', 1)
                """,
                (f"demo-employee-{index:02d}@midnight.test", employee_hash, f"Demo Employee {index:02d}"),
            )
            employee_ids.append(cursor.lastrowid)
        pass_id = plan["pass"]["id"]
        for index, employee_id in enumerate(employee_ids):
            slot_id = first["id"] if index < 18 else second["id"]
            connection.execute(
                """
                INSERT INTO meal_bookings(
                    account_id, pass_id, shift_id, slot_id, dish_id, channel, status, booked_at
                ) VALUES (?, ?, ?, ?, ?, 'workplace', 'booked', ?)
                """,
                (employee_id, pass_id, first["shift_id"], slot_id, dish_id, datetime.now(IST).isoformat()),
            )
        connection.execute("UPDATE service_slots SET capacity = 18 WHERE id IN (?, ?)", (first["id"], second["id"]))
        connection.execute(
            "UPDATE slot_stock SET available_portions = 12 WHERE slot_id = ? AND dish_id = ?",
            (first["id"], dish_id),
        )
        connection.execute(
            "UPDATE slot_stock SET available_portions = 18 WHERE slot_id = ? AND dish_id = ?",
            (second["id"], dish_id),
        )
    return coordinator, employee_ids, first["id"], second["id"]


def test_coordinator_group_move_reconciles_eighteen_and_twelve_into_twelve_and_eighteen() -> None:
    coordinator, employee_ids, first_slot, second_slot = _insert_workplace_demo_bookings()
    with connect() as connection:
        booking_ids = [
            row[0]
            for row in connection.execute(
            "SELECT id FROM meal_bookings WHERE account_id IN ({}) AND slot_id = ? ORDER BY id LIMIT 6".format(
                ",".join("?" for _ in employee_ids)
            ),
            (*employee_ids, first_slot),
            ).fetchall()
        ]
    response = client.post(
        "/api/canteen/coordinator/move",
        headers=coordinator,
        json={"booking_ids": booking_ids, "destination_slot_id": second_slot},
    )
    assert response.status_code == 200, response.text
    counts = {
        row["slot_id"]: row["booked"]
        for row in response.json()["counts"]
    }
    assert counts[first_slot] == 12
    assert counts[second_slot] == 18
    with connect() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM meal_move_audit WHERE to_slot_id = ?", (second_slot,)
        ).fetchone()[0] == 6


def test_coordinator_rejects_all_six_moves_when_destination_has_only_five_spaces() -> None:
    coordinator, employee_ids, first_slot, second_slot = _insert_workplace_demo_bookings()
    with connect() as connection:
        connection.execute("UPDATE service_slots SET capacity = 17 WHERE id = ?", (second_slot,))
        booking_ids = [
            row[0]
            for row in connection.execute(
                "SELECT id FROM meal_bookings WHERE slot_id = ? ORDER BY id LIMIT 6",
                (first_slot,),
            ).fetchall()
        ]
    response = client.post(
        "/api/canteen/coordinator/move",
        headers=coordinator,
        json={"booking_ids": booking_ids, "destination_slot_id": second_slot},
    )
    assert response.status_code == 409
    with connect() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM meal_bookings WHERE slot_id = ?", (first_slot,)
        ).fetchone()[0] == 18
        assert connection.execute(
            "SELECT COUNT(*) FROM meal_bookings WHERE slot_id = ?", (second_slot,)
        ).fetchone()[0] == 12
        assert connection.execute("SELECT COUNT(*) FROM meal_move_audit").fetchone()[0] == 0


def test_five_week_history_includes_zero_booking_employees_and_is_repeatable() -> None:
    coordinator = sign_in("coordinator@midnight.test", "coordinator123")
    board = client.get("/api/canteen/coordinator/board", headers=coordinator).json()
    purchased = buy_pass(coordinator, board["plans"][0]["id"], "history-plan-demo-0001")
    shift_slots = {}
    for slot in board["slots"]:
        shift_slots.setdefault(slot["shift_id"], []).append(slot)
    first_shift = min(shift_slots.values(), key=lambda items: items[0]["shift_date"])
    shift_date = datetime.fromisoformat(first_shift[0]["shift_date"] + "T12:00:00").date()
    week_start = shift_date - timedelta(days=shift_date.weekday())
    ordered_shifts = sorted(shift_slots.values(), key=lambda items: items[0]["shift_date"])[:5]
    with connect() as connection:
        employee = connection.execute(
            "SELECT id FROM canteen_accounts WHERE username = 'employee@midnight.test'"
        ).fetchone()[0]
        dish_id = connection.execute(
            "SELECT id FROM menu_dishes WHERE channel = 'workplace' ORDER BY id LIMIT 1"
        ).fetchone()[0]
        for index, shift in enumerate(ordered_shifts[:2]):
            slot = min(shift, key=lambda item: item["service_at"])
            connection.execute(
                """
                INSERT INTO meal_bookings(account_id, pass_id, shift_id, slot_id, dish_id, channel, status, booked_at)
                VALUES (?, ?, ?, ?, ?, 'workplace', ?, ?)
                """,
                (employee, purchased["pass"]["id"], slot["shift_id"], slot["id"], dish_id, "delivered" if index == 0 else "booked", datetime.now(IST).isoformat()),
            )
        last_service = max(
            datetime.fromisoformat(slot["service_at"])
            for shift in ordered_shifts for slot in shift
        )
        connection.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES ('canteen_clock_override', ?)",
            ((last_service + timedelta(minutes=5)).isoformat(),),
        )
    response = client.post(
        "/api/canteen/coordinator/history",
        headers=coordinator,
        json={"week_start": week_start.isoformat()},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    employee_report = next(item for item in report["employees"] if item["employee"]["id"] == employee)
    assert employee_report["reserved_meals"] == 2
    assert employee_report["delivered_meals"] == 1
    assert employee_report["outstanding_deliveries"] == 1
    assert [(slot["reserved"], slot["delivered"]) for slot in report["workplace_totals_by_slot"]] == [(1, 1), (1, 0)]
    assert len(employee_report["weekly_breakdown"]) == 5
    zero_report = next(item for item in report["employees"] if item["employee"]["name"] == "Dev Patel")
    assert zero_report["reserved_meals"] == zero_report["delivered_meals"] == 0
    assert all(week["reserved_meals"] == 0 for week in zero_report["weekly_breakdown"])
    retry = client.post(
        "/api/canteen/coordinator/history",
        headers=coordinator,
        json={"week_start": week_start.isoformat()},
    )
    assert retry.status_code == 200
    assert retry.json() == report
    employee_headers = sign_in("employee@midnight.test", "employee123")
    personal = client.get("/api/canteen/employee/history", headers=employee_headers)
    assert personal.status_code == 200
    assert len(personal.json()["reports"]) == 1
    assert client.get(
        "/api/canteen/employee/history",
        headers=sign_in("dev@midnight.test", "employee123"),
    ).json()["reports"][0]["reserved_meals"] == 0


def test_restaurant_operator_can_manage_own_menu_plan_and_slot_stock_only() -> None:
    copper = sign_in("copper@midnight.test", "restaurant123")
    night_owl = sign_in("nightowl@midnight.test", "restaurant123")
    dashboard = client.get("/api/canteen/dashboard", headers=copper)
    assert dashboard.status_code == 200
    assert dashboard.json()["restaurant"]["id"] == 1
    dish = client.post(
        "/api/canteen/restaurant/menu",
        headers=copper,
        json={"name": "Demo khichdi", "description": "A warm rice and lentil bowl."},
    )
    assert dish.status_code == 200
    slot = client.get("/api/canteen/restaurant/dashboard", headers=copper).json()["slots"][0]
    stock = client.post(
        "/api/canteen/restaurant/stock",
        headers=copper,
        json={"slot_id": slot["id"], "dish_id": dish.json()["id"], "available_portions": 7},
    )
    assert stock.status_code == 200
    denied = client.post(
        "/api/canteen/restaurant/stock",
        headers=night_owl,
        json={"slot_id": slot["id"], "dish_id": dish.json()["id"], "available_portions": 20},
    )
    assert denied.status_code == 404
    assert client.get("/api/canteen/restaurant/dashboard", headers=night_owl).json()["dishes"]
