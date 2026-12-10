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
python -m backend.quizbox.canteen_seed
python -m uvicorn backend.quizbox.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, start the web app:

```powershell
npm.cmd run dev -- --host 127.0.0.1
```

Open **http://localhost:5173**. Vite forwards `/api` requests to the local API at `http://127.0.0.1:8000`. The SQLite database is created at `backend/quizbox.db`; it is ignored by Git. Set `QUIZBOX_DATABASE` to use another database file. If port 8000 is in use, start Uvicorn on a free port and set `$env:MC_API_TARGET` to its URL before starting Vite.

### Demo accounts

| Role | Email | Password |
|---|---|---|
| Personal customer | `customer@midnight.test` | `customer123` |
| Second customer (for stock races) | `customer2@midnight.test` | `customer123` |
| Workplace employee | `employee@midnight.test` | `employee123` |
| Shift coordinator | `coordinator@midnight.test` | `coordinator123` |
| Kitchen operator | `kitchen@midnight.test` | `kitchen123` |
| Copper Kettle owner | `copper@midnight.test` | `restaurant123` |
| Night Owl owner | `nightowl@midnight.test` | `restaurant123` |

### Try a five-meal restaurant pass

1. Sign in as `customer@midnight.test` / `customer123`.
2. Compare the two restaurant cards, including their five-meal price, validity, menu, pickup address and available breaks.
3. Buy a pass; the simulated receipt and five-credit balance appear on the customer dashboard.
4. Reserve a dish for Friday at 11 PM. The balance becomes four. Move the same booking to Saturday at 1 AM; it stays at four. Cancel before the two-hour cutoff; the balance returns to five.
5. To see the restaurant fulfil the order, sign in as `copper@midnight.test` / `restaurant123`, advance the order from booked to packing to ready, then return to the customer account and mark it collected.

The two breaks belong to the same Friday shift even though one occurs after midnight. Payments are simulated; no card details or real payment provider are used.

### Workplace demo

To load the repeatable 30-booking coordinator example (18 at Friday 11 PM and 12 at Saturday 1 AM), run this once after the regular seed:

```powershell
python -m backend.quizbox.canteen_seed --workplace-demo
```

Sign in as the coordinator, select six 11 PM bookings, and move them to 1 AM. The preview and resulting roster should show 12 and 18 boxes. Use the simulated service clock to close slots and generate the five-week employee report, including employees with no bookings. Restaurant passes and pickups remain separate from the employer-funded plan and report.

For a clean canteen-only reset while preserving the original QuizBox tables and records:

```powershell
python -m backend.quizbox.canteen_seed --reset-canteen --workplace-demo
```

### Checks

```powershell
python -m pytest -q
npm.cmd test
npm.cmd run build
```

## Deploy on Vercel

Vercel builds the React frontend. Run the FastAPI backend as a native Python web service on Render so SQLite can use a persistent disk.

1. Push the deployment changes to your GitHub repository and import the repository into Vercel. The project uses the repository root and outputs `dist`.
2. Create a **Python** web service on Render from the same repository. Use `pip install -r requirements.txt` as the build command and `uvicorn backend.quizbox.hosted:app --host 0.0.0.0 --port $PORT` as the start command.
3. Attach a Render persistent disk at `/var/data` and set `QUIZBOX_DATABASE=/var/data/quizbox.db`. Set `CANTEEN_FRONTEND_ORIGIN` to your Vercel production origin, such as `https://midnight-canteen.vercel.app`. A persistent disk requires a paid Render service.
4. Set `VITE_CANTEEN_API_ORIGIN` in Vercel to the HTTPS origin assigned by Render, such as `https://midnight-canteen-api.onrender.com`, and redeploy the frontend.
5. For a fictional demo, run `python -m backend.quizbox.canteen_seed` in the Render service shell. Then try the Customer sign-in on the Vercel site. The API starts with an empty database, and the seed creates publicly documented demo accounts. Use fictional data for this demo.

See the [Render FastAPI guide](https://render.com/docs/deploy-fastapi) and [persistent disk setup](https://render.com/docs/disks).
