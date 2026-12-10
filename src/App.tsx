import { useEffect, useState, type FormEvent } from "react";
import { api, type Role, type User } from "./api";

type StudentSummary = { student: { name: string; roll_number: string }; section: string; weeks: unknown[] };
type RosterStudent = { id: number; full_name: string; roll_number: string };
type TeacherRoster = { section: string; students: RosterStudent[] };
type AdminSummary = { department: string; subscription: { status: string; sections: string[] } };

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
    </section>
  );
}

function AdminHome({ data }: { data: AdminSummary }) {
  return (
    <section className="admin-layout">
      <div className="hero-card admin-card"><p className="eyebrow">DIGITAL QUIZ PACK</p><h2>A five-week rhythm<br />for better learning.</h2><p>Choose a pack for your department and let the weekly practice begin.</p><span className="status-pill status-upcoming">● &nbsp;No active subscription</span></div>
      <div className="subscription-card"><p className="eyebrow">YOUR DEPARTMENT</p><h2>{data.department}</h2><p className="muted">One section is ready to get started.</p><div className="rule" /><div className="section-row"><span className="section-avatar">CS</span><span><strong>Computer Science · Year 2</strong><small>Northbridge University</small></span><span className="status-pill status-upcoming">Available</span></div><button className="button primary" disabled>Choose a pack · Coming next</button></div>
    </section>
  );
}
