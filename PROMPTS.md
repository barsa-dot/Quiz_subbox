# Midnight Canteen conversion prompts

## Start here — paste this into the existing VS Code Codex chat

Read README.md and PROMPTS.md in the project root. Midnight Canteen is the new product direction. Switch from the previous QuizBox task to this conversion and implement milestones 1–7 in order. Inspect the actual code first. Reuse working infrastructure, repository history and existing user edits. Keep the app runnable between milestones. Start the local preview when runnable, tell me the actual URL, and continue working. Follow the Git checkpoint below after each milestone. Finish with verified run commands, demo logins, the demo walkthrough and push status.

## Git checkpoint for every milestone

Check the existing branch, remote, status and diff. Stage only the completed milestone’s changes, run relevant checks, commit with a short message describing the actual change, and push to the existing upstream. Verify the remote contains that commit. Preserve unrelated work. If authentication blocks a push, keep committing locally and report the pending commits. Exclude secrets and local databases.

## 1. Adapt the existing foundation

Inspect the current stack, migrations, auth, layouts, tests, scheduler and payment flow. Reuse suitable components. Introduce employee, shift coordinator and kitchen operator roles with server-side permissions. Scope employees to their own bookings and coordinators to their workplace. Use additive migrations and fictional canteen seed accounts. Preserve existing records and avoid assigning kitchen or coordinator privileges automatically to legacy users. Replace the academic landing pages, navigation and active quiz jobs. Check clean installation and upgrade against a copy of the existing database.

## 2. Sell a plan and publish tonight’s menu

Implement a five-week workplace subscription, simulated payment, receipt and active dates. A repeated payment request must not charge or activate twice. Let the kitchen publish dishes, portions available for a service night, break slots, workplace delivery points, capacities and cutoffs. Seed paneer wraps, lemon rice and egg rolls. Give each shift a starting date and each slot an explicit timestamp. Test a Friday 11 PM slot and Saturday 1 AM slot belonging to the same Friday shift.

## 3. Build the employee booking experience

Make the first mobile screen answer “What can I eat tonight, and when will it arrive?” Use a midnight-blue header, warm cream menu cards, legible type and amber primary actions. Show dish, availability, exact break date and time, and delivery point before confirmation. Support booking, changing and cancelling before cutoff. Enforce one meal per employee per shift, active plan coverage, inventory and slot capacity on the server. Test duplicate clicks, concurrent requests for the last portion, and cutoff boundaries. Show a helpful recovery action when a slot fills.

## 4. Connect break changes to the kitchen

Give the coordinator a booking roster with multi-select and a move preview showing old and new counts. Move all selected bookings in one transaction. Reject the entire change if either slot is locked, the destination lacks space, or any booking is ineligible. Keep dish choices and total boxes consistent. Build the kitchen packing board grouped by shift, slot, workplace and dish, with labelled transitions from booked to packing, dispatched and delivered. Refresh both dashboards after a move. Test the README’s 18/12 to 12/18 example and a failed move into a slot with only five spaces.

## 5. Replace grades with five-week meal history

After the last delivery slot closes and batches are reconciled, generate one summary per employee, including employees with zero bookings. Show reserved and delivered totals, most ordered dishes and a weekly breakdown. Define reserved as confirmed bookings excluding cancellations. Report outstanding deliveries separately. Provide workplace totals for the coordinator. Use actual booking history, preserve previous snapshots and make repeat generation safe. Verify the employee totals reconcile with kitchen delivery records.

## 6. Test and present the conversion

Seed a repeatable fictional night shift with 30 bookings and enough room to move six people. Provide a demo clock so the presenter can move from booking to cutoff and delivery. Verify the happy path and a capacity rejection through the UI. Inspect mobile employee and desktop kitchen views, keyboard navigation, status text, empty states and error feedback. Check the active product screens for leftover academic labels. Run the actual backend tests, frontend checks and production build. Add verified setup commands, preview URLs, demo accounts and a two-minute walkthrough to README.md. Report remaining limitations and the commits actually pushed.

## 7. Add direct restaurant subscriptions

Inspect the completed workplace flow. Extend the existing subscription, receipt, booking and kitchen services to support individual customers and restaurant-owned plans. Keep workplace billing and delivery operational. Allow an individual account without workplace membership. Model the restaurant selling the plan, the customer paying and the restaurant fulfilling each reservation. Seed two fictional restaurants with distinct menus and pickup locations.

Add a mobile “Browse restaurants” screen. Show price, included meals, validity dates, pickup location and available slots before purchase. Let a customer buy a pass with a simulated payment, view the receipt and remaining meals, book a dish, move or cancel before cutoff, and track it through ready and collected. Start with restaurant pickup for personal plans. Deduct one credit per confirmed booking, preserve it on reschedule and restore it once on eligible cancellation. Reject expired passes and cross-restaurant use. Make payment and credit changes safe on retries and concurrent requests.

Give restaurant operators access only to their own menus, plans, orders, stock and packing lists. Where both channels share a kitchen, draw from the same available portions and distinguish pickup from workplace delivery on the packing list. Update five-week reporting so workplace coordinators see only employer-funded activity.

Verify a five-meal pass shows four after booking, four after rescheduling and five after eligible cancellation. Test a repeated payment, a duplicate cancellation, two people requesting the final portion, restaurant isolation and the original workplace demo. Review mobile and desktop screens, update demo instructions, then apply the Git checkpoint.
