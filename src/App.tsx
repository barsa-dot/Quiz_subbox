import { useEffect, useState, type FormEvent } from "react";
import { api, type Role, type User } from "./api";

type StudentSummary = { student: { name: string; roll_number: string }; section: string; weeks: unknown[] };
type RosterStudent = { id: number; full_name: string; roll_number: string };
type TeacherRoster = { section: string; students: RosterStudent[] };
type AdminSubscription = {
  id?: number;
  status: string;
  plan_name?: string;
  amount_cents?: number;
  activated_at?: string | null;
};
type AdminReceipt = {
  receipt_number: string;
  amount_cents: number;
  payment_method: string;
  paid_at: string;
};
type AdminSummary = {
  department: string;
  subscription: AdminSubscription;
  receipt: AdminReceipt | null;
  sections: { id: number; name: string }[];
};

const demoAccounts: Record<Role, { username: string; password: string }> = {
  student: { username: "anaya@quizbox.test", password: "student123" },
  teacher: { username: "teacher@quizbox.test", password: "teacher123" },
  admin: { username: "admin@quizbox.test", password: "admin123" },
};

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!localStorage.getItem("quizbox-token")) return;
    api<User>("/me").then(setUser).catch((reason: Error) => {
      localStorage.removeItem("quizbox-token");
      setError(reason.message);
    });
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await api<{ token: string; user: User }>("/login", {
        method: "POST",
        body: JSON.stringify({
          username: form.get("username"),
          password: form.get("password"),
        }),
      });
      localStorage.setItem("quizbox-token", result.token);
      setUser(result.user);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  }

  function signOut() {
    void api("/logout", { method: "POST" }).catch(() => undefined);
    localStorage.removeItem("quizbox-token");
    setUser(null);
  }

  if (!user) {
    return <Login onSubmit={signIn} busy={busy} error={error} />;
  }
  return <Dashboard user={user} onSignOut={signOut} />;
}

function Login({ onSubmit, busy, error }: {
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  busy: boolean;
  error: string;
}) {
  const [selectedRole, setSelectedRole] = useState<Role>("student");
  const credentials = demoAccounts[selectedRole];

  return (
    <main className="login-shell">
      <section className="login-card">
        <Brand />
        <p className="eyebrow">YOUR CLASS, IN SYNC</p>
        <h1>Small steps.<br />Stronger learning.</h1>
        <p className="muted">Weekly quizzes that make progress visible — for every student and every class.</p>
        <form className="login-form" onSubmit={onSubmit} key={selectedRole}>
          <label htmlFor="username">University email</label>
          <input id="username" name="username" type="email" autoComplete="username" defaultValue={credentials.username} required />
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" defaultValue={credentials.password} required />
          {error && <p className="alert error" role="alert">{error}</p>}
          <button className="button primary full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
        <div className="demo-access">
          <div className="demo-title"><span>DEMO ACCESS</span><span className="dot" /></div>
          <div className="role-switch" aria-label="Select demo account">
            {(["student", "teacher", "admin"] as Role[]).map((role) => (
              <button
                className={selectedRole === role ? "role-option selected" : "role-option"}
                key={role}
                onClick={() => setSelectedRole(role)}
                type="button"
              >
                {role === "admin" ? "Dept. admin" : role[0].toUpperCase() + role.slice(1)}
              </button>
            ))}
          </div>
          <span className="tiny muted">Fictional demo accounts · no real student data</span>
        </div>
      </section>
      <aside className="login-aside">
        <div className="aside-copy">
          <span className="aside-kicker">NORTHBRIDGE UNIVERSITY</span>
          <h2>Make the next<br />week count.</h2>
          <p>One thoughtful quiz at a time. A clearer picture of learning, five weeks at a time.</p>
        </div>
        <div className="aside-foot"><span>WEEKLY QUIZ PACK</span><span>01 — 05</span></div>
      </aside>
    </main>
  );
}

function Brand() {
  return <div className="brand"><span className="brand-mark">Q</span><span>quizbox</span></div>;
}

function Dashboard({ user, onSignOut }: { user: User; onSignOut: () => void }) {
  const [data, setData] = useState<StudentSummary | TeacherRoster | AdminSummary | null>(null);
  const [error, setError] = useState("");
  const rolePath = {
    student: "/student/dashboard",
    teacher: "/teacher/roster",
    admin: "/admin/dashboard",
  }[user.role];

  useEffect(() => {
    api<StudentSummary | TeacherRoster | AdminSummary>(rolePath)
      .then(setData)
      .catch((reason: Error) => setError(reason.message));
  }, [rolePath]);

  const roleLabel = user.role === "admin" ? "Department admin" : user.role[0].toUpperCase() + user.role.slice(1);
  return (
    <div className="app-shell">
      <header className="topbar">
        <Brand />
        <div className="topbar-right">
          <span className="role-badge">{roleLabel}</span>
          <span className="avatar">{user.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("")}</span>
          <button className="text-button" onClick={onSignOut}>Sign out</button>
        </div>
      </header>
      <main className="dashboard">
        <div className="page-heading">
          <div>
            <p className="eyebrow">{user.role === "student" ? user.section_name : user.department_name}</p>
            <h1>{user.role === "student" ? `Hello, ${user.full_name.split(" ")[0]}.` : user.role === "teacher" ? "Your class" : "Department overview"}</h1>
            <p className="muted">{user.role === "student" ? "A little progress adds up. Here’s where you are this week." : user.role === "teacher" ? "Keep a clear view of every learner and every week." : "Manage your department’s weekly learning pack."}</p>
          </div>
          {user.role === "student" && <div className="date-chip">FIVE-WEEK QUIZ CYCLE</div>}
        </div>
        {error ? <div className="alert error" role="alert">{error}</div> : !data ? <div className="loading-card">Loading your workspace…</div> : (
          user.role === "student" ? <StudentHome data={data as StudentSummary} user={user} /> :
            user.role === "teacher" ? <TeacherHome data={data as TeacherRoster} /> :
              <AdminHome data={data as AdminSummary} />
        )}
      </main>
    </div>
  );
}

function StudentHome({ data, user }: { data: StudentSummary; user: User }) {
  return (
    <>
      <section className="hero-card student-hero">
        <div>
          <span className="status-pill status-open">● &nbsp;Week one · Ready</span>
          <h2>Your first quiz is<br className="desktop-break" /> just around the corner.</h2>
          <p>Weekly quizzes and your results will show up here.</p>
        </div>
        <div className="hero-art" aria-hidden="true"><div className="orbit"><span>✦</span></div><div className="art-note">01<br /><small>OF 05</small></div></div>
        <div className="student-meta"><span><small>SECTION</small>{data.section}</span><span><small>ROLL NUMBER</small>{user.roll_number}</span></div>
      </section>
      <section className="section-block">
        <div className="section-heading"><div><p className="eyebrow">YOUR JOURNEY</p><h2>Five weeks, one step at a time</h2></div><span className="muted tiny">0 of 5 complete</span></div>
        <div className="week-strip">{[1, 2, 3, 4, 5].map((week) => <div className="week-step" key={week}><span className="week-number">{String(week).padStart(2, "0")}</span><span className="week-line" /><small>Week {week}</small></div>)}</div>
      </section>
    </>
  );
}

function TeacherHome({ data }: { data: TeacherRoster }) {
  const [search, setSearch] = useState("");
  const students = data.students.filter((student) => `${student.full_name} ${student.roll_number}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <section className="section-block">
      <div className="stat-grid">
        <div className="stat-card"><span>ENROLLED STUDENTS</span><strong>{data.students.length}</strong><small>in your section</small></div>
        <div className="stat-card"><span>QUIZ CYCLE</span><strong>5 weeks</strong><small>weekly check-ins</small></div>
        <div className="stat-card"><span>SECTION</span><strong className="stat-section">{data.section}</strong><small>Northbridge University</small></div>
      </div>
      <div className="section-heading roster-head"><div><p className="eyebrow">CLASS ROSTER</p><h2>Your students</h2></div><label className="search-wrap"><span className="sr-only">Search by student name or roll number</span><span aria-hidden="true">⌕</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search students…" /></label></div>
      <div className="table-card"><table><thead><tr><th>STUDENT</th><th>ROLL NO.</th><th>QUIZ STATUS</th><th>GRADE</th></tr></thead><tbody>
        {students.map((student) => <tr key={student.id}><td><span className="student-name">{student.full_name}</span></td><td>{student.roll_number}</td><td><span className="status-pill status-upcoming">Cycle not started</span></td><td className="grade-muted">—</td></tr>)}
        {students.length === 0 && <tr><td colSpan={4} className="empty-cell">No students match “{search}”. Try a name or roll number.</td></tr>}
      </tbody></table></div>
      <ScheduleBuilder />
    </section>
  );
}

function AdminHome({ data }: { data: AdminSummary }) {
  const [current, setCurrent] = useState(data);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function choosePack() {
    setBusy(true);
    setError("");
    try {
      const pending = await api<{ id: number; status: string }>("/admin/subscription", {
        method: "POST",
        body: JSON.stringify({}),
      });
      setPendingId(pending.id);
      setCurrent({ ...current, subscription: { id: pending.id, status: "pending", plan_name: "Digital Weekly Quiz Pack · Five Weeks" } });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not select the pack.");
    } finally {
      setBusy(false);
    }
  }

  async function pay() {
    if (!pendingId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/admin/subscriptions/${pendingId}/simulate-payment`, { method: "POST" });
      const latest = await api<AdminSummary>("/admin/dashboard");
      setCurrent(latest);
      setPendingId(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The simulated payment failed.");
    } finally {
      setBusy(false);
    }
  }

  const active = current.subscription.status === "active";
  const pending = current.subscription.status === "pending";
  return (
    <section className="admin-layout">
      <div className="hero-card admin-card"><p className="eyebrow">DIGITAL QUIZ PACK</p><h2>A five-week rhythm<br />for better learning.</h2><p>One weekly pack for your department, with a clear simulated receipt.</p><span className={active ? "status-pill status-submitted" : pending ? "status-pill status-upcoming" : "status-pill status-missed"}>● &nbsp;{active ? "Subscription active" : pending ? "Payment pending" : "No active subscription"}</span></div>
      <div className="subscription-card"><p className="eyebrow">YOUR DEPARTMENT</p><h2>{current.department}</h2><p className="muted">Choose and activate a pack for your sections.</p>
        <div className="plan-card"><div><span className="eyebrow">FIVE-WEEK PLAN</span><strong>Digital Weekly Quiz Pack</strong><small>Five weekly MCQ quizzes · one section</small></div><strong className="price">₹2,999</strong></div>
        {error && <p className="alert error" role="alert">{error}</p>}
        {!active && !pending && <button className="button primary" disabled={busy} onClick={choosePack}>{busy ? "Preparing checkout…" : "Select this pack"}</button>}
        {pending && <div className="payment-confirm"><p><strong>Demo payment</strong><br /><span className="muted">No real charge will be made. This activates the pack for your department.</span></p><button className="button primary" disabled={busy} onClick={pay}>{busy ? "Activating…" : "Confirm simulated payment"}</button></div>}
        {active && <div className="success-panel"><span className="status-pill status-submitted">● &nbsp;Active</span><p><strong>{current.subscription.plan_name}</strong><br /><span className="muted">Serves {current.sections.length} section{current.sections.length === 1 ? "" : "s"} in this department.</span></p>
          {current.sections.map((section) => <div className="section-row" key={section.id}><span className="section-avatar">CS</span><span><strong>{section.name}</strong><small>Northbridge University</small></span><span className="status-pill status-submitted">Included</span></div>)}
          {current.receipt && <p className="receipt-line">Receipt <strong>{current.receipt.receipt_number}</strong> · ₹{(current.receipt.amount_cents / 100).toLocaleString("en-IN")} · {current.receipt.payment_method}</p>}
        </div>}
      </div>
    </section>
  );
}

type QuizQuestionDraft = { prompt: string; topic: string; choices: string; correct_index: number; points: number };
type QuizPackDraft = { topic: string; questions: QuizQuestionDraft[] };
type ScheduleDate = { week: string; opens_at: string; deadline_at: string; opens_label: string; deadline_label: string };

const sampleTopics = ["Data structures", "Algorithm analysis", "Relational databases", "Web fundamentals", "Operating systems"];
const sampleQuestions = [
  ["Which structure follows FIFO order?", "Which operation adds an item to a queue?"],
  ["What is the time complexity of binary search?", "Which notation describes an upper asymptotic bound?"],
  ["Which key uniquely identifies a table row?", "What does a foreign key reference?"],
  ["Which protocol securely transfers web pages?", "Which HTML element represents the main page content?"],
  ["Which component schedules processes?", "What is a process waiting for I/O called?"],
];

function initialPacks(): QuizPackDraft[] {
  return sampleTopics.map((topic, index) => ({
    topic,
    questions: sampleQuestions[index].map((prompt) => ({
      prompt,
      topic,
      choices: "Option A | Option B | Option C | Option D",
      correct_index: 0,
      points: 5,
    })),
  }));
}

function localDate(daysFromNow: number): string {
  const value = new Date();
  value.setDate(value.getDate() + daysFromNow);
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function ScheduleBuilder() {
  const [setup, setSetup] = useState<{ section: { id: number; name: string }; subscription: { status: string } } | null>(null);
  const [packs, setPacks] = useState<QuizPackDraft[]>(initialPacks);
  const [startDate, setStartDate] = useState(localDate(1));
  const [releaseTime, setReleaseTime] = useState("09:00");
  const [deadlineDays, setDeadlineDays] = useState(6);
  const [schedule, setSchedule] = useState<ScheduleDate[] | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<typeof setup>("/teacher/setup").then(setSetup).catch((reason: Error) => setError(reason.message));
  }, []);

  function updatePack(index: number, patch: Partial<QuizPackDraft>) {
    setPacks((current) => current.map((pack, packIndex) => packIndex === index ? { ...pack, ...patch } : pack));
    setSchedule(null);
  }

  function updateQuestion(packIndex: number, questionIndex: number, patch: Partial<QuizQuestionDraft>) {
    setPacks((current) => current.map((pack, index) => index !== packIndex ? pack : {
      ...pack,
      questions: pack.questions.map((question, itemIndex) => itemIndex === questionIndex ? { ...question, ...patch } : question),
    }));
    setSchedule(null);
  }

  function addQuestion(packIndex: number) {
    const topic = packs[packIndex].topic;
    setPacks((current) => current.map((pack, index) => index !== packIndex ? pack : {
      ...pack,
      questions: [...pack.questions, { prompt: "", topic, choices: "Option A | Option B", correct_index: 0, points: 5 }],
    }));
    setSchedule(null);
  }

  async function preview() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{ schedule: ScheduleDate[] }>("/teacher/cycles/preview", {
        method: "POST",
        body: JSON.stringify({ start_date: startDate, release_time: releaseTime, deadline_days: deadlineDays }),
      });
      setSchedule(result.schedule);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not preview the schedule.");
      setSchedule(null);
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ id: number; roster_size: number }>("/teacher/cycles", {
        method: "POST",
        body: JSON.stringify({
          start_date: startDate,
          release_time: releaseTime,
          deadline_days: deadlineDays,
          packs: packs.map((pack) => ({
            topic: pack.topic,
            questions: pack.questions.map((question) => ({
              prompt: question.prompt,
              topic: question.topic,
              choices: question.choices.split("|").map((choice) => choice.trim()),
              correct_index: question.correct_index,
              points: question.points,
            })),
          })),
        }),
      });
      setNotice(`Cycle #${result.id} scheduled for ${result.roster_size} enrolled students. The roster and questions are now frozen for this cycle.`);
      setSchedule(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the quiz cycle.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="schedule-card">
      <div className="section-heading"><div><p className="eyebrow">FIVE-WEEK CYCLE</p><h2>Schedule your quizzes</h2></div></div>
      {!setup ? <p className="muted">Loading section and subscription…</p> : setup.subscription.status !== "active" ? (
        <div className="alert info">An active department subscription is required before this section can be scheduled.</div>
      ) : (
        <>
          <p className="muted schedule-intro">For <strong>{setup.section.name}</strong>. Releases use Asia/Kolkata local time; each quiz closes before the next weekly release.</p>
          <div className="schedule-controls">
            <label>First release date<input type="date" min={localDate(0)} value={startDate} onChange={(event) => { setStartDate(event.target.value); setSchedule(null); }} /></label>
            <label>Release time (IST)<input type="time" value={releaseTime} onChange={(event) => { setReleaseTime(event.target.value); setSchedule(null); }} /></label>
            <label>Quiz open for<select value={deadlineDays} onChange={(event) => { setDeadlineDays(Number(event.target.value)); setSchedule(null); }}><option value={6}>6 days</option><option value={5}>5 days</option><option value={4}>4 days</option><option value={3}>3 days</option><option value={2}>2 days</option><option value={1}>1 day</option></select></label>
          </div>
          <div className="pack-list">
            {packs.map((pack, packIndex) => (
              <details className="pack-editor" key={packIndex} open={packIndex === 0}>
                <summary><span className="pack-week">WEEK {packIndex + 1}</span><strong>{pack.topic || "Untitled topic"}</strong><span>{pack.questions.length} questions</span></summary>
                <label className="topic-input">Week topic<input value={pack.topic} onChange={(event) => updatePack(packIndex, { topic: event.target.value })} /></label>
                {pack.questions.map((question, questionIndex) => (
                  <div className="question-editor" key={questionIndex}>
                    <div className="question-editor-title"><strong>Question {questionIndex + 1}</strong>{pack.questions.length > 1 && <button type="button" className="text-button remove-button" onClick={() => updatePack(packIndex, { questions: pack.questions.filter((_, index) => index !== questionIndex) })}>Remove</button>}</div>
                    <label>Question text<textarea value={question.prompt} rows={2} onChange={(event) => updateQuestion(packIndex, questionIndex, { prompt: event.target.value })} /></label>
                    <div className="question-fields"><label>Topic tag<input value={question.topic} onChange={(event) => updateQuestion(packIndex, questionIndex, { topic: event.target.value })} /></label><label>Points<input type="number" min={1} max={100} value={question.points} onChange={(event) => updateQuestion(packIndex, questionIndex, { points: Number(event.target.value) })} /></label><label>Correct choice<select value={question.correct_index} onChange={(event) => updateQuestion(packIndex, questionIndex, { correct_index: Number(event.target.value) })}>{question.choices.split("|").map((choice, index) => <option key={index} value={index}>{choice.trim() || `Choice ${index + 1}`}</option>)}</select></label></div>
                    <label>Answer choices <span className="muted tiny">(separate choices with |)</span><input value={question.choices} onChange={(event) => updateQuestion(packIndex, questionIndex, { choices: event.target.value })} /></label>
                  </div>
                ))}
                <button type="button" className="text-button add-question" onClick={() => addQuestion(packIndex)}>+ Add question</button>
              </details>
            ))}
          </div>
          {error && <p className="alert error" role="alert">{error}</p>}
          {notice && <p className="alert success" role="status">{notice}</p>}
          <button type="button" className="button secondary" onClick={preview} disabled={busy}>{busy ? "Checking schedule…" : "Preview all five dates"}</button>
          {schedule && <div className="schedule-preview"><div><strong>Delivery preview</strong><span className="muted">Asia/Kolkata · weekly release</span></div><ol>{schedule.map((week) => <li key={week.week}><strong>Week {week.week}</strong><span>Opens {week.opens_label}</span><span>Deadline {week.deadline_label}</span></li>)}</ol><button type="button" className="button primary" disabled={busy} onClick={publish}>{busy ? "Scheduling…" : "Confirm and schedule cycle"}</button></div>}
        </>
      )}
    </div>
  );
}
