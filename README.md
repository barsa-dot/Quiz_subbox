# QuizBox

QuizBox is a local subscription-based quiz service for university departments. A department subscribes to a five-week digital quiz pack for a class. The teacher prepares the questions and sets a weekly schedule. Each week, students receive a quiz, submit their answers and see their marks. The teacher can follow the class’s progress without collecting scores by hand.

## From signup to the fifth week

1. A department admin selects a quiz pack and records a simulated payment.
2. A teacher assigns the pack to a section, sets the release dates and deadlines, and previews all five quizzes.
3. Students take each quiz during its scheduled window. Their marks appear in the teacher’s roster after submission.
4. Once the fifth deadline passes, the teacher receives a profile for every enrolled student, including anyone who missed all five quizzes.

## What the teacher sees

Each profile includes the student’s name and roll number, weekly scores, missed quizzes, completion rate, quiz grade and marks by topic. Completion counts submitted quizzes. The current quiz grade uses points earned across quizzes whose deadlines have passed. A missed quiz earns zero after its deadline.

For example, a student who scores **8, 7, missed, 9 and 6** on five ten-mark quizzes has completed **4/5 (80%)**. Their five-week quiz grade is **30/50 (60%)**, and their average on submitted quizzes is **30/40 (75%)**.

## Project scope

The subscription product is a digital quiz pack, the subscriber is a department, and delivery happens when a scheduled quiz opens for its section. The app uses React with TypeScript and Vite, FastAPI and SQLite.

## Local setup

Requirements: Python 3.11+ and Node.js 20+.

```powershell
python -m pip install -r requirements.txt
npm install
python -m backend.quizbox.seed --reset
```

Start the API, scheduler and frontend in three separate terminals from the repository root:

```powershell
python -m uvicorn backend.quizbox.main:app --reload
```

```powershell
python -m backend.quizbox.worker
```

```powershell
npm run dev
```

Open the Vite URL printed by `npm run dev` (normally http://localhost:5173).
The local SQLite database is `backend/quizbox.db`; it is ignored by Git.
The worker checks the Asia/Kolkata schedule every 15 seconds and safely catches
up after a restart. Use `python -m backend.quizbox.worker --once` to process due
events once.

## Demo accounts

| Role | Username | Password |
| --- | --- | --- |
| Department admin | `admin@quizbox.test` | `admin123` |
| Teacher | `teacher@quizbox.test` | `teacher123` |
| Student (Anaya Sharma) | `anaya@quizbox.test` | `student123` |
| Student (Rohan Kapoor) | `rohan@quizbox.test` | `student123` |
| Student (Meera Iyer) | `meera@quizbox.test` | `student123` |
| Student (Kabir Shah) | `kabir@quizbox.test` | `student123` |
| Student (Zoya Fernandes) | `zoya@quizbox.test` | `student123` |

These are fictional local-only accounts. The API stores only PBKDF2 password hashes and opaque session-token hashes. Role checks and teacher-to-section roster checks are enforced by the API.

## Five-week demo and walkthrough

Run the end-to-end simulation from a fresh demo database:

```powershell
python -m backend.quizbox.demo
```

The command resets only `backend/quizbox-demo.db` by default (not your regular
`backend/quizbox.db`), simulates the admin payment, builds and schedules five
quizzes, advances the Asia/Kolkata clock through release and deadline events,
submits and scores work, and verifies the final reports. It includes a student
who completes all quizzes, one who completes some, a student who submits zero
marks, and Zoya, who attempts none. The verified worked-example profile is
Rohan Kapoor: **4 of 5 submitted**, **30 of 50 marks (60%)**, and **30 of 40
attempted marks (75%)**. Zoya's profile is **0 of 5 submitted** and **0 of 50**.

To open the completed demo in the browser, set the API to the demo database
before starting it:

```powershell
$env:QUIZBOX_DATABASE = "backend\quizbox-demo.db"
python -m uvicorn backend.quizbox.main:app --reload
```

In another terminal run `npm run dev`, then sign in as the teacher. Search the
roster for Rohan or Zoya and open their names to inspect the five-week profiles.
The same demo database is also available to student accounts. If you explicitly
set `QUIZBOX_DATABASE` before running the demo command, that database is reset
instead of the dedicated demo database.

For a live presentation, sign in as the department admin and activate the
simulated pack; sign in as the teacher to edit all five weekly question packs,
preview delivery dates and schedule the cycle; then sign in as Anaya and Rohan
to take open quizzes and compare marks in the teacher roster. The scheduler
closes deadlines and creates the final report automatically. To drive the final
report quickly and repeatably, use the demo command above.

Payments are simulated (no payment provider or real charge). The sample data
contains one department section, and accounts are intended for local demos.

## Checks

```powershell
python -m pytest -q
npm test
npm run build
```
