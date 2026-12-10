# Midnight Canteen

Midnight Canteen is a meal-box subscription for teams working overnight. An employer buys a five-week plan, employees choose meals for their breaks, and the kitchen gets a packing list for each workplace and delivery slot.

## Subscribe directly to a restaurant

An individual can browse participating restaurants, compare their menus, pickup locations, available nights, prices and included meals, then subscribe without an employer account. For example, a customer buys a five-dinner pass at a fictional Bengaluru restaurant, reserves a paneer wrap for Friday at 11 PM, and sees four meals available. Moving pickup to Saturday at 1 AM keeps the same reservation. Cancelling before cutoff returns the meal credit.

The restaurant manages its own menu, plans, stock and pickup slots. Its packing list labels personal pickups separately from workplace deliveries. Each pass is valid only at the restaurant that sold it.

## A night at the canteen

On Friday, 18 employees book the 11 PM delivery and 12 book the 1 AM delivery. Before the kitchen starts packing, six people move to the later break. The coordinator selects those six bookings and changes their slot. The kitchen now needs 12 boxes at 11 PM on Friday and 18 at 1 AM on Saturday. All 30 employees keep their meal choices. The employer pays once for the plan.

## Who uses it

| Role | What they do |
|---|---|
| Employee | Browse tonight’s menu, reserve one meal per shift, change the break slot before cutoff and track the box. |
| Shift coordinator | Manage the workplace subscription and simulated payment receipt, reschedule team breaks, and review delivery history. |
| Kitchen operator | Publish dishes and available portions, set slot capacities and cutoffs, pack by dish and workplace, and mark batches dispatched and delivered. |

## Operating rules

- A shift belongs to its starting date in Asia/Kolkata. Display the actual calendar date beside every delivery time, especially after midnight.
- Each active plan covers one box per enrolled employee per shift. Moving a booking retains the dish and entitlement. Accept a group move only when every selected booking can move.
- At cutoff the kitchen locks the packing list. The five-week summary shows each employee’s reserved and delivered meals and the workplace totals by dish and break slot.

## Run locally (Windows PowerShell)

From the repository root, install the existing dependencies once:

```powershell
python -m pip install -r requirements.txt
npm.cmd install
```

In the first terminal, seed the fictional canteen accounts, menus, plans and five-week pickup schedule, then start the API:

```powershell
python -m backend.quizbox.canteen_seed --simple-demo
python -m uvicorn backend.quizbox.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, start the web app:

```powershell
npm.cmd run dev -- --host 127.0.0.1
```

Open **http://localhost:5173**. Vite forwards `/api` requests to the local API at `http://127.0.0.1:8000`. The SQLite database is created at `backend/quizbox.db`; it is ignored by Git. Set `QUIZBOX_DATABASE` to use another database file. If port 8000 is in use, start Uvicorn on a free port and set `$env:MC_API_TARGET` to its URL before starting Vite.

### Demo sign-in

| Role | Email | Password |
|---|---|---|
| Customer | `customer@midnight.test` | `customer123` |
| Kitchen | `copper@midnight.test` | `restaurant123` |
| Coordinator | `coordinator@midnight.test` | `coordinator123` |

### Try a five-meal restaurant pass

1. Sign in as `customer@midnight.test` / `customer123`.
2. Open the Copper Kettle Kitchen menu and check the five-meal price and pickup address.
3. Buy a pass; the simulated receipt and five-credit balance appear on the customer dashboard.
4. Reserve a dish for Friday at 11 PM. The balance becomes four. Move the same booking to Saturday at 1 AM; it stays at four. Cancel before the two-hour cutoff; the balance returns to five.
5. To see the restaurant fulfil the order, sign in as `copper@midnight.test` / `restaurant123` and advance it from **Start preparing** to **Mark ready** to **Hand to rider**. The customer dashboard updates automatically while open and shows **Preparing**, **Ready for pickup**, and **With rider**. The customer can confirm receipt with **Mark received**; for counter pickup, use **Mark collected** while the order is ready instead.

The two breaks belong to the same Friday shift even though one occurs after midnight. Payments are simulated; no card details or real payment provider are used.

Choose an available item, the quantity, and an offered pickup time. Pickup times show how many portions are left for that item. An order deducts one portion and one pass credit per meal, and eligible cancellations restore both.

The Kitchen sees orders grouped by pickup time and dish. **Mark ready** and **Hand to rider** update the customer's order status. Customer and Kitchen tabs in the same browser notify each other after changes. Visible dashboards on other devices check every two seconds. Sign in to the two roles in separate tabs.

When adding a dish, enter **Portions per open pickup**. Customers can order it at existing open pickup times. If the kitchen has no upcoming pickup times, publish one in **Kitchen settings**.

In **Kitchen availability**, the Coordinator can close or reopen a kitchen for new orders or mark a dish sold out across its pickup times. Previously placed orders stay on the packing list.

### Add a kitchen

Sign in as **Coordinator** and open **Add kitchen**. Enter its name, pickup address, and a separate sign-in email and password. Sign in with the new kitchen's credentials, open **Kitchen settings**, and add dishes, publish a meal pass, and set pickup times and portions. A published pass makes the kitchen visible in the customer catalog.

### Workplace demo

To load the repeatable 30-booking coordinator example (18 at Friday 11 PM and 12 at Saturday 1 AM), run this once after the regular seed:

```powershell
python -m backend.quizbox.canteen_seed --workplace-demo
```

Sign in as the coordinator, select six 11 PM bookings, and move them to 1 AM. The preview and resulting roster should show 12 and 18 boxes. Use the simulated service clock to close slots and generate the five-week employee report, including employees with no bookings. Restaurant passes and pickups remain separate from the employer-funded plan and report.

For a clean canteen-only reset while preserving the original QuizBox tables and records:

```powershell
python -m backend.quizbox.canteen_seed --reset-canteen --simple-demo --workplace-demo
```

### Checks

```powershell
python -m pytest -q
npm.cmd test
npm.cmd run build
```

## Deploy on Vercel

Vercel serves the React frontend and FastAPI together. Turso stores the data outside the Vercel function so bookings survive restarts.

1. Create a libSQL database in Turso and generate a database token.
2. Add `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` to the Vercel project's Production environment variables. Leave `VITE_CANTEEN_API_ORIGIN` unset so the frontend calls the API on the same Vercel address.
3. Set the same two variables in your local terminal, then run `python -m pip install -r requirements.txt` and `python -m backend.quizbox.canteen_seed --simple-demo` to create the schema and fictional demo accounts in Turso. Use a dedicated database for this demo because its account passwords are public.
4. Redeploy in Vercel and try the Customer sign-in.
