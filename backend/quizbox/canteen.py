import json
from collections import Counter
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .database import get_db
from .security import hash_password, token_digest, verify_password

router = APIRouter(prefix="/api/canteen", tags=["canteen"])
food_bearer = HTTPBearer(auto_error=False)
IST = ZoneInfo("Asia/Kolkata")
ACTIVE_BOOKING_STATUSES = ("booked", "packing", "dispatched", "delivered", "ready", "collected")


class CanteenLogin(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class KitchenCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    pickup_location: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=200)


class RestaurantDishRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    initial_portions: int = Field(default=0, ge=0, le=500)


class KitchenAvailabilityRequest(BaseModel):
    closed: bool


class DishAvailabilityRequest(BaseModel):
    available: bool


class PurchaseRequest(BaseModel):
    plan_id: int = Field(gt=0)
    idempotency_key: str = Field(min_length=8, max_length=120)


class BookingRequest(BaseModel):
    slot_id: int = Field(gt=0)
    dish_id: int = Field(gt=0)
    quantity: int = Field(default=1, gt=0, le=500)
    quantity: int = Field(default=1, gt=0, le=500)


class RescheduleRequest(BaseModel):
    slot_id: int = Field(gt=0)


class CancelRequest(BaseModel):
    pass


class BatchMoveRequest(BaseModel):
    booking_ids: list[int] = Field(min_length=1, max_length=200)
    destination_slot_id: int = Field(gt=0)


class StatusRequest(BaseModel):
    status: str


class ClockRequest(BaseModel):
    current_time: datetime


class ServiceBreak(BaseModel):
    service_at: datetime
    location: str = Field(min_length=1, max_length=160)
    capacity: int = Field(gt=0, le=500)


class PublishSlotsRequest(BaseModel):
    shift_date: date
    breaks: list[ServiceBreak] = Field(min_length=1, max_length=8)
    stock_per_dish: int = Field(gt=0, le=500)


class MealHistoryRequest(BaseModel):
    week_start: date


def now_ist(connection: sqlite3.Connection) -> datetime:
    override = connection.execute(
        "SELECT value FROM app_settings WHERE key = 'canteen_clock_override'"
    ).fetchone()
    if override is None:
        return datetime.now(IST)
    value = datetime.fromisoformat(override["value"])
    return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)


def _account_query() -> str:
    return """
        SELECT a.id, a.username, a.full_name, a.role, a.workplace_id,
               w.name AS workplace_name, w.delivery_point,
               a.restaurant_id, r.name AS restaurant_name, r.pickup_location
        FROM canteen_accounts a
        LEFT JOIN workplaces w ON w.id = a.workplace_id
        LEFT JOIN restaurants r ON r.id = a.restaurant_id
    """


def current_canteen_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(food_bearer),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Sign in to your canteen account.")
    row = connection.execute(
        _account_query() + """
        JOIN canteen_sessions s ON s.account_id = a.id
        WHERE s.token_hash = ?
        """,
        (token_digest(credentials.credentials),),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Your canteen session has expired.")
    return dict(row)


def _require_role(user: dict[str, Any], *roles: str) -> None:
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="This account does not have permission for that action.")


def _fail(connection: sqlite3.Connection, error: HTTPException) -> None:
    connection.rollback()
    raise error


def _active_pass(
    connection: sqlite3.Connection,
    user: dict[str, Any],
    channel: str,
    restaurant_id: int | None = None,
) -> sqlite3.Row | None:
    now = now_ist(connection).isoformat()
    if channel == "restaurant":
        return connection.execute(
            """
            SELECT p.*, mp.name AS plan_name FROM meal_passes p
            JOIN meal_plans mp ON mp.id = p.plan_id
            WHERE p.buyer_account_id = ? AND p.channel = 'restaurant'
              AND p.restaurant_id = ? AND p.meal_credits > 0
              AND p.valid_from <= ? AND p.valid_until > ?
            ORDER BY p.valid_until, p.id DESC LIMIT 1
            """,
            (user["id"], restaurant_id, now, now),
        ).fetchone()
    return connection.execute(
        """
        SELECT p.*, mp.name AS plan_name FROM meal_passes p
        JOIN meal_plans mp ON mp.id = p.plan_id
        WHERE p.channel = 'workplace' AND p.workplace_id = ?
          AND p.meal_credits > 0 AND p.valid_from <= ? AND p.valid_until > ?
        ORDER BY p.valid_until, p.id DESC LIMIT 1
        """,
        (user["workplace_id"], now, now),
    ).fetchone()


def _pass_summary(connection: sqlite3.Connection, user: dict[str, Any]) -> list[dict[str, Any]]:
    now = now_ist(connection).isoformat()
    if user["role"] == "employee":
        rows = connection.execute(
            """
            SELECT p.id, p.channel, p.restaurant_id, r.name AS restaurant_name,
                   p.receipt_number, p.meal_credits, p.initial_meals,
                   p.valid_from, p.valid_until, mp.name AS plan_name,
                   CASE WHEN p.valid_from <= ? AND p.valid_until > ? AND p.meal_credits > 0
                        THEN 'active' WHEN p.valid_until <= ? THEN 'expired'
                        ELSE 'used' END AS status
            FROM meal_passes p JOIN meal_plans mp ON mp.id = p.plan_id
            LEFT JOIN restaurants r ON r.id = p.restaurant_id
            WHERE p.channel = 'workplace' AND p.workplace_id = ?
            ORDER BY p.id DESC LIMIT 5
            """,
            (now, now, now, user["workplace_id"]),
        ).fetchall()
    else:
        rows = connection.execute(
            """
            SELECT p.id, p.channel, p.restaurant_id, r.name AS restaurant_name,
                   p.receipt_number, p.meal_credits, p.initial_meals,
                   p.valid_from, p.valid_until, mp.name AS plan_name,
                   CASE WHEN p.valid_from <= ? AND p.valid_until > ? AND p.meal_credits > 0
                        THEN 'active' WHEN p.valid_until <= ? THEN 'expired'
                        ELSE 'used' END AS status
            FROM meal_passes p JOIN meal_plans mp ON mp.id = p.plan_id
            LEFT JOIN restaurants r ON r.id = p.restaurant_id
            WHERE p.buyer_account_id = ? AND p.channel = 'restaurant'
            ORDER BY p.id DESC LIMIT 10
            """,
            (now, now, now, user["id"]),
        ).fetchall()
    return [dict(row) for row in rows]


def _slot_availability(connection: sqlite3.Connection, slot_id: int, dish_id: int) -> dict[str, int]:
    row = connection.execute(
        """
        SELECT s.capacity, st.available_portions,
               (SELECT COALESCE(SUM(b.quantity), 0) FROM meal_bookings b
                WHERE b.slot_id = s.id AND b.status != 'cancelled') AS booked
        FROM service_slots s JOIN slot_stock st ON st.slot_id = s.id AND st.dish_id = ?
        WHERE s.id = ?
        """,
        (dish_id, slot_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="That dish is not available in this service slot.")
    return {
        "slot_capacity": row["capacity"],
        "booked": row["booked"],
        "capacity_remaining": max(0, row["capacity"] - row["booked"]),
        "dish_remaining": row["available_portions"],
        "remaining": min(max(0, row["capacity"] - row["booked"]), row["available_portions"]),
    }


def _slot_record(connection: sqlite3.Connection, slot_id: int) -> sqlite3.Row:
    row = connection.execute(
        """
        SELECT s.*, sh.channel, sh.workplace_id, sh.restaurant_id, sh.shift_date
        FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
        WHERE s.id = ?
        """,
        (slot_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Service slot not found.")
    return row


def _restaurant_closed(connection: sqlite3.Connection, restaurant_id: int) -> bool:
    return connection.execute(
        "SELECT 1 FROM app_settings WHERE key = ?", (f"canteen_closed_restaurant_{restaurant_id}",)
    ).fetchone() is not None


def _assert_slot_open(connection: sqlite3.Connection, slot: sqlite3.Row) -> None:
    now = now_ist(connection)
    cutoff = datetime.fromisoformat(slot["cutoff_at"])
    if slot["locked_at"] is not None or now >= cutoff:
        raise HTTPException(status_code=409, detail="This break slot is locked. Choose another available time.")
    if datetime.fromisoformat(slot["service_at"]) <= now:
        raise HTTPException(status_code=409, detail="This meal service has already started.")


def _check_account_service(user: dict[str, Any], slot: sqlite3.Row) -> None:
    if user["role"] in ("customer", "restaurant_operator"):
        if slot["channel"] != "restaurant" or user["role"] != "customer":
            raise HTTPException(status_code=404, detail="This restaurant service is not available to your account.")
        return
    if user["role"] in ("employee", "coordinator"):
        if slot["channel"] != "workplace" or slot["workplace_id"] != user["workplace_id"]:
            raise HTTPException(status_code=404, detail="This workplace service is not available to your account.")
        return
    raise HTTPException(status_code=403, detail="Your account cannot book a meal.")


def _pass_for_slot(
    connection: sqlite3.Connection, user: dict[str, Any], slot: sqlite3.Row
) -> sqlite3.Row:
    pass_record = _active_pass(
        connection,
        user,
        slot["channel"],
        slot["restaurant_id"],
    )
    if pass_record is None:
        message = (
            "Buy an active restaurant pass before booking."
            if slot["channel"] == "restaurant"
            else "Your workplace coordinator needs to activate a meal plan first."
        )
        raise HTTPException(status_code=409, detail=message)
    return pass_record


def _booking_detail(connection: sqlite3.Connection, booking_id: int) -> dict[str, Any]:
    row = connection.execute(
        """
        SELECT b.id, b.account_id, b.pass_id, b.shift_id, b.slot_id, b.dish_id,
               b.channel, b.status, b.quantity, b.booked_at, b.cancelled_at, b.credit_restored,
               d.name AS dish_name, s.service_at, s.cutoff_at, s.location,
               sh.shift_date, r.name AS restaurant_name, r.pickup_location,
               w.name AS workplace_name, w.delivery_point
        FROM meal_bookings b
        JOIN menu_dishes d ON d.id = b.dish_id
        JOIN service_slots s ON s.id = b.slot_id
        JOIN meal_shifts sh ON sh.id = b.shift_id
        LEFT JOIN restaurants r ON r.id = sh.restaurant_id
        LEFT JOIN workplaces w ON w.id = sh.workplace_id
        WHERE b.id = ?
        """,
        (booking_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Meal booking not found.")
    return dict(row)


@router.post("/login")
def login(payload: CanteenLogin, connection: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    row = connection.execute(
        "SELECT id, password_hash FROM canteen_accounts WHERE username = ?",
        (payload.username.strip().lower(),),
    ).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect canteen username or password.")
    token = secrets.token_urlsafe(32)
    connection.execute(
        "INSERT INTO canteen_sessions(token_hash, account_id) VALUES (?, ?)",
        (token_digest(token), row["id"]),
    )
    connection.commit()
    user = connection.execute(
        _account_query() + "WHERE a.id = ?", (row["id"],)
    ).fetchone()
    return {"token": token, "user": dict(user)}


@router.post("/logout", status_code=204)
def logout(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> Response:
    del user
    if authorization and authorization.lower().startswith("bearer "):
        connection.execute(
            "DELETE FROM canteen_sessions WHERE token_hash = ?",
            (token_digest(authorization[7:]),),
        )
        connection.commit()
    return Response(status_code=204)


@router.get("/me")
def me(user: dict[str, Any] = Depends(current_canteen_user)) -> dict[str, Any]:
    return user


@router.get("/restaurants")
def browse_restaurants(connection: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    now = now_ist(connection).isoformat()
    restaurants = connection.execute(
        """
        SELECT r.id, r.name, r.description, r.pickup_location,
               mp.id AS plan_id, mp.name AS plan_name, mp.price_cents,
               mp.included_meals, mp.validity_days,
               EXISTS (SELECT 1 FROM app_settings WHERE key = 'canteen_closed_restaurant_' || r.id) AS closed
        FROM restaurants r JOIN meal_plans mp ON mp.restaurant_id = r.id
        WHERE r.owner_account_id IS NOT NULL AND mp.active = 1
          AND (r.id = COALESCE(
              (SELECT CAST(value AS INTEGER) FROM app_settings WHERE key = 'canteen_primary_restaurant'),
              r.id
          ) OR EXISTS (
              SELECT 1 FROM app_settings WHERE key = 'canteen_listed_restaurant_' || r.id
          ))
        ORDER BY r.name, mp.id
        """
    ).fetchall()
    result = []
    now_date = now_ist(connection).date()
    for restaurant in restaurants:
        dishes = connection.execute(
            "SELECT id, name, description FROM menu_dishes WHERE restaurant_id = ? AND active = 1 ORDER BY name",
            (restaurant["id"],),
        ).fetchall()
        slots = [] if restaurant["closed"] else connection.execute(
            """
            SELECT s.id, s.shift_id, s.service_at, s.cutoff_at, s.location, sh.shift_date
            FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
            WHERE sh.restaurant_id = ? AND s.service_at > ? AND s.cutoff_at > ?
              AND s.locked_at IS NULL
            ORDER BY s.service_at LIMIT 12
            """,
            (restaurant["id"], now, now),
        ).fetchall()
        dishes_by_slot = {slot["id"]: [] for slot in slots}
        if dishes_by_slot:
            placeholders = ", ".join("?" for _ in dishes_by_slot)
            inventory = connection.execute(
                f"""
                SELECT s.id AS slot_id, d.id AS id, d.name AS name,
                       MAX(0, MIN(st.available_portions, s.capacity -
                           (SELECT COALESCE(SUM(b.quantity), 0) FROM meal_bookings b
                            WHERE b.slot_id = s.id AND b.status != 'cancelled'))) AS remaining
                FROM service_slots s
                JOIN slot_stock st ON st.slot_id = s.id
                JOIN menu_dishes d ON d.id = st.dish_id
                WHERE s.id IN ({placeholders}) AND d.active = 1
                ORDER BY d.name
                """,
                tuple(dishes_by_slot),
            ).fetchall()
            for row in inventory:
                dishes_by_slot[row["slot_id"]].append({
                    "id": row["id"], "name": row["name"], "remaining": row["remaining"],
                })
        result.append({
            "id": restaurant["id"],
            "name": restaurant["name"],
            "description": restaurant["description"],
            "pickup_location": restaurant["pickup_location"],
            "closed": bool(restaurant["closed"]),
            "plan": {
                "id": restaurant["plan_id"],
                "name": restaurant["plan_name"],
                "price_cents": restaurant["price_cents"],
                "included_meals": restaurant["included_meals"],
                "validity_days": restaurant["validity_days"],
                "valid_from_preview": now_date.isoformat(),
                "valid_until_preview": (now_date + timedelta(days=restaurant["validity_days"])).isoformat(),
            },
            "dishes": [dict(row) for row in dishes],
            "slots": [{**dict(slot), "dishes": dishes_by_slot[slot["id"]]} for slot in slots],
        })
    return {"restaurants": result}


def _workplace_catalog(connection: sqlite3.Connection, workplace_id: int) -> dict[str, Any]:
    now = now_ist(connection).isoformat()
    workplace = connection.execute(
        "SELECT id, name, delivery_point FROM workplaces WHERE id = ?", (workplace_id,)
    ).fetchone()
    slots = connection.execute(
        """
        SELECT s.id, s.shift_id, s.service_at, s.cutoff_at, s.location, s.capacity,
               sh.shift_date
        FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
        WHERE sh.channel = 'workplace' AND sh.workplace_id = ?
          AND s.service_at > ? AND s.cutoff_at > ? AND s.locked_at IS NULL
        ORDER BY s.service_at LIMIT 16
        """,
        (workplace_id, now, now),
    ).fetchall()
    result_slots = []
    for slot in slots:
        dishes = connection.execute(
            """
            SELECT d.id, d.name, d.description,
                   MAX(0, MIN(st.available_portions, s.capacity -
                       (SELECT COUNT(*) FROM meal_bookings b
                        WHERE b.slot_id = s.id AND b.status != 'cancelled'))) AS remaining
            FROM slot_stock st JOIN menu_dishes d ON d.id = st.dish_id
            JOIN service_slots s ON s.id = st.slot_id
            WHERE st.slot_id = ? AND d.active = 1
            ORDER BY d.name
            """,
            (slot["id"],),
        ).fetchall()
        result_slots.append({**dict(slot), "dishes": [dict(row) for row in dishes]})
    return {"workplace": dict(workplace) if workplace else None, "slots": result_slots}


@router.get("/dashboard")
def dashboard(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    role = user["role"]
    result: dict[str, Any] = {
        "user": user,
        "passes": _pass_summary(connection, user) if role in ("customer", "employee", "coordinator") else [],
    }
    if role in ("customer", "employee"):
        bookings = connection.execute(
            """
            SELECT b.id, b.status, b.channel, b.booked_at, b.pass_id, b.slot_id, b.shift_id, b.dish_id, b.quantity,
                   d.name AS dish_name, s.service_at, s.cutoff_at, s.location, sh.shift_date,
                   r.name AS restaurant_name, r.pickup_location, w.name AS workplace_name,
                   w.delivery_point
            FROM meal_bookings b JOIN menu_dishes d ON d.id = b.dish_id
            JOIN service_slots s ON s.id = b.slot_id
            JOIN meal_shifts sh ON sh.id = b.shift_id
            LEFT JOIN restaurants r ON r.id = sh.restaurant_id
            LEFT JOIN workplaces w ON w.id = sh.workplace_id
            WHERE b.account_id = ? ORDER BY s.service_at DESC LIMIT 30
            """,
            (user["id"],),
        ).fetchall()
        result["bookings"] = [dict(row) for row in bookings]
        result["workplace_plan"] = None
        if role == "employee":
            result["workplace_plan"] = dict(_active_pass(connection, user, "workplace") or {})
            result["workplace_catalog"] = _workplace_catalog(connection, user["workplace_id"])
        result["restaurant_catalog"] = browse_restaurants(connection)["restaurants"] if role == "customer" else []
    elif role == "coordinator":
        coordinator_data = _coordinator_board(connection, user)
        result.update(coordinator_data)
        result["team_bookings"] = coordinator_data["bookings"]
        result["kitchens"] = list(_coordinator_kitchens(connection).values())
    elif role == "kitchen":
        result["packing_list"] = _kitchen_list(connection, user)
    elif role == "restaurant_operator":
        result.update(_restaurant_dashboard(connection, user))
        if user["workplace_id"] is not None:
            result["workplace_packing_list"] = [
                item for item in _kitchen_list(connection, user) if item["channel"] == "workplace"
            ]
    return result


@router.get("/workplace/catalog")
def workplace_catalog(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "employee", "coordinator", "kitchen")
    return _workplace_catalog(connection, user["workplace_id"])


@router.post("/passes", status_code=201)
def purchase_pass(
    payload: PurchaseRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    plan = connection.execute(
        """SELECT * FROM meal_plans WHERE id = ? AND active = 1
           AND (channel = 'workplace' OR restaurant_id = COALESCE(
               (SELECT CAST(value AS INTEGER) FROM app_settings WHERE key = 'canteen_primary_restaurant'),
               restaurant_id
           ) OR EXISTS (
               SELECT 1 FROM app_settings WHERE key = 'canteen_listed_restaurant_' || meal_plans.restaurant_id
           ))""",
        (payload.plan_id,),
    ).fetchone()
    if plan is None:
        raise HTTPException(status_code=404, detail="This meal plan is no longer available.")
    if plan["channel"] == "restaurant":
        _require_role(user, "customer")
        vendor_name = connection.execute(
            "SELECT name FROM restaurants WHERE id = ?", (plan["restaurant_id"],)
        ).fetchone()["name"]
        receipt_prefix = "MC-R"
    else:
        _require_role(user, "coordinator")
        if plan["workplace_id"] != user["workplace_id"]:
            raise HTTPException(status_code=404, detail="That workplace plan is not available to your account.")
        vendor_name = connection.execute(
            "SELECT name FROM workplaces WHERE id = ?", (plan["workplace_id"],)
        ).fetchone()["name"]
        receipt_prefix = "MC-W"

    connection.execute("BEGIN IMMEDIATE")
    try:
        previous = connection.execute(
            """
            SELECT p.* FROM canteen_payments pay JOIN meal_passes p ON p.id = pay.pass_id
            WHERE pay.buyer_account_id = ? AND pay.idempotency_key = ?
            """,
            (user["id"], payload.idempotency_key),
        ).fetchone()
        if previous:
            connection.commit()
            payment = connection.execute(
                """
                SELECT amount_cents, receipt_number, payment_method, paid_at
                FROM canteen_payments WHERE buyer_account_id = ? AND idempotency_key = ?
                """,
                (user["id"], payload.idempotency_key),
            ).fetchone()
            return {"pass": dict(previous), "receipt": dict(payment), "replayed": True}
        if plan["channel"] == "restaurant" and _restaurant_closed(connection, plan["restaurant_id"]):
            raise HTTPException(409, "This kitchen is temporarily closed.")
        now = now_ist(connection)
        valid_until = now + timedelta(days=plan["validity_days"])
        receipt_number = f"{receipt_prefix}-{now:%Y%m%d}-{secrets.token_hex(3).upper()}"
        cursor = connection.execute(
            """
            INSERT INTO meal_passes(
                plan_id, buyer_account_id, channel, workplace_id, restaurant_id,
                receipt_number, meal_credits, initial_meals, valid_from, valid_until, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan["id"], user["id"], plan["channel"], plan["workplace_id"],
                plan["restaurant_id"], receipt_number, plan["included_meals"],
                plan["included_meals"], now.isoformat(), valid_until.isoformat(),
                now.isoformat(),
            ),
        )
        pass_id = cursor.lastrowid
        connection.execute(
            """
            INSERT INTO canteen_payments(
                buyer_account_id, plan_id, pass_id, idempotency_key, amount_cents,
                receipt_number, payment_method, paid_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'Simulated payment', ?)
            """,
            (
                user["id"], plan["id"], pass_id, payload.idempotency_key,
                plan["price_cents"], receipt_number, now.isoformat(),
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        previous = connection.execute(
            """
            SELECT p.* FROM canteen_payments pay JOIN meal_passes p ON p.id = pay.pass_id
            WHERE pay.buyer_account_id = ? AND pay.idempotency_key = ?
            """,
            (user["id"], payload.idempotency_key),
        ).fetchone()
        payment = connection.execute(
            """
            SELECT amount_cents, receipt_number, payment_method, paid_at FROM canteen_payments
            WHERE buyer_account_id = ? AND idempotency_key = ?
            """,
            (user["id"], payload.idempotency_key),
        ).fetchone()
        if previous and payment:
            return {"pass": dict(previous), "receipt": dict(payment), "replayed": True}
        raise HTTPException(status_code=409, detail="The payment could not be completed. Please try again.")
    meal_pass = connection.execute("SELECT * FROM meal_passes WHERE id = ?", (pass_id,)).fetchone()
    payment = connection.execute(
        """
        SELECT amount_cents, receipt_number, payment_method, paid_at FROM canteen_payments
        WHERE buyer_account_id = ? AND idempotency_key = ?
        """,
        (user["id"], payload.idempotency_key),
    ).fetchone()
    return {
        "pass": {**dict(meal_pass), "vendor_name": vendor_name, "status": "active"},
        "receipt": dict(payment),
        "replayed": False,
    }


@router.post("/bookings", status_code=201)
def create_booking(
    payload: BookingRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        slot = _slot_record(connection, payload.slot_id)
        _check_account_service(user, slot)
        quantity = payload.quantity
        if slot["channel"] == "workplace" and quantity != 1:
            raise HTTPException(422, "Workplace bookings are limited to one meal per person.")
        if slot["channel"] == "restaurant" and _restaurant_closed(connection, slot["restaurant_id"]):
            raise HTTPException(409, "This kitchen is temporarily closed.")
        _assert_slot_open(connection, slot)
        dish = connection.execute(
            "SELECT * FROM menu_dishes WHERE id = ? AND active = 1",
            (payload.dish_id,),
        ).fetchone()
        if dish is None or (
            dish["channel"] != slot["channel"]
            or dish["restaurant_id"] != slot["restaurant_id"]
            or dish["workplace_id"] != slot["workplace_id"]
        ):
            raise HTTPException(status_code=404, detail="That dish is not served by this meal service.")
        pass_record = _pass_for_slot(connection, user, slot)
        availability = _slot_availability(connection, slot["id"], dish["id"])
        if quantity > availability["remaining"]:
            raise HTTPException(409, "Not enough portions are available for this pickup.")
        if quantity > pass_record["meal_credits"]:
            raise HTTPException(409, "Your pass does not have enough meal credits for this quantity.")
        now = now_ist(connection).isoformat()
        cursor = connection.execute(
            """
            INSERT INTO meal_bookings(
                account_id, pass_id, shift_id, slot_id, dish_id, channel, status, booked_at, quantity
            ) VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, ?)
            """,
            (
                user["id"], pass_record["id"], slot["shift_id"], slot["id"],
                dish["id"], slot["channel"], now, quantity,
            ),
        )
        stock_update = connection.execute(
            "UPDATE slot_stock SET available_portions = available_portions - ? WHERE slot_id = ? AND dish_id = ? AND available_portions >= ?",
            (quantity, slot["id"], dish["id"], quantity),
        )
        pass_update = connection.execute(
            "UPDATE meal_passes SET meal_credits = meal_credits - ? WHERE id = ? AND meal_credits >= ?",
            (quantity, pass_record["id"], quantity),
        )
        if stock_update.rowcount != 1 or pass_update.rowcount != 1:
            raise HTTPException(status_code=409, detail="No meal credit or portion remains. Refresh and choose another slot.")
        booking_id = cursor.lastrowid
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        raise HTTPException(status_code=409, detail="You already have a meal booked for this shift.")
    except HTTPException as error:
        _fail(connection, error)
    return {"booking": _booking_detail(connection, booking_id), "remaining_meals": pass_record["meal_credits"] - quantity}


@router.post("/bookings/{booking_id}/reschedule")
def reschedule_booking(
    booking_id: int,
    payload: RescheduleRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        booking = connection.execute(
            "SELECT * FROM meal_bookings WHERE id = ? AND account_id = ?",
            (booking_id, user["id"]),
        ).fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="Meal booking not found.")
        if booking["status"] != "booked":
            raise HTTPException(status_code=409, detail="Only a booked meal can be rescheduled.")
        source = _slot_record(connection, booking["slot_id"])
        destination = _slot_record(connection, payload.slot_id)
        _check_account_service(user, source)
        _assert_slot_open(connection, source)
        _assert_slot_open(connection, destination)
        if (
            destination["shift_id"] != booking["shift_id"]
            or destination["channel"] != booking["channel"]
            or destination["restaurant_id"] != source["restaurant_id"]
            or destination["workplace_id"] != source["workplace_id"]
        ):
            raise HTTPException(status_code=409, detail="Choose a different break within the same restaurant shift.")
        if destination["id"] == source["id"]:
            connection.commit()
            return {"booking": _booking_detail(connection, booking_id), "remaining_meals": None}
        if destination["channel"] == "restaurant" and (
            _restaurant_closed(connection, destination["restaurant_id"])
            or not connection.execute(
                "SELECT 1 FROM menu_dishes WHERE id = ? AND active = 1", (booking["dish_id"],)
            ).fetchone()
        ):
            raise HTTPException(409, "This kitchen or dish is temporarily unavailable for new pickups.")
        quantity = booking["quantity"]
        capacity = _slot_availability(connection, destination["id"], booking["dish_id"])
        if capacity["remaining"] < quantity:
            raise HTTPException(409, "Not enough portions are available at the new pickup time.")
        connection.execute(
            "UPDATE slot_stock SET available_portions = available_portions + ? WHERE slot_id = ? AND dish_id = ?",
            (quantity, source["id"], booking["dish_id"]),
        )
        connection.execute(
            """
            UPDATE slot_stock SET available_portions = available_portions - ?
            WHERE slot_id = ? AND dish_id = ? AND available_portions >= ?
            """,
            (quantity, destination["id"], booking["dish_id"], quantity),
        )
        connection.execute(
            "UPDATE meal_bookings SET slot_id = ? WHERE id = ?",
            (destination["id"], booking_id),
        )
        connection.commit()
    except HTTPException as error:
        _fail(connection, error)
    return {"booking": _booking_detail(connection, booking_id), "remaining_meals": None}


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: int,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        booking = connection.execute(
            """
            SELECT b.*, s.cutoff_at, s.locked_at FROM meal_bookings b
            JOIN service_slots s ON s.id = b.slot_id
            WHERE b.id = ? AND b.account_id = ?
            """,
            (booking_id, user["id"]),
        ).fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="Meal booking not found.")
        if booking["status"] == "cancelled":
            connection.commit()
            pass_row = connection.execute(
                "SELECT meal_credits FROM meal_passes WHERE id = ?", (booking["pass_id"],)
            ).fetchone()
            return {"booking": _booking_detail(connection, booking_id), "remaining_meals": pass_row["meal_credits"], "replayed": True}
        if booking["status"] != "booked":
            raise HTTPException(status_code=409, detail="This meal can no longer be cancelled.")
        if booking["locked_at"] is not None or now_ist(connection) >= datetime.fromisoformat(booking["cutoff_at"]):
            raise HTTPException(status_code=409, detail="The cutoff has passed. This booking can no longer be cancelled.")
        now = now_ist(connection).isoformat()
        booking_update = connection.execute(
            "UPDATE meal_bookings SET status = 'cancelled', cancelled_at = ?, credit_restored = 1 WHERE id = ? AND status = 'booked' AND credit_restored = 0",
            (now, booking_id),
        )
        if booking_update.rowcount != 1:
            connection.commit()
            pass_row = connection.execute(
                "SELECT meal_credits FROM meal_passes WHERE id = ?", (booking["pass_id"],)
            ).fetchone()
            return {"booking": _booking_detail(connection, booking_id), "remaining_meals": pass_row["meal_credits"], "replayed": True}
        connection.execute(
            "UPDATE meal_passes SET meal_credits = MIN(initial_meals, meal_credits + ?) WHERE id = ?",
            (booking["quantity"], booking["pass_id"]),
        )
        connection.execute(
            "UPDATE slot_stock SET available_portions = available_portions + ? WHERE slot_id = ? AND dish_id = ?",
            (booking["quantity"], booking["slot_id"], booking["dish_id"]),
        )
        connection.commit()
    except HTTPException as error:
        _fail(connection, error)
    pass_row = connection.execute(
        "SELECT meal_credits FROM meal_passes WHERE id = ?", (booking["pass_id"],)
    ).fetchone()
    return {"booking": _booking_detail(connection, booking_id), "remaining_meals": pass_row["meal_credits"], "replayed": False}


@router.post("/bookings/{booking_id}/collect")
def collect_booking(
    booking_id: int,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "customer")
    connection.execute("BEGIN IMMEDIATE")
    row = connection.execute(
        "SELECT status FROM meal_bookings WHERE id = ? AND account_id = ? AND channel = 'restaurant'",
        (booking_id, user["id"]),
    ).fetchone()
    if row is None:
        _fail(connection, HTTPException(status_code=404, detail="Restaurant pickup not found."))
    if row["status"] in ("collected", "delivered"):
        connection.commit()
    elif row["status"] != "ready":
        if row["status"] != "dispatched":
            _fail(connection, HTTPException(status_code=409, detail="Your meal must be ready or with the rider before confirming receipt."))
        connection.execute("UPDATE meal_bookings SET status = 'delivered' WHERE id = ?", (booking_id,))
        connection.commit()
    else:
        connection.execute("UPDATE meal_bookings SET status = 'collected' WHERE id = ?", (booking_id,))
        connection.commit()
    return {"booking": _booking_detail(connection, booking_id)}


@router.get("/coordinator/board")
def coordinator_board(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "coordinator")
    return _coordinator_board(connection, user)


@router.post("/coordinator/move")
def move_team_bookings(
    payload: BatchMoveRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "coordinator")
    ids = list(dict.fromkeys(payload.booking_ids))
    if len(ids) != len(payload.booking_ids):
        raise HTTPException(status_code=422, detail="A booking was selected more than once.")
    connection.execute("BEGIN IMMEDIATE")
    try:
        destination = _slot_record(connection, payload.destination_slot_id)
        _check_account_service(user, destination)
        _assert_slot_open(connection, destination)
        placeholders = ",".join("?" for _ in ids)
        bookings = connection.execute(
            f"""
            SELECT b.*, s.cutoff_at, s.locked_at
            FROM meal_bookings b JOIN service_slots s ON s.id = b.slot_id
            WHERE b.id IN ({placeholders})
            """,
            ids,
        ).fetchall()
        if len(bookings) != len(ids):
            raise HTTPException(status_code=404, detail="One or more selected bookings were not found.")
        if any(
            booking["channel"] != "workplace"
            or booking["status"] != "booked"
            or booking["shift_id"] != destination["shift_id"]
            or booking["locked_at"] is not None
            or now_ist(connection) >= datetime.fromisoformat(booking["cutoff_at"])
            for booking in bookings
        ):
            raise HTTPException(status_code=409, detail="The whole move was rejected because a booking or slot is locked or ineligible.")
        if destination["id"] in {booking["slot_id"] for booking in bookings}:
            same = [booking for booking in bookings if booking["slot_id"] == destination["id"]]
            if len(same) == len(bookings):
                connection.commit()
                return {"moved": 0, "destination_slot_id": destination["id"], "counts": _slot_counts(connection, destination["shift_id"])}
        destination_count = connection.execute(
            "SELECT COUNT(*) FROM meal_bookings WHERE slot_id = ? AND status != 'cancelled'",
            (destination["id"],),
        ).fetchone()[0]
        incoming = sum(booking["slot_id"] != destination["id"] for booking in bookings)
        if destination_count + incoming > destination["capacity"]:
            raise HTTPException(status_code=409, detail="The whole move was rejected: the later break does not have enough spaces.")
        dish_incoming: dict[int, int] = {}
        for booking in bookings:
            if booking["slot_id"] == destination["id"]:
                continue
            dish_incoming[booking["dish_id"]] = dish_incoming.get(booking["dish_id"], 0) + 1
        for dish_id, quantity in dish_incoming.items():
            stock = connection.execute(
                "SELECT available_portions FROM slot_stock WHERE slot_id = ? AND dish_id = ?",
                (destination["id"], dish_id),
            ).fetchone()
            if stock is None or stock["available_portions"] < quantity:
                raise HTTPException(status_code=409, detail="The whole move was rejected: the later break lacks portions of a selected dish.")
        now = now_ist(connection).isoformat()
        for booking in bookings:
            if booking["slot_id"] == destination["id"]:
                continue
            connection.execute(
                "UPDATE slot_stock SET available_portions = available_portions + 1 WHERE slot_id = ? AND dish_id = ?",
                (booking["slot_id"], booking["dish_id"]),
            )
            connection.execute(
                "UPDATE slot_stock SET available_portions = available_portions - 1 WHERE slot_id = ? AND dish_id = ?",
                (destination["id"], booking["dish_id"]),
            )
            connection.execute("UPDATE meal_bookings SET slot_id = ? WHERE id = ?", (destination["id"], booking["id"]))
            connection.execute(
                """
                INSERT INTO meal_move_audit(booking_id, from_slot_id, to_slot_id, moved_by, moved_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (booking["id"], booking["slot_id"], destination["id"], user["id"], now),
            )
        connection.commit()
    except HTTPException as error:
        _fail(connection, error)
    return {
        "moved": incoming,
        "destination_slot_id": destination["id"],
        "counts": _slot_counts(connection, destination["shift_id"]),
    }


@router.get("/kitchen/board")
def kitchen_board(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "kitchen")
    return {"packing_list": _kitchen_list(connection, user)}


@router.post("/kitchen/bookings/{booking_id}/status")
def change_kitchen_status(
    booking_id: int,
    payload: StatusRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "kitchen", "restaurant_operator")
    booking = connection.execute(
        """
        SELECT b.*, sh.workplace_id, sh.restaurant_id
        FROM meal_bookings b JOIN meal_shifts sh ON sh.id = b.shift_id
        WHERE b.id = ? AND b.status != 'cancelled'
        """,
        (booking_id,),
    ).fetchone()
    if booking is None:
        raise HTTPException(status_code=404, detail="Active packing item not found.")
    if booking["channel"] == "workplace":
        allowed = user["workplace_id"] is not None and booking["workplace_id"] == user["workplace_id"]
    else:
        allowed = user["role"] == "restaurant_operator" and booking["restaurant_id"] == user["restaurant_id"]
    if not allowed:
        raise HTTPException(status_code=404, detail="Packing item not found.")
    workflow = (
        {"booked": "packing", "packing": "dispatched", "dispatched": "delivered"}
        if booking["channel"] == "workplace"
        else {"booked": "packing", "packing": "ready", "ready": "dispatched", "dispatched": "delivered"}
    )
    ready_without_preparing = booking["channel"] == "restaurant" and booking["status"] == "booked" and payload.status == "ready"
    if workflow.get(booking["status"]) != payload.status and not ready_without_preparing:
        raise HTTPException(status_code=409, detail=f"Cannot move from {booking['status']} to {payload.status}.")
    updated = connection.execute(
        "UPDATE meal_bookings SET status = ? WHERE id = ? AND status = ?",
        (payload.status, booking_id, booking["status"]),
    )
    if updated.rowcount != 1:
        _fail(connection, HTTPException(409, "This order changed. Check the latest status before updating it."))
    connection.commit()
    return {"booking": _booking_detail(connection, booking_id)}


def _publish_slots(
    connection: sqlite3.Connection,
    channel: str,
    vendor_id: int,
    shift_date: date,
    breaks: list[ServiceBreak],
    stock_per_dish: int,
    location: str,
) -> list[dict[str, Any]]:
    if not breaks:
        raise HTTPException(status_code=422, detail="Add at least one service break.")
    if channel == "workplace":
        connection.execute(
            "INSERT OR IGNORE INTO meal_shifts(channel, workplace_id, shift_date) VALUES ('workplace', ?, ?)",
            (vendor_id, shift_date.isoformat()),
        )
        shift = connection.execute(
            "SELECT id FROM meal_shifts WHERE channel = 'workplace' AND workplace_id = ? AND shift_date = ?",
            (vendor_id, shift_date.isoformat()),
        ).fetchone()
        dishes = connection.execute(
            "SELECT id FROM menu_dishes WHERE channel = 'workplace' AND workplace_id = ? AND active = 1",
            (vendor_id,),
        ).fetchall()
    else:
        connection.execute(
            "INSERT OR IGNORE INTO meal_shifts(channel, restaurant_id, shift_date) VALUES ('restaurant', ?, ?)",
            (vendor_id, shift_date.isoformat()),
        )
        shift = connection.execute(
            "SELECT id FROM meal_shifts WHERE channel = 'restaurant' AND restaurant_id = ? AND shift_date = ?",
            (vendor_id, shift_date.isoformat()),
        ).fetchone()
        dishes = connection.execute(
            "SELECT id FROM menu_dishes WHERE channel = 'restaurant' AND restaurant_id = ? AND active = 1",
            (vendor_id,),
        ).fetchall()
    if not dishes:
        raise HTTPException(status_code=409, detail="Publish at least one active dish before opening slots.")
    created = []
    for service_break in breaks:
        value = service_break.service_at
        local = value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)
        if local.date() < shift_date or local.date() > shift_date + timedelta(days=1):
            raise HTTPException(status_code=422, detail="A break must be on the shift date or the following morning.")
        if local <= now_ist(connection):
            raise HTTPException(status_code=422, detail="Service breaks must be in the future.")
        cutoff = local - timedelta(hours=2)
        connection.execute(
            """
            INSERT OR IGNORE INTO service_slots(shift_id, service_at, cutoff_at, location, capacity)
            VALUES (?, ?, ?, ?, ?)
            """,
            (shift["id"], local.isoformat(), cutoff.isoformat(), location, service_break.capacity),
        )
        slot = connection.execute(
            "SELECT id FROM service_slots WHERE shift_id = ? AND service_at = ?",
            (shift["id"], local.isoformat()),
        ).fetchone()
        for dish in dishes:
            connection.execute(
                """
                INSERT OR IGNORE INTO slot_stock(slot_id, dish_id, available_portions)
                VALUES (?, ?, ?)
                """,
                (slot["id"], dish["id"], stock_per_dish),
            )
        created.append({
            "id": slot["id"],
            "shift_id": shift["id"],
            "service_at": local.isoformat(),
            "cutoff_at": cutoff.isoformat(),
            "location": location,
            "capacity": service_break.capacity,
        })
    connection.commit()
    return created


@router.post("/restaurant/slots")
def publish_restaurant_slots(
    payload: PublishSlotsRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    slots = _publish_slots(
        connection,
        "restaurant",
        user["restaurant_id"],
        payload.shift_date,
        payload.breaks,
        payload.stock_per_dish,
        user["pickup_location"],
    )
    return {"slots": slots}


@router.post("/kitchen/workplace/menu")
def add_workplace_dish(
    payload: dict[str, str],
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "kitchen")
    name = payload.get("name", "").strip()
    if not name or len(name) > 120:
        raise HTTPException(status_code=422, detail="Enter a dish name up to 120 characters.")
    cursor = connection.execute(
        """
        INSERT INTO menu_dishes(channel, workplace_id, name, description)
        VALUES ('workplace', ?, ?, ?)
        """,
        (user["workplace_id"], name, payload.get("description", "").strip()),
    )
    connection.commit()
    return {"id": cursor.lastrowid, "name": name}


@router.post("/kitchen/workplace/slots")
def publish_workplace_slots(
    payload: PublishSlotsRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "kitchen")
    slots = _publish_slots(
        connection,
        "workplace",
        user["workplace_id"],
        payload.shift_date,
        payload.breaks,
        payload.stock_per_dish,
        user["delivery_point"],
    )
    return {"slots": slots}


@router.post("/coordinator/history")
def generate_workplace_history(
    payload: MealHistoryRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "coordinator")
    connection.execute("BEGIN IMMEDIATE")
    week_start = payload.week_start
    week_end = week_start + timedelta(days=35)
    last_slot = connection.execute(
        """
        SELECT MAX(s.service_at) AS last_service
        FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
        WHERE sh.channel = 'workplace' AND sh.workplace_id = ?
          AND sh.shift_date >= ? AND sh.shift_date < ?
        """,
        (user["workplace_id"], week_start.isoformat(), week_end.isoformat()),
    ).fetchone()["last_service"]
    if last_slot is None or datetime.fromisoformat(last_slot) > now_ist(connection):
        raise HTTPException(status_code=409, detail="The five-week report is ready after the last scheduled delivery closes.")
    generated_at = now_ist(connection).isoformat()
    employees = connection.execute(
        "SELECT id, full_name FROM canteen_accounts WHERE role = 'employee' AND workplace_id = ? ORDER BY full_name",
        (user["workplace_id"],),
    ).fetchall()
    reports = []
    for employee in employees:
        existing = connection.execute(
            """
            SELECT snapshot_json FROM meal_history_snapshots
            WHERE account_id = ? AND workplace_id = ? AND week_start = ?
            """,
            (employee["id"], user["workplace_id"], week_start.isoformat()),
        ).fetchone()
        if existing:
            reports.append(json.loads(existing["snapshot_json"]))
            continue
        rows = connection.execute(
            """
            SELECT d.name AS dish_name, b.status, sh.shift_date, s.service_at
            FROM meal_bookings b JOIN meal_shifts sh ON sh.id = b.shift_id
            JOIN service_slots s ON s.id = b.slot_id JOIN menu_dishes d ON d.id = b.dish_id
            WHERE b.account_id = ? AND b.channel = 'workplace'
              AND sh.workplace_id = ? AND sh.shift_date >= ? AND sh.shift_date < ?
            ORDER BY sh.shift_date, s.service_at
            """,
            (employee["id"], user["workplace_id"], week_start.isoformat(), week_end.isoformat()),
        ).fetchall()
        reserved = [row for row in rows if row["status"] != "cancelled"]
        delivered = [row for row in rows if row["status"] == "delivered"]
        outstanding = [row for row in reserved if row["status"] != "delivered"]
        dish_counts: dict[str, int] = {}
        for row in reserved:
            dish_counts[row["dish_name"]] = dish_counts.get(row["dish_name"], 0) + 1
        weekly_breakdown = []
        for week_index in range(5):
            week_date = week_start + timedelta(days=7 * week_index)
            week_end_date = week_date + timedelta(days=7)
            week_rows = [
                row for row in rows
                if week_date <= date.fromisoformat(row["shift_date"]) < week_end_date
            ]
            week_reserved = [row for row in week_rows if row["status"] != "cancelled"]
            week_delivered = [row for row in week_reserved if row["status"] == "delivered"]
            weekly_breakdown.append({
                "week": week_index + 1,
                "week_start": week_date.isoformat(),
                "reserved_meals": len(week_reserved),
                "delivered_meals": len(week_delivered),
                "outstanding_deliveries": len(week_reserved) - len(week_delivered),
                "bookings": [
                    {
                        "dish": row["dish_name"],
                        "status": row["status"],
                        "service_at": row["service_at"],
                    }
                    for row in week_rows
                ],
            })
        report = {
            "employee": {"id": employee["id"], "name": employee["full_name"]},
            "week_start": week_start.isoformat(),
            "reserved_meals": len(reserved),
            "delivered_meals": len(delivered),
            "outstanding_deliveries": len(outstanding),
            "most_ordered_dishes": [
                {"dish": name, "count": count}
                for name, count in sorted(dish_counts.items(), key=lambda item: (-item[1], item[0]))
            ],
            "weekly_breakdown": weekly_breakdown,
            "generated_at": generated_at,
        }
        connection.execute(
            """
            INSERT OR IGNORE INTO meal_history_snapshots(
                account_id, workplace_id, week_start, snapshot_json, generated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (employee["id"], user["workplace_id"], week_start.isoformat(), json.dumps(report), generated_at),
        )
        reports.append(report)
    connection.commit()
    reserved_by_dish: Counter[str] = Counter()
    delivered_by_dish: Counter[str] = Counter()
    reserved_by_slot: Counter[str] = Counter()
    delivered_by_slot: Counter[str] = Counter()
    for report in reports:
        for week in report["weekly_breakdown"]:
            for booking in week["bookings"]:
                if booking["status"] == "cancelled":
                    continue
                reserved_by_dish[booking["dish"]] += 1
                reserved_by_slot[booking["service_at"]] += 1
                if booking["status"] == "delivered":
                    delivered_by_dish[booking["dish"]] += 1
                    delivered_by_slot[booking["service_at"]] += 1
    return {
        "workplace": user["workplace_name"],
        "week_start": week_start.isoformat(),
        "employees": reports,
        "workplace_totals_by_dish": [
            {"dish_name": dish, "reserved": reserved_by_dish[dish], "delivered": delivered_by_dish[dish]}
            for dish in sorted(reserved_by_dish, key=lambda dish: (-reserved_by_dish[dish], dish))
        ],
        "workplace_totals_by_slot": [
            {"service_at": slot, "reserved": reserved_by_slot[slot], "delivered": delivered_by_slot[slot]}
            for slot in sorted(reserved_by_slot)
        ],
    }


@router.get("/employee/history")
def employee_history(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "employee")
    snapshots = connection.execute(
        """
        SELECT snapshot_json FROM meal_history_snapshots
        WHERE account_id = ? AND workplace_id = ?
        ORDER BY week_start DESC
        """,
        (user["id"], user["workplace_id"]),
    ).fetchall()
    return {"reports": [json.loads(row["snapshot_json"]) for row in snapshots]}


@router.post("/coordinator/kitchens", status_code=201)
def create_kitchen(
    payload: KitchenCreateRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "coordinator")
    name, location, email = payload.name.strip(), payload.pickup_location.strip(), payload.email.strip().lower()
    mailbox, _, domain = email.partition("@")
    if not name or not location or not mailbox or not domain or "@" in domain or any(char.isspace() for char in email):
        raise HTTPException(422, "Enter a kitchen name, pickup address and valid sign-in email.")

    password_hash = hash_password(payload.password)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if connection.execute("SELECT 1 FROM restaurants WHERE name = ?", (name,)).fetchone():
            raise HTTPException(409, "A kitchen with that name already exists.")
        if connection.execute("SELECT 1 FROM canteen_accounts WHERE username = ?", (email,)).fetchone():
            raise HTTPException(409, "That sign-in email is already in use.")
        kitchen_id = connection.execute(
            "INSERT INTO restaurants(name, description, pickup_location) VALUES (?, '', ?)",
            (name, location),
        ).lastrowid
        operator_id = connection.execute(
            """INSERT INTO canteen_accounts(username, password_hash, full_name, role, restaurant_id)
               VALUES (?, ?, ?, 'restaurant_operator', ?)""",
            (email, password_hash, name, kitchen_id),
        ).lastrowid
        connection.execute("UPDATE restaurants SET owner_account_id = ? WHERE id = ?", (operator_id, kitchen_id))
        connection.execute(
            "INSERT INTO app_settings(key, value) VALUES (?, '1')",
            (f"canteen_listed_restaurant_{kitchen_id}",),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return {"id": kitchen_id, "name": name, "email": email}


def _coordinator_kitchens(connection: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT r.id, r.name, d.id AS dish_id, d.name AS dish_name, d.active,
               EXISTS (SELECT 1 FROM app_settings WHERE key = 'canteen_closed_restaurant_' || r.id) AS closed
        FROM restaurants r LEFT JOIN menu_dishes d ON d.restaurant_id = r.id
        WHERE r.owner_account_id IS NOT NULL AND (r.id = COALESCE(
            (SELECT CAST(value AS INTEGER) FROM app_settings WHERE key = 'canteen_primary_restaurant'),
            r.id
        ) OR EXISTS (SELECT 1 FROM app_settings WHERE key = 'canteen_listed_restaurant_' || r.id))
        ORDER BY r.name, d.name
        """
    ).fetchall()
    kitchens: dict[int, dict[str, Any]] = {}
    for row in rows:
        kitchen = kitchens.setdefault(row["id"], {
            "id": row["id"], "name": row["name"], "closed": bool(row["closed"]), "dishes": [],
        })
        if row["dish_id"] is not None:
            kitchen["dishes"].append({"id": row["dish_id"], "name": row["dish_name"], "available": bool(row["active"])})
    return kitchens


@router.patch("/coordinator/kitchens/{restaurant_id}/availability")
def set_kitchen_availability(
    restaurant_id: int,
    payload: KitchenAvailabilityRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, bool]:
    _require_role(user, "coordinator")
    if restaurant_id not in _coordinator_kitchens(connection):
        raise HTTPException(404, "Kitchen not found.")
    key = f"canteen_closed_restaurant_{restaurant_id}"
    if payload.closed:
        connection.execute("INSERT OR IGNORE INTO app_settings(key, value) VALUES (?, '1')", (key,))
    else:
        connection.execute("DELETE FROM app_settings WHERE key = ?", (key,))
    connection.commit()
    return {"closed": payload.closed}


@router.patch("/coordinator/kitchens/{restaurant_id}/dishes/{dish_id}")
def set_coordinator_dish_availability(
    restaurant_id: int,
    dish_id: int,
    payload: DishAvailabilityRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, bool]:
    _require_role(user, "coordinator")
    if restaurant_id not in _coordinator_kitchens(connection):
        raise HTTPException(404, "Kitchen not found.")
    updated = connection.execute(
        "UPDATE menu_dishes SET active = ? WHERE id = ? AND restaurant_id = ?",
        (int(payload.available), dish_id, restaurant_id),
    )
    if updated.rowcount != 1:
        raise HTTPException(404, "Kitchen dish not found.")
    connection.commit()
    return {"available": payload.available}


@router.get("/restaurant/dashboard")
def restaurant_dashboard(
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    return _restaurant_dashboard(connection, user)


@router.post("/restaurant/menu")
def add_restaurant_dish(
    payload: RestaurantDishRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter a dish name up to 120 characters.")
    cursor = connection.execute(
        """
        INSERT INTO menu_dishes(channel, restaurant_id, name, description)
        VALUES ('restaurant', ?, ?, ?)
        """,
        (user["restaurant_id"], name, payload.description.strip()),
    )
    dish_id = cursor.lastrowid
    connection.execute(
        """
        INSERT OR IGNORE INTO slot_stock(slot_id, dish_id, available_portions)
        SELECT s.id, ?, ? FROM service_slots s
        JOIN meal_shifts sh ON sh.id = s.shift_id
        WHERE sh.channel = 'restaurant' AND sh.restaurant_id = ?
          AND s.locked_at IS NULL AND s.cutoff_at > ?
        """,
        (dish_id, payload.initial_portions, user["restaurant_id"], now_ist(connection).isoformat()),
    )
    connection.commit()
    return {"id": dish_id, "name": name}


@router.patch("/restaurant/menu/{dish_id}")
def update_restaurant_dish(
    dish_id: int,
    payload: dict[str, bool],
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    active = payload.get("active")
    if not isinstance(active, bool):
        raise HTTPException(status_code=422, detail="Choose whether this dish is live.")
    cursor = connection.execute(
        "UPDATE menu_dishes SET active = ? WHERE id = ? AND restaurant_id = ? AND channel = 'restaurant'",
        (int(active), dish_id, user["restaurant_id"]),
    )
    if cursor.rowcount != 1:
        raise HTTPException(status_code=404, detail="Menu dish not found.")
    connection.commit()
    return {"id": dish_id, "active": active}


@router.post("/restaurant/plans")
def add_restaurant_plan(
    payload: dict[str, Any],
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    name = str(payload.get("name", "")).strip()
    price = payload.get("price_cents")
    meals = payload.get("included_meals")
    validity = payload.get("validity_days")
    if not name or type(price) is not int or price <= 0 or type(meals) is not int or meals <= 0 or type(validity) is not int or validity <= 0:
        raise HTTPException(status_code=422, detail="Enter a plan name, positive price, meal count and validity.")
    cursor = connection.execute(
        """
        INSERT INTO meal_plans(channel, restaurant_id, name, price_cents, included_meals, validity_days)
        VALUES ('restaurant', ?, ?, ?, ?, ?)
        """,
        (user["restaurant_id"], name, price, meals, validity),
    )
    connection.commit()
    return {"id": cursor.lastrowid, "name": name}


@router.patch("/restaurant/plans/{plan_id}")
def update_restaurant_plan(
    plan_id: int,
    payload: dict[str, bool],
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    active = payload.get("active")
    if not isinstance(active, bool):
        raise HTTPException(status_code=422, detail="Choose whether this pass is available.")
    cursor = connection.execute(
        "UPDATE meal_plans SET active = ? WHERE id = ? AND restaurant_id = ? AND channel = 'restaurant'",
        (int(active), plan_id, user["restaurant_id"]),
    )
    if cursor.rowcount != 1:
        raise HTTPException(status_code=404, detail="Restaurant pass not found.")
    connection.commit()
    return {"id": plan_id, "active": active}


@router.post("/restaurant/stock")
def set_restaurant_stock(
    payload: dict[str, int],
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    slot = _slot_record(connection, payload.get("slot_id", 0))
    dish = connection.execute(
        "SELECT id FROM menu_dishes WHERE id = ? AND restaurant_id = ? AND channel = 'restaurant'",
        (payload.get("dish_id"), user["restaurant_id"]),
    ).fetchone()
    if slot["restaurant_id"] != user["restaurant_id"] or dish is None:
        raise HTTPException(status_code=404, detail="Stock item not found.")
    quantity = payload.get("available_portions")
    if not isinstance(quantity, int) or quantity < 0:
        raise HTTPException(status_code=422, detail="Stock cannot be negative.")
    connection.execute(
        """
        INSERT INTO slot_stock(slot_id, dish_id, available_portions) VALUES (?, ?, ?)
        ON CONFLICT(slot_id, dish_id) DO UPDATE SET available_portions = excluded.available_portions
        """,
        (slot["id"], dish["id"], quantity),
    )
    connection.commit()
    return {"slot_id": slot["id"], "dish_id": dish["id"], "available_portions": quantity}


@router.post("/restaurant/cutoff/{slot_id}/lock")
def lock_restaurant_slot(
    slot_id: int,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, Any]:
    _require_role(user, "restaurant_operator")
    slot = _slot_record(connection, slot_id)
    if slot["restaurant_id"] != user["restaurant_id"]:
        raise HTTPException(status_code=404, detail="Service slot not found.")
    if now_ist(connection) < datetime.fromisoformat(slot["cutoff_at"]):
        raise HTTPException(status_code=409, detail="A service slot locks automatically at its cutoff.")
    connection.execute(
        "UPDATE service_slots SET locked_at = COALESCE(locked_at, ?) WHERE id = ?",
        (now_ist(connection).isoformat(), slot_id),
    )
    connection.commit()
    return {"slot_id": slot_id, "locked": True}


@router.post("/demo/clock")
def set_demo_clock(
    payload: ClockRequest,
    user: dict[str, Any] = Depends(current_canteen_user),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict[str, str]:
    _require_role(user, "coordinator")
    local_time = payload.current_time.replace(tzinfo=IST) if payload.current_time.tzinfo is None else payload.current_time.astimezone(IST)
    connection.execute(
        """
        INSERT INTO app_settings(key, value) VALUES ('canteen_clock_override', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (local_time.isoformat(),),
    )
    connection.commit()
    _lock_expired_slots(connection)
    return {"current_time": local_time.isoformat()}


def seed_canteen(connection: sqlite3.Connection, reset: bool = False) -> None:
    if reset:
        for table in (
            "meal_history_snapshots",
            "meal_move_audit",
            "meal_bookings",
            "slot_stock",
            "service_slots",
            "meal_shifts",
            "menu_dishes",
            "canteen_payments",
            "meal_passes",
            "meal_plans",
            "canteen_sessions",
            "canteen_accounts",
            "restaurants",
            "workplaces",
        ):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM app_settings WHERE key = 'canteen_clock_override'")
        connection.execute("DELETE FROM app_settings WHERE key = 'canteen_primary_restaurant'")
        connection.execute("DELETE FROM app_settings WHERE key GLOB 'canteen_listed_restaurant_*'")
        connection.execute("DELETE FROM app_settings WHERE key GLOB 'canteen_closed_restaurant_*'")

    connection.execute(
        "INSERT OR IGNORE INTO workplaces(id, name, delivery_point) VALUES (1, 'Harbourlight Support Centre', 'North gate reception')"
    )
    for restaurant in (
        (1, "Copper Kettle Kitchen", "Comforting South Indian favourites and fresh wraps.", "12 Residency Road, Bengaluru"),
        (2, "Night Owl Tiffin House", "Late-night rolls, rice bowls and home-style plates.", "88 Indiranagar Main Road, Bengaluru"),
    ):
        connection.execute(
            "INSERT OR IGNORE INTO restaurants(id, name, description, pickup_location) VALUES (?, ?, ?, ?)",
            restaurant,
        )
    accounts = (
        ("coordinator", "coordinator@midnight.test", "Sanjay Rao", "coordinator", 1, None),
        ("employee", "employee@midnight.test", "Anika Sen", "employee", 1, None),
        ("employee", "dev@midnight.test", "Dev Patel", "employee", 1, None),
        ("kitchen", "kitchen@midnight.test", "Farah Khan", "kitchen", 1, None),
        ("customer", "customer@midnight.test", "Maya Iyer", "customer", None, None),
        ("customer", "customer2@midnight.test", "Arjun Bose", "customer", None, None),
        ("restaurant_operator", "copper@midnight.test", "Leela Nair", "restaurant_operator", None, 1),
        ("restaurant_operator", "nightowl@midnight.test", "Imran Sheikh", "restaurant_operator", None, 2),
    )
    for role, username, name, _, workplace_id, restaurant_id in accounts:
        password = {
            "coordinator": "coordinator123",
            "employee": "employee123",
            "kitchen": "kitchen123",
            "customer": "customer123",
            "restaurant_operator": "restaurant123",
        }[role]
        connection.execute(
            """
            INSERT OR IGNORE INTO canteen_accounts(
                username, password_hash, full_name, role, workplace_id, restaurant_id
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                hash_password(password),
                name,
                role,
                workplace_id,
                restaurant_id,
            ),
        )
    for restaurant_id, username in ((1, "copper@midnight.test"), (2, "nightowl@midnight.test")):
        owner = connection.execute(
            "SELECT id FROM canteen_accounts WHERE username = ?", (username,)
        ).fetchone()
        connection.execute(
            "UPDATE restaurants SET owner_account_id = ? WHERE id = ? AND (owner_account_id IS NULL OR owner_account_id = ?)",
            (owner["id"], restaurant_id, owner["id"]),
        )
    for plan in (
        ("workplace", 1, None, "Five-week night shift meal plan", 299900, 150, 42),
        ("restaurant", None, 1, "Five-dinner restaurant pass", 249900, 5, 28),
        ("restaurant", None, 2, "Five-meal late-night pass", 219900, 5, 28),
    ):
        connection.execute(
            """
            INSERT OR IGNORE INTO meal_plans(
                channel, workplace_id, restaurant_id, name, price_cents, included_meals, validity_days
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            plan,
        )
    dishes_by_channel: dict[tuple[str, int], list[tuple[str, str]]] = {
        ("workplace", 1): [
            ("Paneer wrap", "Soft flatbread with spiced paneer and greens."),
            ("Lemon rice", "Bright lemon rice with roasted peanuts."),
            ("Egg roll", "Warm egg roll with onion and house chutney."),
        ],
        ("restaurant", 1): [
            ("Paneer wrap", "Copper Kettle's grilled paneer and mint wrap."),
            ("Lemon rice", "Fresh lemon rice with toasted cashews."),
            ("Egg roll", "A peppery egg roll with green chutney."),
        ],
        ("restaurant", 2): [
            ("Paneer kathi roll", "Smoky paneer and peppers in a flaky roll."),
            ("Lemon rice bowl", "Tangy rice, peanuts and crunchy curry leaves."),
            ("Egg roll", "Double egg roll with onion and chilli sauce."),
        ],
    }
    dishes: dict[tuple[str, int], list[int]] = {}
    for (channel, vendor_id), items in dishes_by_channel.items():
        ids = []
        for name, description in items:
            if channel == "workplace":
                connection.execute(
                    """
                    INSERT OR IGNORE INTO menu_dishes(channel, workplace_id, name, description)
                    VALUES (?, ?, ?, ?)
                    """,
                    (channel, vendor_id, name, description),
                )
                row = connection.execute(
                    "SELECT id FROM menu_dishes WHERE channel = 'workplace' AND workplace_id = ? AND name = ?",
                    (vendor_id, name),
                ).fetchone()
            else:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO menu_dishes(channel, restaurant_id, name, description)
                    VALUES (?, ?, ?, ?)
                    """,
                    (channel, vendor_id, name, description),
                )
                row = connection.execute(
                    "SELECT id FROM menu_dishes WHERE channel = 'restaurant' AND restaurant_id = ? AND name = ?",
                    (vendor_id, name),
                ).fetchone()
            ids.append(row["id"])
        dishes[(channel, vendor_id)] = ids

    today = now_ist(connection).date()
    friday = today + timedelta(days=(4 - today.weekday()) % 7 or 7)
    for channel, vendor_id, restaurant_id, location, stock in (
        ("workplace", 1, None, "North gate reception", 30),
        ("restaurant", None, 1, "Copper Kettle counter · Residency Road", 12),
        ("restaurant", None, 2, "Night Owl counter · Indiranagar", 12),
    ):
        for week in range(5):
            shift_date = friday + timedelta(days=7 * week)
            if channel == "workplace":
                connection.execute(
                    """
                    INSERT OR IGNORE INTO meal_shifts(channel, workplace_id, shift_date)
                    VALUES ('workplace', ?, ?)
                    """,
                    (vendor_id, shift_date.isoformat()),
                )
                shift = connection.execute(
                    "SELECT id FROM meal_shifts WHERE channel = 'workplace' AND workplace_id = ? AND shift_date = ?",
                    (vendor_id, shift_date.isoformat()),
                ).fetchone()
            else:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO meal_shifts(channel, restaurant_id, shift_date)
                    VALUES ('restaurant', ?, ?)
                    """,
                    (restaurant_id, shift_date.isoformat()),
                )
                shift = connection.execute(
                    "SELECT id FROM meal_shifts WHERE channel = 'restaurant' AND restaurant_id = ? AND shift_date = ?",
                    (restaurant_id, shift_date.isoformat()),
                ).fetchone()
            for service_date, local_time in (
                (shift_date, time(23, 0)),
                (shift_date + timedelta(days=1), time(1, 0)),
            ):
                service_at = datetime.combine(service_date, local_time, IST)
                cutoff = service_at - timedelta(hours=2)
                connection.execute(
                    """
                    INSERT OR IGNORE INTO service_slots(shift_id, service_at, cutoff_at, location, capacity)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (shift["id"], service_at.isoformat(), cutoff.isoformat(), location, stock),
                )
                slot = connection.execute(
                    "SELECT id FROM service_slots WHERE shift_id = ? AND service_at = ?",
                    (shift["id"], service_at.isoformat()),
                ).fetchone()
                for dish_id in dishes[(channel, restaurant_id if channel == "restaurant" else vendor_id)]:
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO slot_stock(slot_id, dish_id, available_portions)
                        VALUES (?, ?, ?)
                        """,
                        (slot["id"], dish_id, stock),
                    )


def _lock_expired_slots(connection: sqlite3.Connection) -> None:
    now = now_ist(connection).isoformat()
    connection.execute(
        "UPDATE service_slots SET locked_at = COALESCE(locked_at, ?) WHERE cutoff_at <= ?",
        (now, now),
    )
    connection.commit()


def seed_workplace_demo(connection: sqlite3.Connection) -> None:
    coordinator = connection.execute(
        "SELECT id, username FROM canteen_accounts WHERE username = 'coordinator@midnight.test'"
    ).fetchone()
    plan = connection.execute(
        "SELECT * FROM meal_plans WHERE channel = 'workplace' AND workplace_id = 1 AND active = 1"
    ).fetchone()
    if coordinator is None or plan is None:
        raise RuntimeError("Seed the canteen accounts and workplace plan before creating the workplace demo.")
    now = now_ist(connection)
    pass_record = connection.execute(
        "SELECT id FROM meal_passes WHERE receipt_number = 'MC-W-DEMO-FIVE-WEEK'"
    ).fetchone()
    if pass_record is None:
        valid_until = now + timedelta(days=plan["validity_days"])
        cursor = connection.execute(
            """
            INSERT INTO meal_passes(
                plan_id, buyer_account_id, channel, workplace_id, receipt_number,
                meal_credits, initial_meals, valid_from, valid_until, created_at
            ) VALUES (?, ?, 'workplace', 1, 'MC-W-DEMO-FIVE-WEEK', ?, ?, ?, ?, ?)
            """,
            (
                plan["id"], coordinator["id"], plan["included_meals"], plan["included_meals"],
                now.isoformat(), valid_until.isoformat(), now.isoformat(),
            ),
        )
        pass_id = cursor.lastrowid
        connection.execute(
            """
            INSERT INTO canteen_payments(
                buyer_account_id, plan_id, pass_id, idempotency_key, amount_cents,
                receipt_number, payment_method, paid_at
            ) VALUES (?, ?, ?, 'workplace-five-week-demo', ?, 'MC-W-DEMO-FIVE-WEEK',
                'Simulated payment', ?)
            """,
            (coordinator["id"], plan["id"], pass_id, plan["price_cents"], now.isoformat()),
        )
    else:
        pass_id = pass_record["id"]

    friday = connection.execute(
        """
        SELECT id, shift_date FROM meal_shifts
        WHERE channel = 'workplace' AND workplace_id = 1
        ORDER BY shift_date LIMIT 1
        """
    ).fetchone()
    if friday is None:
        raise RuntimeError("The workplace demo needs its seeded five-week service schedule.")
    slots = connection.execute(
        """
        SELECT id, service_at, capacity FROM service_slots
        WHERE shift_id = ? ORDER BY service_at
        """,
        (friday["id"],),
    ).fetchall()
    first = next((slot for slot in slots if datetime.fromisoformat(slot["service_at"]).hour == 23), None)
    second = next((slot for slot in slots if datetime.fromisoformat(slot["service_at"]).hour == 1), None)
    if first is None or second is None:
        raise RuntimeError("The workplace demo needs Friday 11 PM and Saturday 1 AM breaks.")

    employee_accounts = [
        connection.execute(
            "SELECT id FROM canteen_accounts WHERE username = ?", (username,)
        ).fetchone()["id"]
        for username in ("employee@midnight.test", "dev@midnight.test")
    ]
    template = connection.execute(
        "SELECT password_hash FROM canteen_accounts WHERE username = 'employee@midnight.test'"
    ).fetchone()["password_hash"]
    for index in range(28):
        username = f"workplace-demo-{index + 1:02d}@midnight.test"
        connection.execute(
            """
            INSERT OR IGNORE INTO canteen_accounts(
                username, password_hash, full_name, role, workplace_id
            ) VALUES (?, ?, ?, 'employee', 1)
            """,
            (username, template, f"Workplace Demo {index + 1:02d}"),
        )
        employee_accounts.append(
            connection.execute(
                "SELECT id FROM canteen_accounts WHERE username = ?", (username,)
            ).fetchone()["id"]
        )
    dish_id = connection.execute(
        "SELECT id FROM menu_dishes WHERE channel = 'workplace' AND workplace_id = 1 AND active = 1 ORDER BY id LIMIT 1"
    ).fetchone()["id"]
    existing = connection.execute(
        "SELECT COUNT(*) FROM meal_bookings WHERE shift_id = ?", (friday["id"],)
    ).fetchone()[0]
    if existing == 0:
        for index, account_id in enumerate(employee_accounts):
            slot_id = first["id"] if index < 18 else second["id"]
            connection.execute(
                """
                INSERT INTO meal_bookings(
                    account_id, pass_id, shift_id, slot_id, dish_id, channel, status, booked_at
                ) VALUES (?, ?, ?, ?, ?, 'workplace', 'booked', ?)
                """,
                (account_id, pass_id, friday["id"], slot_id, dish_id, now.isoformat()),
            )
        connection.execute(
            "UPDATE slot_stock SET available_portions = 12 WHERE slot_id = ? AND dish_id = ?",
            (first["id"], dish_id),
        )
        connection.execute(
            "UPDATE slot_stock SET available_portions = 18 WHERE slot_id = ? AND dish_id = ?",
            (second["id"], dish_id),
        )
    connection.commit()


def _slot_counts(connection: sqlite3.Connection, shift_id: int) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in connection.execute(
            """
            SELECT s.id AS slot_id, s.service_at, s.location, s.capacity,
                   SUM(CASE WHEN b.status != 'cancelled' THEN 1 ELSE 0 END) AS booked
            FROM service_slots s LEFT JOIN meal_bookings b ON b.slot_id = s.id
            WHERE s.shift_id = ? GROUP BY s.id ORDER BY s.service_at
            """,
            (shift_id,),
        ).fetchall()
    ]


def _coordinator_board(connection: sqlite3.Connection, user: dict[str, Any]) -> dict[str, Any]:
    workplace = connection.execute(
        "SELECT id, name, delivery_point FROM workplaces WHERE id = ?",
        (user["workplace_id"],),
    ).fetchone()
    slots = connection.execute(
        """
        SELECT s.id, s.shift_id, s.service_at, s.cutoff_at, s.location, s.capacity, s.locked_at,
               sh.shift_date, d.name AS dish_name, d.id AS dish_id,
               (SELECT COUNT(*) FROM meal_bookings all_bookings
                WHERE all_bookings.slot_id = s.id AND all_bookings.status != 'cancelled') AS booked
        FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
        LEFT JOIN meal_bookings b ON b.slot_id = s.id
        LEFT JOIN menu_dishes d ON d.id = b.dish_id
        WHERE sh.channel = 'workplace' AND sh.workplace_id = ?
        GROUP BY s.id, d.id ORDER BY s.service_at, d.name
        """,
        (user["workplace_id"],),
    ).fetchall()
    bookings = connection.execute(
        """
        SELECT b.id, b.account_id, b.shift_id, b.slot_id, b.dish_id, b.status,
               a.full_name, d.name AS dish_name, s.service_at, s.cutoff_at,
               sh.shift_date, s.location
        FROM meal_bookings b JOIN canteen_accounts a ON a.id = b.account_id
        JOIN menu_dishes d ON d.id = b.dish_id
        JOIN service_slots s ON s.id = b.slot_id
        JOIN meal_shifts sh ON sh.id = b.shift_id
        WHERE b.channel = 'workplace' AND sh.workplace_id = ? AND b.status != 'cancelled'
        ORDER BY s.service_at, d.name, a.full_name
        """,
        (user["workplace_id"],),
    ).fetchall()
    plan = connection.execute(
        """
        SELECT p.id, p.meal_credits, p.initial_meals, p.valid_from, p.valid_until,
               p.receipt_number, mp.name AS plan_name, mp.price_cents
        FROM meal_passes p JOIN meal_plans mp ON mp.id = p.plan_id
        WHERE p.channel = 'workplace' AND p.workplace_id = ?
        ORDER BY p.id DESC LIMIT 1
        """,
        (user["workplace_id"],),
    ).fetchone()
    plans = [
        dict(row) for row in connection.execute(
            "SELECT id, name, price_cents, included_meals, validity_days FROM meal_plans WHERE workplace_id = ? AND active = 1",
            (user["workplace_id"],),
        ).fetchall()
    ]
    return {
        "workplace": dict(workplace) if workplace else None,
        "plan": dict(plan) if plan else None,
        "plans": plans,
        "slots": [dict(row) for row in slots],
        "bookings": [dict(row) for row in bookings],
    }


def _kitchen_list(connection: sqlite3.Connection, user: dict[str, Any]) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT b.id, b.channel, b.status, a.full_name AS customer_name,
               d.name AS dish_name, d.id AS dish_id, sh.shift_date,
               s.service_at, s.cutoff_at, s.location,
               w.name AS workplace_name, w.delivery_point,
               r.name AS restaurant_name, r.pickup_location
        FROM meal_bookings b JOIN canteen_accounts a ON a.id = b.account_id
        JOIN menu_dishes d ON d.id = b.dish_id JOIN service_slots s ON s.id = b.slot_id
        JOIN meal_shifts sh ON sh.id = b.shift_id
        LEFT JOIN workplaces w ON w.id = sh.workplace_id
        LEFT JOIN restaurants r ON r.id = sh.restaurant_id
        WHERE b.status != 'cancelled'
          AND ((b.channel = 'workplace' AND sh.workplace_id = ?)
            OR (b.channel = 'restaurant' AND sh.restaurant_id IN (
                SELECT restaurant_id FROM canteen_accounts WHERE id = ?
            )))
        ORDER BY s.service_at, w.name, r.name, d.name, a.full_name
        """,
        (user["workplace_id"], user["id"]),
    ).fetchall()
    return [dict(row) for row in rows]


def _restaurant_dashboard(connection: sqlite3.Connection, user: dict[str, Any]) -> dict[str, Any]:
    restaurant = connection.execute(
        "SELECT id, name, description, pickup_location FROM restaurants WHERE id = ? AND owner_account_id = ?",
        (user["restaurant_id"], user["id"]),
    ).fetchone()
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    plans = connection.execute(
        "SELECT id, name, price_cents, included_meals, validity_days, active FROM meal_plans WHERE restaurant_id = ? ORDER BY id",
        (restaurant["id"],),
    ).fetchall()
    dishes = connection.execute(
        "SELECT id, name, description, active FROM menu_dishes WHERE restaurant_id = ? ORDER BY name",
        (restaurant["id"],),
    ).fetchall()
    orders = connection.execute(
        """
        SELECT b.id, b.status, b.booked_at, b.quantity, a.full_name AS customer_name,
               d.id AS dish_id, d.name AS dish_name, s.id AS slot_id,
               s.service_at, s.cutoff_at, s.location, sh.shift_date,
               st.available_portions
        FROM meal_bookings b JOIN canteen_accounts a ON a.id = b.account_id
        JOIN menu_dishes d ON d.id = b.dish_id JOIN service_slots s ON s.id = b.slot_id
        JOIN meal_shifts sh ON sh.id = b.shift_id
        JOIN slot_stock st ON st.slot_id = s.id AND st.dish_id = d.id
        WHERE b.channel = 'restaurant' AND sh.restaurant_id = ? AND b.status != 'cancelled'
        ORDER BY s.service_at, d.name, a.full_name
        """,
        (restaurant["id"],),
    ).fetchall()
    slots = connection.execute(
        """
        SELECT s.id, s.shift_id, s.service_at, s.cutoff_at, s.location, s.capacity,
               sh.shift_date, d.id AS dish_id, d.name AS dish_name,
               st.available_portions
        FROM service_slots s JOIN meal_shifts sh ON sh.id = s.shift_id
        JOIN slot_stock st ON st.slot_id = s.id
        JOIN menu_dishes d ON d.id = st.dish_id
        WHERE sh.channel = 'restaurant' AND sh.restaurant_id = ?
        ORDER BY s.service_at, d.name
        """,
        (restaurant["id"],),
    ).fetchall()
    return {
        "restaurant": dict(restaurant),
        "plans": [dict(row) for row in plans],
        "dishes": [dict(row) for row in dishes],
        "orders": [dict(row) for row in orders],
        "slots": [dict(row) for row in slots],
    }
