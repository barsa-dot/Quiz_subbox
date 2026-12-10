import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

type Role = "employee" | "coordinator" | "kitchen" | "customer" | "restaurant_operator";
type CanteenUser = {
  id: number;
  username: string;
  full_name: string;
  role: Role;
  workplace_id: number | null;
  workplace_name: string | null;
  delivery_point: string | null;
  restaurant_id: number | null;
  restaurant_name: string | null;
  pickup_location: string | null;
};
type MealPass = {
  id: number;
  channel: "workplace" | "restaurant";
  restaurant_id: number | null;
  restaurant_name: string | null;
  receipt_number: string;
  meal_credits: number;
  initial_meals: number;
  valid_from: string;
  valid_until: string;
  plan_name: string;
  status: string;
};
type MealDish = { id: number; name: string; description: string; remaining?: number };
type MealSlot = {
  id: number;
  shift_id: number;
  service_at: string;
  cutoff_at: string;
  location: string;
  capacity: number;
  shift_date: string;
  dishes: MealDish[];
};
type Restaurant = {
  id: number;
  name: string;
  description: string;
  pickup_location: string;
  closed: boolean;
  plan: { id: number; name: string; price_cents: number; included_meals: number; validity_days: number; valid_from_preview: string; valid_until_preview: string };
  dishes: MealDish[];
  slots: MealSlot[];
};
type ManagedKitchen = {
  id: number;
  name: string;
  closed: boolean;
  dishes: { id: number; name: string; available: boolean }[];
};
type Booking = {
  id: number;
  status: string;
  channel: "workplace" | "restaurant";
  pass_id: number;
  shift_id: number;
  slot_id: number;
  dish_id: number;
  quantity: number;
  dish_name: string;
  service_at: string;
  cutoff_at: string;
  location: string;
  shift_date: string;
  restaurant_name: string | null;
  pickup_location: string | null;
  workplace_name: string | null;
  delivery_point: string | null;
};
type EmployeeMeal = {
  id: number;
  full_name: string;
  account_id: number;
  shift_id: number;
  slot_id: number;
  dish_id: number;
  status: string;
  dish_name: string;
  service_at: string;
  cutoff_at: string;
  shift_date: string;
  location: string;
};
type TeamBooking = EmployeeMeal;
type WorkSlot = MealSlot & { booked: number; dish_name: string | null };
type WorkplacePlan = { id: number; meal_credits: number; initial_meals: number; valid_from: string; valid_until: string; receipt_number: string; plan_name: string; price_cents: number };
type RestaurantSlot = { id: number; shift_id: number; service_at: string; cutoff_at: string; location: string; capacity: number; shift_date: string; dish_id: number; dish_name: string; available_portions: number };
type MealHistory = {
  employee: { id: number; name: string };
  week_start: string;
  reserved_meals: number;
  delivered_meals: number;
  outstanding_deliveries: number;
  most_ordered_dishes: { dish: string; count: number }[];
  weekly_breakdown: { week: number; week_start: string; reserved_meals: number; delivered_meals: number; outstanding_deliveries: number; bookings: { dish: string; status: string; service_at: string }[] }[];
};
type DashboardData = {
  user: CanteenUser;
  passes: MealPass[];
  bookings?: Booking[];
  workplace_plan?: WorkplacePlan | null;
  workplace_catalog?: { workplace: { name: string; delivery_point: string }; slots: MealSlot[] };
  workplace?: { name: string; delivery_point: string };
  plan?: WorkplacePlan | null;
  plans?: { id: number; name: string; price_cents: number; included_meals: number; validity_days: number; active?: number }[];
  slots?: WorkSlot[];
  team_bookings?: TeamBooking[];
  restaurant?: { id: number; name: string; description: string; pickup_location: string };
  restaurantCatalog?: Restaurant[];
  packing_list?: PackingItem[];
  restaurant_catalog?: Restaurant[];
  workplace_packing_list?: PackingItem[];
  kitchens?: ManagedKitchen[];
  dishes?: { id: number; name: string; description: string; active: number }[];
  orders?: RestaurantOrder[];
  restaurant_slots?: RestaurantSlot[];
  employee_history?: MealHistory[];
};
type PackingItem = {
  id: number;
  channel: "workplace" | "restaurant";
  status: string;
  customer_name: string;
  dish_name: string;
  shift_date: string;
  service_at: string;
  location: string;
  workplace_name: string | null;
  delivery_point: string | null;
  restaurant_name: string | null;
  pickup_location: string | null;
};
type RestaurantOrder = {
  id: number;
  status: string;
  customer_name: string;
  dish_name: string;
  quantity: number;
  service_at: string;
  cutoff_at: string;
  location: string;
  shift_date: string;
  available_portions: number;
};

const demoAccounts: Record<Role, { username: string; password: string; label: string }> = {
  customer: { username: "customer@midnight.test", password: "customer123", label: "Personal customer" },
  employee: { username: "employee@midnight.test", password: "employee123", label: "Workplace employee" },
  coordinator: { username: "coordinator@midnight.test", password: "coordinator123", label: "Shift coordinator" },
  kitchen: { username: "kitchen@midnight.test", password: "kitchen123", label: "Kitchen operator" },
  restaurant_operator: { username: "copper@midnight.test", password: "restaurant123", label: "Kitchen" },
};

const demoRoles = [
  { role: "customer", label: "Customer" },
  { role: "restaurant_operator", label: "Kitchen" },
  { role: "coordinator", label: "Coordinator" },
] as const;

const orderUpdates = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("midnight-order-updates");

async function foodApi<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = sessionStorage.getItem("midnight-token");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const apiOrigin = import.meta.env.VITE_CANTEEN_API_ORIGIN?.replace(/\/+$/, "") ?? "";
  const response = await fetch(`${apiOrigin}/api/canteen${path}`, { cache: "no-store", ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(body?.detail ?? `Request failed (${response.status})`);
  }
  if (init.method && init.method !== "GET" && path !== "/login" && path !== "/logout") {
    orderUpdates?.postMessage("refresh");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function isoDate(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function indiaDateTimeInput(value = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(value);
  const part = (type: string) => parts.find((item) => item.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function dateTime(value: string): string {
  return new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

function money(amount: number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(amount / 100);
}

function roleTitle(role: Role): string {
  return demoAccounts[role].label;
}

export default function CanteenApp() {
  const [user, setUser] = useState<CanteenUser | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!sessionStorage.getItem("midnight-token")) return;
    foodApi<CanteenUser>("/me").then(setUser).catch((reason: Error) => {
      sessionStorage.removeItem("midnight-token");
      setError(reason.message);
    });
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await foodApi<{ token: string; user: CanteenUser }>("/login", {
        method: "POST",
        body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
      });
      sessionStorage.setItem("midnight-token", result.token);
      setUser(result.user);
    } catch (reason) {
      setError(messageOf(reason, "Unable to sign in."));
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    try {
      await foodApi("/logout", { method: "POST" });
      sessionStorage.removeItem("midnight-token");
      setUser(null);
      setError("");
    } catch (reason) {
      setError(messageOf(reason, "Could not end the session."));
    }
  }

  if (!user) return <Login onSubmit={signIn} busy={busy} error={error} />;
  return <AppShell user={user} onSignOut={signOut} authError={error} />;
}

function Login({ onSubmit, busy, error }: {
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  busy: boolean;
  error: string;
}) {
  const [role, setRole] = useState<Role>("customer");
  const account = demoAccounts[role];
  return (
    <main className="mc-login">
      <section className="mc-login-card">
        <Brand />
        <p className="mc-kicker">GOOD FOOD, GOOD COMPANY</p>
        <h1>Make your<br />break delicious.</h1>
        <p className="mc-intro">Pick a meal, choose your break, and we’ll have a warm box waiting.</p>
        <form className="mc-login-form" onSubmit={onSubmit}>
          <label htmlFor="mc-username">Email address</label>
          <input id="mc-username" name="username" type="email" autoComplete="username" defaultValue={account.username} key={`${role}-username`} required />
          <label htmlFor="mc-password">Password</label>
          <input id="mc-password" name="password" type="password" autoComplete="current-password" defaultValue={account.password} key={`${role}-password`} required />
          {error && <p className="mc-alert mc-error" role="alert">{error}</p>}
          <button className="mc-button mc-primary mc-wide" disabled={busy}>{busy ? "Getting your table…" : "Sign in"}</button>
        </form>
        <div className="mc-demo">
          <div className="mc-demo-label"><span>TRY THE DEMO</span><span className="mc-demo-dot" /></div>
          <div className="mc-role-choices">
            {demoRoles.map(({ role: item, label }) => (
              <button
                type="button"
                key={item}
                aria-pressed={role === item}
                className={role === item ? "mc-role-choice selected" : "mc-role-choice"}
                onClick={() => setRole(item)}
              >
                {label}
              </button>
            ))}
          </div>
          <span className="mc-small-muted">Fictional local accounts · no real payments</span>
        </div>
      </section>
      <aside className="mc-login-art">
        <span className="mc-art-mark">MC</span>
        <div><p className="mc-art-kicker">MIDNIGHT CANTEEN</p><h2>For the<br />long nights<br />and good bites.</h2><p className="mc-art-caption">Freshly made, ready when your break begins.</p></div>
        <span className="mc-art-coordinates">BENGALURU · 12°58′N</span>
      </aside>
    </main>
  );
}

function Brand() {
  return <div className="mc-brand"><span className="mc-brand-icon">M</span><span>midnight <strong>canteen</strong></span></div>;
}

function AppShell({ user, onSignOut, authError }: { user: CanteenUser; onSignOut: () => void; authError: string }) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const latestRefresh = useRef(0);
  const refreshing = useRef(false);

  const refresh = useCallback(async () => {
    const refreshNumber = ++latestRefresh.current;
    refreshing.current = true;
    try {
      const dashboard = await foodApi<DashboardData>("/dashboard");
      if (user.role === "employee") {
        const history = await foodApi<{ reports: MealHistory[] }>("/employee/history");
        dashboard.employee_history = history.reports;
      }
      if (refreshNumber !== latestRefresh.current) return;
      setData(dashboard);
      setError("");
    } catch (reason) {
      if (refreshNumber === latestRefresh.current) {
        setError(messageOf(reason, "The canteen could not be reached. Try refreshing."));
      }
    } finally {
      if (refreshNumber === latestRefresh.current) refreshing.current = false;
    }
  }, [user.role]);

  useEffect(() => { void refresh(); }, [refresh, refreshKey]);
  useEffect(() => {
    const checkVisible = () => {
      if (document.visibilityState === "visible" && !refreshing.current) void refresh();
    };
    const checkAfterChange = () => { void refresh(); };
    const interval = user.role === "customer" || user.role === "restaurant_operator" || user.role === "kitchen" ? 2000 : 5000;
    const timer = window.setInterval(checkVisible, interval);
    document.addEventListener("visibilitychange", checkVisible);
    orderUpdates?.addEventListener("message", checkAfterChange);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", checkVisible);
      orderUpdates?.removeEventListener("message", checkAfterChange);
    };
  }, [refresh, user.role]);

  const title = user.role === "customer" ? "Order a meal"
    : user.role === "employee" ? "Tonight at work"
      : user.role === "coordinator" ? "Your night shift"
        : user.role === "kitchen" ? "Kitchen packing board"
          : user.restaurant_name ?? "Restaurant workspace";
  const subtitle = user.role === "customer" ? "Choose a five-meal pass and make tonight yours."
    : user.role === "employee" ? "Your break, your meal. We’ll bring it to your workplace."
      : user.role === "coordinator" ? "See each meal, break and box for your team."
        : user.role === "kitchen" ? "One clear list for every box, break and destination."
          : `Your menu and pickup orders at ${user.pickup_location}.`;

  return (
    <div className="mc-app">
      <header className="mc-topbar">
        <Brand />
        <div className="mc-topbar-tools">
          <span className="mc-account-label">{roleTitle(user.role)}</span>
          <span className="mc-user-avatar" aria-hidden="true">{user.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("")}</span>
          <button className="mc-quiet-button" onClick={onSignOut}>Sign out</button>
        </div>
      </header>
      <main className="mc-page">
        <div className="mc-page-heading">
          <div><p className="mc-kicker">{user.role === "customer" ? "PERSONAL MEAL PASS" : user.workplace_name ?? user.restaurant_name ?? "NIGHT SERVICE"}</p><h1>{title}</h1><p>{subtitle}</p></div>
          <button className="mc-icon-button" aria-label="Refresh dashboard" onClick={() => setRefreshKey((key) => key + 1)}>↻</button>
        </div>
        {(authError || error) && <p className="mc-alert mc-error" role="alert">{authError || error}</p>}
        {!data ? <div className="mc-loading" role="status">Loading your meal service…</div> : (
          user.role === "customer" ? <CustomerHome data={data} restaurants={data.restaurant_catalog ?? []} refresh={refresh} /> :
            user.role === "employee" ? <EmployeeHome data={data} refresh={refresh} /> :
              user.role === "coordinator" ? <CoordinatorHome data={data} refresh={refresh} /> :
                user.role === "kitchen" ? <KitchenHome data={data} refresh={refresh} /> :
                  <RestaurantHome data={data} refresh={refresh} />
        )}
      </main>
      <footer className="mc-footer"><span>GOOD FOOD FOR THE LONG SHIFT.</span><span>SIMULATED PAYMENTS · BENGALURU</span></footer>
    </div>
  );
}

function CustomerHome({ data, restaurants, refresh }: {
  data: DashboardData;
  restaurants: Restaurant[];
  refresh: () => Promise<void>;
}) {
  const [buying, setBuying] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const pass = data.passes.find((item) => item.status === "active");

  async function buy(plan: Restaurant["plan"]) {
    setBusy(true);
    setBuying(plan.id);
    setError("");
    setNotice("");
    const keyName = `midnight-purchase-${data.user.id}-${plan.id}`;
    const idempotencyKey = localStorage.getItem(keyName) ?? `pass-${data.user.id}-${plan.id}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    localStorage.setItem(keyName, idempotencyKey);
    try {
      const result = await foodApi<{ receipt: { receipt_number: string }; replayed: boolean }>("/passes", {
        method: "POST",
        body: JSON.stringify({ plan_id: plan.id, idempotency_key: idempotencyKey }),
      });
      localStorage.removeItem(keyName);
      setNotice(`${result.replayed ? "Your payment is confirmed." : "Pass activated."} Receipt ${result.receipt.receipt_number}.`);
      setBuying(null);
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "Payment could not be confirmed. Retry safely; your card was not charged twice."));
    } finally {
      setBusy(false);
    }
  }

  async function book(slotId: number, dishId: number, quantity: number) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await foodApi<{ remaining_meals: number }>("/bookings", {
        method: "POST",
        body: JSON.stringify({ slot_id: slotId, dish_id: dishId, quantity }),
      });
      setNotice(`Meal reserved. ${result.remaining_meals} ${result.remaining_meals === 1 ? "meal" : "meals"} left on your pass.`);
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "That break could not be booked. Try another available slot."));
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mc-content">
      <section className="mc-welcome-strip">
        <span className="mc-welcome-icon" aria-hidden="true">✦</span>
        <div><strong>Good evening, {data.user.full_name.split(" ")[0]}.</strong><span>Fresh dinner and late-night pickup, ready at your break.</span></div>
        {pass && <span className="mc-credit-chip">{pass.meal_credits} meals left</span>}
      </section>
      {error && <div className="mc-alert mc-error" role="alert">{error}<button onClick={() => void refresh()}>Refresh options</button></div>}
      {notice && <div className="mc-alert mc-success" role="status">{notice}</div>}
      {pass && <section className="mc-pass-summary"><div><p className="mc-kicker">YOUR ACTIVE PASS</p><h2>{pass.plan_name}</h2><p>{pass.meal_credits} of {pass.initial_meals} meals left · Valid through {dateTime(pass.valid_until)}</p></div><div className="mc-pass-count"><strong>{pass.meal_credits}</strong><span>MEALS</span></div></section>}
      {restaurants.length === 0 && <EmptyState title="No kitchens open" message="Check back for pickup availability." />}
      {restaurants.map((restaurant) => {
        const ownedPass = data.passes.find((item) => item.restaurant_id === restaurant.id && item.status === "active");
        return <section className="mc-slot-card mc-quick-order" key={restaurant.plan.id}>
          <h2>{restaurant.name}</h2>
          <p>{restaurant.pickup_location}</p>
          {restaurant.closed ? <p role="status">Temporarily closed</p> : <>
            {!ownedPass && <button className="mc-button mc-secondary" disabled={busy}
              onClick={() => void buy(restaurant.plan)}>
              Buy a {restaurant.plan.included_meals}-meal pass · {money(restaurant.plan.price_cents)}
            </button>}
            {buying === restaurant.plan.id && error && <p className="mc-inline-error" role="alert">You can retry the same payment safely.</p>}
            <PickupOrder restaurant={restaurant} credits={ownedPass?.meal_credits ?? 0} busy={busy} onOrder={book} />
          </>}
        </section>;
      })}
      <button className="mc-button mc-secondary" disabled={busy} onClick={() => void refresh()}>Refresh availability</button>
      <CustomerBookings bookings={data.bookings ?? []} catalog={restaurants} refresh={refresh} />
      <section className="mc-receipt-list"><SectionHeading kicker="PAYMENT HISTORY" title="Your passes" />{data.passes.length === 0 ? <p className="mc-muted-copy">Your receipt will be saved here after you buy a pass.</p> : data.passes.map((item) => <article className="mc-receipt-row" key={item.id}><span className="mc-receipt-check">✓</span><span><strong>{item.restaurant_name} · {item.plan_name}</strong><small>{item.receipt_number} · {item.meal_credits} meals remaining</small></span><span className={`mc-state state-${item.status}`}>{item.status}</span></article>)}</section>
    </div>
  );
}

function PickupOrder({ restaurant, credits, busy, onOrder }: {
  restaurant: Restaurant;
  credits: number;
  busy: boolean;
  onOrder: (slot: number, dish: number, quantity: number) => Promise<void>;
}) {
  const [dishId, setDishId] = useState(0);
  const [quantity, setQuantity] = useState(1);
  const [slotId, setSlotId] = useState(0);
  const remaining = (slot: MealSlot, id: number) => slot.dishes.find((dish) => dish.id === id)?.remaining ?? 0;
  const dishes = restaurant.dishes.filter((dish) => restaurant.slots.some((slot) => remaining(slot, dish.id) > 0));
  const selectedDish = dishes.some((dish) => dish.id === dishId) ? dishId : 0;
  const max = Math.min(credits || 500, Math.max(0, ...restaurant.slots.map((slot) => remaining(slot, selectedDish))));
  const times = quantity <= max ? restaurant.slots.filter((slot) => remaining(slot, selectedDish) >= quantity) : [];
  const selectedTime = times.some((slot) => slot.id === slotId) ? slotId : 0;
  if (!dishes.length) return <p className="mc-muted-copy">No items available for pickup.</p>;

  return <form className="mc-owner-form" onSubmit={(event) => {
    event.preventDefault();
    if (!busy && credits >= quantity && selectedTime) void onOrder(selectedTime, selectedDish, quantity);
  }}>
    <label>Item<select value={selectedDish || ""} required onChange={(event) => {
      setDishId(Number(event.target.value));
      setQuantity(1);
      setSlotId(0);
    }}>
      <option value="">Choose an item</option>
      {dishes.map((dish) => <option key={dish.id} value={dish.id}>{dish.name}</option>)}
    </select></label>
    <label>Quantity<select value={selectedDish && quantity <= max ? quantity : ""} disabled={!selectedDish} required
      onChange={(event) => { setQuantity(Number(event.target.value)); setSlotId(0); }}>
      <option value="" disabled>Choose quantity</option>
      {Array.from({ length: max }, (_, index) => index + 1).map((count) => <option key={count} value={count}>{count}</option>)}
    </select></label>
    <label>Pickup time<select value={selectedTime || ""} disabled={!times.length} required
      onChange={(event) => setSlotId(Number(event.target.value))}>
      <option value="">Choose a pickup time</option>
      {times.map((slot) => <option key={slot.id} value={slot.id}>
        {dateTime(slot.service_at)} IST · {remaining(slot, selectedDish)} left
      </option>)}
    </select></label>
    <button className="mc-button mc-amber" disabled={busy || credits < quantity || !selectedTime}>Place order</button>
  </form>;
}

function CustomerBookings({ bookings, catalog, refresh }: { bookings: Booking[]; catalog: Restaurant[]; refresh: () => Promise<void> }) {
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function mutate(booking: Booking, operation: "cancel" | "move" | "collect", destination?: number) {
    setBusyId(booking.id);
    setError("");
    setNotice("");
    try {
      if (operation === "cancel") {
        const result = await foodApi<{ remaining_meals: number }>(`/bookings/${booking.id}/cancel`, { method: "POST" });
        setNotice(`Booking cancelled. ${result.remaining_meals} meal credits available again.`);
      } else if (operation === "move" && destination) {
        await foodApi(`/bookings/${booking.id}/reschedule`, { method: "POST", body: JSON.stringify({ slot_id: destination }) });
        setNotice("Pickup time changed. Your meal credit was not used again.");
      } else if (operation === "collect") {
        await foodApi(`/bookings/${booking.id}/collect`, { method: "POST" });
        setNotice(booking.status === "dispatched"
          ? "Delivery confirmed. Enjoy your meal."
          : "Enjoy your meal. Pickup marked collected.");
      }
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "That booking change was not saved."));
    } finally {
      setBusyId(null);
    }
  }

  if (bookings.length === 0) return null;
  return (
    <section className="mc-bookings-section">
      <SectionHeading kicker="YOUR PICKUP" title="Upcoming and recent meals" />
      {error && <p className="mc-alert mc-error" role="alert">{error}</p>}
      {notice && <p className="mc-alert mc-success" role="status">{notice}</p>}
      <div className="mc-booking-list">{bookings.map((booking) => {
        const restaurant = catalog.find((item) => item.name === booking.restaurant_name);
        const slots = restaurant?.slots.filter((slot) => slot.shift_id === booking.shift_id && slot.id !== booking.slot_id
          && slot.dishes.some((dish) => dish.id === booking.dish_id && (dish.remaining ?? 0) >= booking.quantity)) ?? [];
        return (
          <article className="mc-booking-row" key={booking.id}>
            <div className="mc-booking-date">{dateTime(booking.service_at).split(",").slice(1).join(",").trim()}</div>
            <div className="mc-booking-info"><strong>{booking.quantity} × {booking.dish_name}</strong><span>{booking.restaurant_name} · {booking.location}</span><small>Pickup at {dateTime(booking.service_at)} IST</small><small className="mc-order-status-copy" role="status">{orderStatusMessage(booking.status)}</small></div>
            <span className={`mc-state state-${booking.status}`}>{statusText(booking.status)}</span>
            <div className="mc-booking-actions">
              {booking.status === "ready" && <button className="mc-button mc-amber" disabled={busyId === booking.id} onClick={() => void mutate(booking, "collect")}>Mark collected</button>}
              {booking.status === "dispatched" && <button className="mc-button mc-amber" disabled={busyId === booking.id} onClick={() => void mutate(booking, "collect")}>Mark received</button>}
              {booking.status === "booked" && slots.length > 0 && <label className="mc-move-label">Move to<select aria-label={`Move booking ${booking.id} to another time`} disabled={busyId === booking.id} value="" onChange={(event) => { if (event.target.value) void mutate(booking, "move", Number(event.target.value)); }}><option value="">Choose break…</option>{slots.map((slot) => <option value={slot.id} key={slot.id}>{dateTime(slot.service_at)} · {slot.location}</option>)}</select></label>}
              {booking.status === "booked" && <button className="mc-link-danger" disabled={busyId === booking.id} onClick={() => void mutate(booking, "cancel")}>Cancel before cutoff</button>}
            </div>
          </article>
        );
      })}</div>
    </section>
  );
}

function EmployeeHome({ data, refresh }: { data: DashboardData; refresh: () => Promise<void> }) {
  const [selectedDish, setSelectedDish] = useState<Record<number, number>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const allSlots = data.workplace_catalog?.slots ?? [];
  const currentShift = allSlots[0]?.shift_id;
  const slots = allSlots.filter((slot) => slot.shift_id === currentShift);
  const bookings = data.bookings ?? [];
  const plan = data.workplace_plan;

  async function reserve(slotId: number, dishId: number) {
    setBusy(true);
    setError("");
    try {
      const result = await foodApi<{ remaining_meals: number }>("/bookings", {
        method: "POST",
        body: JSON.stringify({ slot_id: slotId, dish_id: dishId }),
      });
      setNotice(`Meal reserved at your break. ${result.remaining_meals} team meals remain.`);
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "This meal could not be reserved."));
    } finally {
      setBusy(false);
    }
  }

  async function cancel(bookingId: number) {
    try {
      const result = await foodApi<{ remaining_meals: number }>(`/bookings/${bookingId}/cancel`, { method: "POST" });
      setNotice(`Meal cancelled before cutoff. ${result.remaining_meals} team meals are available again.`);
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "This meal can no longer be cancelled."));
    }
  }

  const bookedShiftIds = new Set(bookings.filter((booking) => booking.status !== "cancelled").map((booking) => booking.shift_id));
  return (
    <div className="mc-content">
      <div className="mc-channel-banner"><span className="mc-channel-icon">✦</span><div><strong>{data.workplace_catalog?.workplace?.name}</strong><span>Delivered to {data.workplace_catalog?.workplace?.delivery_point}</span></div>{plan ? <span className="mc-credit-chip">{plan.meal_credits} boxes left</span> : <span className="mc-state state-pending">Plan not active</span>}</div>
      {error && <p className="mc-alert mc-error" role="alert">{error}</p>}{notice && <p className="mc-alert mc-success" role="status">{notice}</p>}
      <SectionHeading kicker="YOUR UPCOMING BREAK" title="Tonight’s meals" trailing={plan ? `${plan.meal_credits} team meals available` : "Ask your shift coordinator to activate the plan"} />
      {!plan && <EmptyState title="Workplace pass needed" message="Your coordinator can activate the five-week meal plan from their dashboard." />}
      <div className="mc-slot-grid">
        {slots.map((slot) => {
          const ownBooking = bookings.find((booking) => booking.shift_id === slot.shift_id && booking.status !== "cancelled");
          const chosen = selectedDish[slot.id] ?? slot.dishes[0]?.id;
          return <article className="mc-slot-card" key={slot.id}>
            <span className="mc-slot-date">{dateTime(slot.service_at)} IST</span><p className="mc-slot-shift">Shift of {new Date(`${slot.shift_date}T12:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</p>
            <div className="mc-slot-pickup"><span>⌖</span><span><strong>Delivery point</strong><small>{slot.location}</small></span></div>
            {ownBooking ? <div className="mc-your-booking"><span className={`mc-state state-${ownBooking.status}`}>{statusText(ownBooking.status)}</span><strong>{ownBooking.dish_name}</strong><small>Already reserved for this shift.</small>{ownBooking.status === "booked" && <button className="mc-link-danger" onClick={() => void cancel(ownBooking.id)}>Cancel before cutoff</button>}</div> :
              <><label className="mc-field-label" htmlFor={`work-dish-${slot.id}`}>Pick a dish</label><select id={`work-dish-${slot.id}`} value={chosen ?? ""} onChange={(event) => setSelectedDish((current) => ({ ...current, [slot.id]: Number(event.target.value) }))}>{slot.dishes.map((dish) => <option key={dish.id} value={dish.id} disabled={(dish.remaining ?? 0) <= 0}>{dish.name} · {dish.remaining ?? 0} left</option>)}</select><p className="mc-cutoff">Choose before {dateTime(slot.cutoff_at)} IST</p><button className="mc-button mc-amber mc-wide" disabled={!plan || busy || slot.dishes.every((dish) => (dish.remaining ?? 0) <= 0) || bookedShiftIds.has(slot.shift_id)} onClick={() => chosen && void reserve(slot.id, chosen)}>{slot.dishes.every((dish) => (dish.remaining ?? 0) <= 0) ? "Break is full" : "Reserve a meal"}</button></>}
          </article>;
        })}
      </div>
      <EmployeeBookingHistory bookings={bookings} slots={allSlots} refresh={refresh} />
      <EmployeeMealHistory reports={data.employee_history ?? []} />
      {slots.length === 0 && <EmptyState title="No upcoming break slots" message="The kitchen will post the next available service soon." />}
    </div>
  );
}

function EmployeeBookingHistory({ bookings, slots, refresh }: { bookings: Booking[]; slots: MealSlot[]; refresh: () => Promise<void> }) {
  const [error, setError] = useState("");
  async function move(bookingId: number, slotId: number) {
    try {
      await foodApi(`/bookings/${bookingId}/reschedule`, { method: "POST", body: JSON.stringify({ slot_id: slotId }) });
      await refresh();
    } catch (reason) { setError(messageOf(reason, "The break could not be changed.")); }
  }
  if (!bookings.length) return null;
  return <section className="mc-bookings-section"><SectionHeading kicker="YOUR MEALS" title="Reservations" />{error && <p className="mc-alert mc-error" role="alert">{error}</p>}<div className="mc-booking-list">{bookings.map((booking) => <article className="mc-booking-row" key={booking.id}><div className="mc-booking-date">{dateTime(booking.service_at).split(",").slice(1).join(",").trim()}</div><div className="mc-booking-info"><strong>{booking.dish_name}</strong><span>{booking.workplace_name} · {booking.delivery_point}</span><small>{dateTime(booking.service_at)} IST</small></div><span className={`mc-state state-${booking.status}`}>{statusText(booking.status)}</span>{booking.status === "booked" && <label className="mc-move-label">Change break<select value="" aria-label={`Change workplace meal ${booking.id} time`} onChange={(event) => { if (event.target.value) void move(booking.id, Number(event.target.value)); }}><option value="">Choose another time…</option>{slots.filter((slot) => slot.shift_id === booking.shift_id && slot.id !== booking.slot_id).map((slot) => <option value={slot.id} key={slot.id}>{dateTime(slot.service_at)} · {slot.location}</option>)}</select></label>}</article>)}</div></section>;
}

function EmployeeMealHistory({ reports }: { reports: MealHistory[] }) {
  const [selected, setSelected] = useState(0);
  const report = reports[selected];
  if (!report) return null;
  return <section className="mc-history-profile">
    <SectionHeading kicker="WORKPLACE MEAL HISTORY" title="Five-week summary" trailing={reports.length > 1 ? `${reports.length} reports` : undefined} />
    <div className="mc-history-profile-head"><div><strong>{report.reserved_meals} meals reserved</strong><span>{report.delivered_meals} delivered · {report.outstanding_deliveries} outstanding</span></div>{reports.length > 1 && <label>Report<select value={selected} onChange={(event) => setSelected(Number(event.target.value))}>{reports.map((item, index) => <option value={index} key={`${item.week_start}-${index}`}>Starting {new Date(`${item.week_start}T12:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</option>)}</select></label>}</div>
    <div className="mc-history-weeks">{report.weekly_breakdown.map((week) => <article key={week.week}><span>WEEK {week.week}</span><strong>{week.reserved_meals} reserved</strong><small>{week.delivered_meals} delivered · {week.outstanding_deliveries} outstanding</small><div className="mc-week-bar"><span style={{ width: `${week.reserved_meals ? (week.delivered_meals / week.reserved_meals) * 100 : 0}%` }} /></div>{week.bookings.map((booking, index) => <small className="mc-week-booking" key={`${booking.service_at}-${index}`}>{booking.dish} · {statusText(booking.status)}</small>)}</article>)}</div>
    <div className="mc-favourite-dishes"><strong>Most ordered dishes</strong>{report.most_ordered_dishes.length ? report.most_ordered_dishes.map((item) => <span key={item.dish}>{item.dish} <b>×{item.count}</b></span>) : <small>No meals booked in this five-week period.</small>}</div>
  </section>;
}

function CoordinatorHome({ data, refresh }: { data: DashboardData; refresh: () => Promise<void> }) {
  const [selected, setSelected] = useState<number[]>([]);
  const [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [history, setHistory] = useState<{ workplace: string; week_start: string; employees: MealHistory[]; workplace_totals_by_dish: { dish_name: string; reserved: number; delivered: number }[]; workplace_totals_by_slot: { service_at: string; reserved: number; delivered: number }[] } | null>(null);
  const [historyStart, setHistoryStart] = useState(() => {
    const start = new Date();
    start.setDate(start.getDate() - 35);
    start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    return isoDate(start);
  });
  const [demoClock, setDemoClock] = useState(() => indiaDateTimeInput());
  const slots = data.slots ?? [];
  const bookings = data.team_bookings ?? [];

  async function buyTeamPlan(planId: number) {
    setBusy(true);
    setError("");
    const idempotencyKey = localStorage.getItem(`midnight-workplace-purchase-${data.user.id}-${planId}`)
      ?? `work-${data.user.id}-${planId}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    localStorage.setItem(`midnight-workplace-purchase-${data.user.id}-${planId}`, idempotencyKey);
    try {
      const result = await foodApi<{ receipt: { receipt_number: string }; pass: { initial_meals: number } }>("/passes", { method: "POST", body: JSON.stringify({ plan_id: planId, idempotency_key: idempotencyKey }) });
      localStorage.removeItem(`midnight-workplace-purchase-${data.user.id}-${planId}`);
      setNotice(`Workplace pass active · receipt ${result.receipt.receipt_number} · ${result.pass.initial_meals} meals.`);
      await refresh();
    } catch (reason) { setError(messageOf(reason, "The workplace payment could not be confirmed.")); }
    finally { setBusy(false); }
  }

  async function moveSelected() {
    if (!destination || selected.length === 0) return;
    setBusy(true);
    setError("");
    try {
      const result = await foodApi<{ moved: number }>("/coordinator/move", { method: "POST", body: JSON.stringify({ booking_ids: selected, destination_slot_id: Number(destination) }) });
      setNotice(`${result.moved} bookings moved together. Meal choices and plan credits are unchanged.`);
      setSelected([]);
      setDestination("");
      await refresh();
    } catch (reason) { setError(messageOf(reason, "The whole move was rejected. Nothing was changed.")); }
    finally { setBusy(false); }
  }

  async function makeHistory() {
    try {
      setHistory(await foodApi<typeof history>("/coordinator/history", { method: "POST", body: JSON.stringify({ week_start: historyStart }) }));
    } catch (reason) { setError(messageOf(reason, "Meal history is not ready yet.")); }
  }

  async function setClock(value: string) {
    setBusy(true);
    setError("");
    try {
      const currentTime = new Date(`${value}:00+05:30`).toISOString();
      const result = await foodApi<{ current_time: string }>("/demo/clock", { method: "POST", body: JSON.stringify({ current_time: currentTime }) });
      setNotice(`Demo clock set to ${dateTime(result.current_time)} IST. Slots past cutoff are now locked.`);
      await refresh();
    } catch (reason) { setError(messageOf(reason, "The demo clock could not be changed.")); }
    finally { setBusy(false); }
  }

  function fastForward() {
    const firstShift = [...slots].sort((a, b) => a.shift_date.localeCompare(b.shift_date))[0];
    const lastSlot = [...slots].sort((a, b) => b.service_at.localeCompare(a.service_at))[0];
    if (!firstShift || !lastSlot) return;
    const start = new Date(`${firstShift.shift_date}T12:00:00`);
    start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    setHistoryStart(isoDate(start));
    setDemoClock(indiaDateTimeInput(new Date(new Date(lastSlot.service_at).getTime() + 5 * 60 * 1000)));
  }

  const plan = data.plan;
  const visibleSlots = slots.filter((slot, index, list) => list.findIndex((item) => item.id === slot.id) === index);
  const selectedBookings = bookings.filter((booking) => selected.includes(booking.id));
  const destinationCount = visibleSlots.find((slot) => slot.id === Number(destination))?.booked ?? 0;
  const incomingCount = selectedBookings.filter((booking) => booking.slot_id !== Number(destination)).length;
  const sourceCounts = new Map<number, number>();
  for (const booking of selectedBookings) {
    if (booking.slot_id !== Number(destination)) {
      sourceCounts.set(booking.slot_id, (sourceCounts.get(booking.slot_id) ?? 0) + 1);
    }
  }
  return (
    <div className="mc-content">
      <div className="mc-channel-banner"><span className="mc-channel-icon">✦</span><div><strong>{data.workplace?.name}</strong><span>Delivery point · {data.workplace?.delivery_point}</span></div>{plan ? <span className="mc-credit-chip">{plan.meal_credits} of {plan.initial_meals} team meals</span> : <span className="mc-state state-pending">No active plan</span>}</div>
      <KitchenAvailability kitchens={data.kitchens ?? []} refresh={refresh} />
      <AddKitchen refresh={refresh} />
      {error && <p className="mc-alert mc-error" role="alert">{error}</p>}{notice && <p className="mc-alert mc-success" role="status">{notice}</p>}
      {!plan && <section className="mc-plan-purchase"><div><p className="mc-kicker">TEAM SUBSCRIPTION</p><h2>Five weeks of night-shift meals</h2><p>150 workplace deliveries · one receipt · ₹2,999 simulated payment.</p></div>{(data.plans ?? []).map((item) => <button className="mc-button mc-amber" key={item.id} disabled={busy} onClick={() => void buyTeamPlan(item.id)}>Activate · {money(item.price_cents)}</button>)}</section>}
      {plan && <div className="mc-plan-receipt"><strong>{plan.plan_name}</strong><span>Receipt {plan.receipt_number} · {plan.meal_credits} meals remain</span></div>}

      <SectionHeading kicker="TEAM BREAKS" title="Booking roster" trailing={`${bookings.length} active meal boxes`} />
      <section className="mc-team-controls">
        <label className="mc-field-label" htmlFor="destination-slot">Move selected bookings to</label>
        <select id="destination-slot" value={destination} onChange={(event) => setDestination(event.target.value)}><option value="">Select a break slot…</option>{visibleSlots.map((slot) => <option key={slot.id} value={slot.id}>{dateTime(slot.service_at)} · {slot.booked} / {slot.capacity} booked</option>)}</select>
        <div className="mc-move-preview"><span>{selected.length} selected</span><span>{destination ? `${destinationCount} → ${destinationCount + incomingCount} boxes at destination` : "Choose a destination to preview counts"}</span><button className="mc-button mc-amber" disabled={busy || selected.length === 0 || !destination} onClick={() => void moveSelected()}>Preview &amp; move</button></div>{destination && sourceCounts.size > 0 && <ul className="mc-move-sources">{visibleSlots.filter((slot) => sourceCounts.has(slot.id)).map((slot) => <li key={slot.id}>{dateTime(slot.service_at)} IST · {slot.booked} → {slot.booked - (sourceCounts.get(slot.id) ?? 0)} boxes</li>)}</ul>}
      </section>
      {bookings.length === 0 ? <EmptyState title="No team bookings yet" message="Activate your workplace plan, then employees can reserve their meal and break." /> :
        <div className="mc-table-wrap"><table className="mc-table"><thead><tr><th><span className="sr-only">Select</span></th><th>EMPLOYEE</th><th>MEAL</th><th>BREAK · LOCAL DATE</th><th>STATUS</th></tr></thead><tbody>{bookings.map((booking) => <tr key={booking.id}><td><input aria-label={`Select ${booking.full_name}'s ${booking.dish_name} booking`} type="checkbox" checked={selected.includes(booking.id)} onChange={(event) => setSelected((current) => event.target.checked ? [...current, booking.id] : current.filter((id) => id !== booking.id))} /></td><td><strong>{booking.full_name}</strong></td><td>{booking.dish_name}</td><td>{dateTime(booking.service_at)} IST</td><td><span className={`mc-state state-${booking.status}`}>{statusText(booking.status)}</span></td></tr>)}</tbody></table></div>}
      <SectionHeading kicker="DELIVERY PLANNING" title="Break slot capacities" />
      <div className="mc-slot-grid">{visibleSlots.map((slot) => <article className="mc-slot-card compact" key={slot.id}><span className="mc-slot-date">{dateTime(slot.service_at)} IST</span><div className="mc-capacity-track"><span style={{ width: `${Math.min(100, (slot.booked / slot.capacity) * 100)}%` }} /></div><strong>{slot.booked} / {slot.capacity} boxes</strong><small>{slot.location} · cutoff {dateTime(slot.cutoff_at)} IST</small></article>)}</div>
      <details className="mc-settings"><summary>Reports and demo clock</summary>
      <section className="mc-demo-clock"><div><p className="mc-kicker">PRESENTATION TOOL</p><h2>Simulated service clock</h2><p>Advance to a cutoff to lock slots, or fast-forward across all five weeks for the final report.</p></div><div className="mc-clock-controls"><label>Current time · IST<input type="datetime-local" value={demoClock} onChange={(event) => setDemoClock(event.target.value)} /></label><button className="mc-button mc-secondary" disabled={busy || !demoClock} onClick={() => void setClock(demoClock)}>Set demo time</button><button className="mc-button mc-amber" disabled={busy || !slots.length} onClick={fastForward}>Fast-forward past last delivery</button></div></section>
      <section className="mc-history-panel"><div><p className="mc-kicker">FIVE-WEEK RECONCILIATION</p><h2>Meal history</h2><p>Run after the last scheduled delivery closes. Includes all employees, even those who placed no orders. Restaurant pickups are excluded.</p></div><label className="mc-history-start">First week starts<input type="date" value={historyStart} onChange={(event) => setHistoryStart(event.target.value)} /></label><button className="mc-button mc-secondary" onClick={() => void makeHistory()}>Generate five-week report</button></section>
      {history && <section className="mc-report-results"><SectionHeading kicker={`${history.workplace} · STARTING ${history.week_start}`} title="Employee meal profiles" trailing={`${history.employees.length} employees`} /><div className="mc-report-totals">{history.workplace_totals_by_dish.map((item) => <span key={item.dish_name}><strong>{item.dish_name}</strong><small>{item.reserved} reserved · {item.delivered} delivered</small></span>)}</div><h3>Totals by break slot</h3><div className="mc-report-totals">{history.workplace_totals_by_slot.map((slot) => <span key={slot.service_at}><strong>{dateTime(slot.service_at)}</strong><small>{slot.reserved} reserved · {slot.delivered} delivered</small></span>)}</div>{history.employees.map((report) => <article className="mc-report-row" key={report.employee.id}><div className="mc-report-employee"><strong>{report.employee.name}</strong><span>{report.reserved_meals} reserved · {report.delivered_meals} delivered · {report.outstanding_deliveries} outstanding</span><small>{report.most_ordered_dishes.length ? report.most_ordered_dishes.map((item) => `${item.dish} ×${item.count}`).join(" · ") : "No bookings"}</small></div><div className="mc-report-weeks">{report.weekly_breakdown.map((week) => <span className={week.reserved_meals ? "has-orders" : ""} title={`Week ${week.week}: ${week.reserved_meals} reserved, ${week.delivered_meals} delivered`} key={week.week}><b>W{week.week}</b><small>{week.reserved_meals}/{week.delivered_meals}</small></span>)}</div></article>)}</section>}
      </details>
    </div>
  );
}

function KitchenAvailability({ kitchens, refresh }: { kitchens: ManagedKitchen[]; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function change(path: string, body: { closed: boolean } | { available: boolean }) {
    setBusy(true);
    setError("");
    try {
      await foodApi(`/coordinator/kitchens/${path}`, { method: "PATCH", body: JSON.stringify(body) });
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "Could not update availability."));
    } finally {
      setBusy(false);
    }
  }

  return <details className="mc-settings">
    <summary>Kitchen availability</summary>
    {error && <p className="mc-alert mc-error" role="alert">{error}</p>}
    {kitchens.map((kitchen) => <section key={kitchen.id} className="mc-owner-card">
      <div className="mc-owner-list-row">
        <span><strong>{kitchen.name}</strong><small>{kitchen.closed ? "Temporarily closed" : "Open for orders"}</small></span>
        <button className="mc-button mc-secondary" disabled={busy}
          onClick={() => void change(`${kitchen.id}/availability`, { closed: !kitchen.closed })}>
          {kitchen.closed ? "Reopen kitchen" : "Close kitchen"}
        </button>
      </div>
      {kitchen.dishes.map((dish) => <div className="mc-owner-list-row" key={dish.id}>
        <span><strong>{dish.name}</strong><small>{dish.available ? "On the menu" : "Unavailable"}</small></span>
        <button className="mc-button mc-small mc-secondary" disabled={busy}
          onClick={() => void change(`${kitchen.id}/dishes/${dish.id}`, { available: !dish.available })}>
          {dish.available ? "Mark sold out" : "Make available"}
        </button>
      </div>)}
    </section>)}
  </details>;
}

function AddKitchen({ refresh }: { refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<{ name: string; email: string } | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setCreated(null);
    try {
      const fields = Object.fromEntries(new FormData(form));
      const kitchen = await foodApi<{ name: string; email: string }>("/coordinator/kitchens", {
        method: "POST",
        body: JSON.stringify(fields),
      });
      setCreated(kitchen);
      form.reset();
      await refresh();
    } catch (reason) {
      setError(messageOf(reason, "Could not add this kitchen."));
    } finally {
      setBusy(false);
    }
  }

  return <details className="mc-settings">
    <summary>Add kitchen</summary>
    <form className="mc-owner-form" onSubmit={(event) => void submit(event)}>
      <label>Kitchen name<input name="name" required maxLength={120} /></label>
      <label>Pickup address<input name="pickup_location" required maxLength={160} /></label>
      <label>Kitchen sign-in email<input name="email" type="email" required maxLength={100} /></label>
      <label>Kitchen password<input name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={200} /></label>
      {error && <p className="mc-alert mc-error" role="alert">{error}</p>}
      {created && <p className="mc-alert mc-success" role="status">{created.name} added. Sign in as {created.email} to add dishes, a meal pass, and pickup slots.</p>}
      <button className="mc-button mc-amber" disabled={busy}>{busy ? "Adding…" : "Add kitchen"}</button>
    </form>
  </details>;
}

function KitchenHome({ data, refresh }: { data: DashboardData; refresh: () => Promise<void> }) {
  const items = data.packing_list ?? [];
  const [error, setError] = useState("");
  async function advance(item: PackingItem) {
    const next = item.channel === "workplace" ? ({ booked: "packing", packing: "dispatched", dispatched: "delivered" } as Record<string, string>) : ({ booked: "packing", packing: "ready", ready: "collected" } as Record<string, string>);
    try {
      await foodApi(`/kitchen/bookings/${item.id}/status`, { method: "POST", body: JSON.stringify({ status: next[item.status] }) });
      await refresh();
    } catch (reason) { setError(messageOf(reason, "Could not update this meal box.")); }
  }
  const groups = useMemo(() => {
    const map = new Map<string, PackingItem[]>();
    for (const item of items) {
      const group = `${item.service_at}|${item.workplace_name ?? item.restaurant_name}|${item.location}|${item.dish_name}`;
      map.set(group, [...(map.get(group) ?? []), item]);
    }
    return [...map.entries()];
  }, [items]);
  return <div className="mc-content"><div className="mc-channel-banner"><span className="mc-channel-icon">✦</span><div><strong>Packing board</strong><span>Workplace delivery and restaurant pickup are labelled separately.</span></div><button className="mc-button mc-secondary" onClick={() => void refresh()}>Refresh board</button></div>{error && <p className="mc-alert mc-error" role="alert">{error}</p>}
    <SectionHeading kicker="PACK BY BREAK, PLACE AND DISH" title="Tonight’s list" trailing={`${items.length} meal boxes`} />
    {items.length === 0 ? <EmptyState title="The packing board is clear" message="Confirmed meals will appear here, grouped by service time, kitchen and dish." /> : <div className="mc-pack-groups">{groups.map(([key, group]) => { const item = group[0]; const next = item.channel === "workplace" ? ({ booked: "packing", packing: "dispatched", dispatched: "delivered" } as Record<string, string>) : ({ booked: "packing", packing: "ready", ready: "collected" } as Record<string, string>); return <article className="mc-pack-group" key={key}><div className="mc-pack-heading"><span className={`mc-channel-tag ${item.channel}`}>{item.channel === "workplace" ? "WORKPLACE · DELIVERY" : "RESTAURANT · PICKUP"}</span><span>{dateTime(item.service_at)} IST</span></div><h2>{item.dish_name}</h2><div className="mc-pack-location">{item.workplace_name ?? item.restaurant_name} · {item.location}</div><p className="mc-pack-count">{group.length} box{group.length === 1 ? "" : "es"}</p><div className="mc-pack-names">{group.map((entry) => <div key={entry.id}><span>{entry.customer_name}</span><span className={`mc-state state-${entry.status}`}>{statusText(entry.status)}</span><button className="mc-button mc-small mc-amber" disabled={!next[entry.status]} onClick={() => void advance(entry)}>{next[entry.status] ? `Mark ${statusText(next[entry.status]).toLowerCase()}` : "Complete"}</button></div>)}</div></article>; })}</div>}
  </div>;
}

function RestaurantHome({ data, refresh }: { data: DashboardData; refresh: () => Promise<void> }) {
  const restaurant = data.restaurant;
  const orders = data.orders ?? [];
  const orderGroups = useMemo(() => {
    const groups = new Map<string, RestaurantOrder[]>();
    for (const order of orders) {
      const key = `${order.service_at}|${order.location}|${order.dish_name}`;
      groups.set(key, [...(groups.get(key) ?? []), order]);
    }
    return [...groups.entries()];
  }, [orders]);
  const [dishName, setDishName] = useState("");
  const [dishDescription, setDishDescription] = useState("");
  const [initialPortions, setInitialPortions] = useState("10");
  const [planName, setPlanName] = useState("");
  const [planMeals, setPlanMeals] = useState("5");
  const [planPrice, setPlanPrice] = useState("2499");
  const [planValidity, setPlanValidity] = useState("28");
  const [shiftDate, setShiftDate] = useState(() => {
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    return tomorrow.toLocaleDateString("en-CA");
  });
  const [serviceTime, setServiceTime] = useState("23:00");
  const [capacity, setCapacity] = useState("12");
  const [stockPerDish, setStockPerDish] = useState("12");
  const [stock, setStock] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  if (!restaurant) return <EmptyState title="Restaurant not found" message="This operator account is not assigned to a restaurant." />;
  const pickupLocation = restaurant.pickup_location;

  async function saveDish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      await foodApi("/restaurant/menu", {
        method: "POST",
        body: JSON.stringify({ name: dishName, description: dishDescription, initial_portions: Number(initialPortions) }),
      });
      setDishName("");
      setDishDescription("");
      setNotice(data.restaurant_slots?.length ? "Dish added. Stock is available at open pickup times." : "Dish added. Publish a pickup time to put it on sale.");
      await refresh();
    }
    catch (reason) { setError(messageOf(reason, "Could not save this dish.")); } finally { setBusy(false); }
  }
  async function savePlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try { await foodApi("/restaurant/plans", { method: "POST", body: JSON.stringify({ name: planName, price_cents: Number(planPrice) * 100, included_meals: Number(planMeals), validity_days: Number(planValidity) }) }); setPlanName(""); setNotice("Restaurant pass plan published."); await refresh(); }
    catch (reason) { setError(messageOf(reason, "Could not save this pass.")); } finally { setBusy(false); }
  }
  async function publishSlot(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      const localService = new Date(`${shiftDate}T${serviceTime}:00+05:30`).toISOString();
      await foodApi("/restaurant/slots", { method: "POST", body: JSON.stringify({ shift_date: shiftDate, breaks: [{ service_at: localService, location: pickupLocation, capacity: Number(capacity) }], stock_per_dish: Number(stockPerDish) }) });
      setNotice(`Pickup break published for shift starting ${shiftDate}.`); await refresh();
    } catch (reason) { setError(messageOf(reason, "Could not publish that break.")); } finally { setBusy(false); }
  }
  async function updateStock(slotId: number, dishId: number) {
    setBusy(true); setError("");
    try { await foodApi("/restaurant/stock", { method: "POST", body: JSON.stringify({ slot_id: slotId, dish_id: dishId, available_portions: Number(stock[`${slotId}-${dishId}`]) }) }); setNotice("Portions updated."); await refresh(); }
    catch (reason) { setError(messageOf(reason, "Could not update portions.")); } finally { setBusy(false); }
  }
  async function toggleDish(dishId: number, active: boolean) {
    setBusy(true); setError("");
    try { await foodApi(`/restaurant/menu/${dishId}`, { method: "PATCH", body: JSON.stringify({ active }) }); setNotice(active ? "Dish is live on the menu." : "Dish hidden from the menu."); await refresh(); }
    catch (reason) { setError(messageOf(reason, "Could not update this dish.")); } finally { setBusy(false); }
  }
  async function togglePlan(planId: number, active: boolean) {
    setBusy(true); setError("");
    try { await foodApi(`/restaurant/plans/${planId}`, { method: "PATCH", body: JSON.stringify({ active }) }); setNotice(active ? "Pass is available to customers." : "Pass is no longer available for purchase."); await refresh(); }
    catch (reason) { setError(messageOf(reason, "Could not update this pass.")); } finally { setBusy(false); }
  }
  async function advance(order: RestaurantOrder) {
    const next: Record<string, string> = { booked: "ready", packing: "ready", ready: "dispatched", dispatched: "delivered" };
    if (!next[order.status]) return;
    setBusy(true);
    setError("");
    try { await foodApi(`/kitchen/bookings/${order.id}/status`, { method: "POST", body: JSON.stringify({ status: next[order.status] }) }); await refresh(); }
    catch (reason) { setError(messageOf(reason, "Could not update pickup status.")); }
    finally { setBusy(false); }
  }
  const serviceSlots = data.restaurant_slots ?? [];
  return <div className="mc-content">
    <div className="mc-channel-banner"><span className="mc-channel-icon">✦</span><div><strong>{restaurant.name}</strong><span>Restaurant owner workspace · pickup at {restaurant.pickup_location}</span></div><span className="mc-state state-ready">Your restaurant</span></div>
    {error && <p className="mc-alert mc-error" role="alert">{error}</p>}{notice && <p className="mc-alert mc-success" role="status">{notice}</p>}
    <SectionHeading kicker="YOUR KITCHEN" title="Restaurant orders" trailing={`${orders.length} active pickups`} />
    {orders.length === 0 ? <EmptyState title="No restaurant pickups yet" message="Your bookings will appear here, grouped by pickup time and dish." /> : <div className="mc-pack-groups">{orderGroups.map(([key, group]) => { const order = group[0]; const next: Record<string, string> = { booked: "Mark ready", packing: "Mark ready", ready: "Hand to rider", dispatched: "Mark delivered" }; return <article className="mc-pack-group" key={key}><div className="mc-pack-heading"><span className="mc-channel-tag restaurant">CUSTOMER ORDERS</span><span>{dateTime(order.service_at)} IST</span></div><h2>{order.dish_name}</h2><div className="mc-pack-location">{order.location} · {group.length} order{group.length === 1 ? "" : "s"}</div><div className="mc-pack-names">{group.map((item) => <div key={item.id}><span>{item.customer_name}<br /><small className={`mc-state state-${item.status}`}>{statusText(item.status)}</small></span><span className="mc-stock-count">{item.quantity} · {item.available_portions} portions left</span>{next[item.status] && <button className="mc-button mc-small mc-amber" disabled={busy} onClick={() => void advance(item)}>{next[item.status]}</button>}</div>)}</div></article>; })}</div>}
    {data.workplace_packing_list && <KitchenHome data={{ ...data, packing_list: data.workplace_packing_list }} refresh={refresh} />}
    <details className="mc-settings"><summary>Kitchen settings</summary>
    <div className="mc-owner-grid"><section className="mc-owner-card"><SectionHeading kicker="YOUR MENU" title="Dishes" />{(data.dishes ?? []).map((dish) => <div className="mc-owner-list-row" key={dish.id}><span><strong>{dish.name}</strong><small>{dish.description}</small></span><button className="mc-button mc-small mc-secondary" disabled={busy} onClick={() => void toggleDish(dish.id, !dish.active)}>{dish.active ? "Hide dish" : "Make live"}</button></div>)}<form className="mc-owner-form" onSubmit={(event) => void saveDish(event)}><label>Dish name<input value={dishName} onChange={(event) => setDishName(event.target.value)} required maxLength={120} /></label><label>Description<input value={dishDescription} onChange={(event) => setDishDescription(event.target.value)} /></label><label>Portions per open pickup<input type="number" min={1} max={500} value={initialPortions} onChange={(event) => setInitialPortions(event.target.value)} required /></label><button className="mc-button mc-amber" disabled={busy}>Add dish</button></form></section>
      <section className="mc-owner-card"><SectionHeading kicker="SELL A PASS" title="Restaurant plans" />{(data.plans ?? []).map((plan) => <div className="mc-owner-list-row" key={plan.id}><span><strong>{plan.name}</strong><small>{plan.included_meals} meals · {plan.validity_days} days</small></span><span className="mc-owner-price">{money(plan.price_cents)}</span><button className="mc-button mc-small mc-secondary" disabled={busy} onClick={() => void togglePlan(plan.id, !plan.active)}>{plan.active ? "Unpublish" : "Publish"}</button></div>)}<form className="mc-owner-form" onSubmit={(event) => void savePlan(event)}><label>Pass name<input value={planName} onChange={(event) => setPlanName(event.target.value)} required /></label><div className="mc-form-pair"><label>Meals<input type="number" min={1} value={planMeals} onChange={(event) => setPlanMeals(event.target.value)} required /></label><label>Price (₹)<input type="number" min={1} value={planPrice} onChange={(event) => setPlanPrice(event.target.value)} required /></label><label>Validity (days)<input type="number" min={1} value={planValidity} onChange={(event) => setPlanValidity(event.target.value)} required /></label></div><button className="mc-button mc-amber" disabled={busy}>Publish new pass</button></form></section></div>
    <div className="mc-owner-grid"><section className="mc-owner-card"><SectionHeading kicker="ADD A PICKUP" title="Publish a service slot" /><form className="mc-owner-form" onSubmit={(event) => void publishSlot(event)}><label>Shift starting date<input type="date" value={shiftDate} onChange={(event) => setShiftDate(event.target.value)} required /></label><label>Pickup break time<input type="time" value={serviceTime} onChange={(event) => setServiceTime(event.target.value)} required /><small>A Saturday 1:00 AM break can belong to Friday’s shift.</small></label><div className="mc-form-pair"><label>Break capacity<input type="number" min={1} value={capacity} onChange={(event) => setCapacity(event.target.value)} required /></label><label>Portions per dish<input type="number" min={1} value={stockPerDish} onChange={(event) => setStockPerDish(event.target.value)} required /></label></div><button className="mc-button mc-amber" disabled={busy}>Publish pickup slot</button></form></section>
      <section className="mc-owner-card"><SectionHeading kicker="PORTIONS PER SERVICE" title="Pickup stock" />{serviceSlots.length === 0 ? <p className="mc-muted-copy">Publish a service slot to set portions for each live dish.</p> : serviceSlots.map((slot) => <div className="mc-stock-row" key={`${slot.id}-${slot.dish_id}`}><div><strong>{slot.dish_name}</strong><small>{dateTime(slot.service_at)} · {slot.location} · {slot.available_portions} remaining</small></div><label>Set portions<input type="number" min={0} aria-label={`${slot.dish_name} portions for ${dateTime(slot.service_at)}`} value={stock[`${slot.id}-${slot.dish_id}`] ?? String(slot.available_portions)} onChange={(event) => setStock((current) => ({ ...current, [`${slot.id}-${slot.dish_id}`]: event.target.value }))} /></label><button className="mc-button mc-small mc-secondary" disabled={busy} onClick={() => void updateStock(slot.id, slot.dish_id)}>Save</button></div>)}</section></div>
    </details>
  </div>;
}

function SectionHeading({ kicker, title, trailing }: { kicker: string; title: string; trailing?: string }) {
  return <div className="mc-section-heading"><div><p className="mc-kicker">{kicker}</p><h2>{title}</h2></div>{trailing && <span className="mc-heading-trailing">{trailing}</span>}</div>;
}

function EmptyState({ title, message }: { title: string; message: string }) {
  return <div className="mc-empty"><span aria-hidden="true">✦</span><h2>{title}</h2><p>{message}</p></div>;
}

function statusText(status: string): string {
  const labels: Record<string, string> = {
    booked: "Order received",
    packing: "Preparing",
    ready: "Ready for pickup",
    dispatched: "With rider",
    delivered: "Delivered",
    collected: "Collected",
    cancelled: "Cancelled",
  };
  return labels[status] ?? status.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function orderStatusMessage(status: string): string {
  const messages: Record<string, string> = {
    booked: "Order confirmed. The kitchen will prepare it for this break.",
    packing: "The kitchen is preparing your order.",
    ready: "Your meal is ready at the restaurant pickup counter.",
    dispatched: "Your order is with the rider.",
    delivered: "Your order has been delivered.",
    collected: "Pickup confirmed. Enjoy your meal.",
    cancelled: "This booking was cancelled.",
  };
  return messages[status] ?? statusText(status);
}
