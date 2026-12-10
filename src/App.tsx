import { useEffect, useState, type FormEvent } from "react";
import { api, type Role, type User } from "./api";

type StudentWeek = {
  quiz_id: number;
  week_number: number;
  topic: string;
  opens_at: string;
  deadline_at: string;
  max_points: number;
  status: "upcoming" | "open" | "submitted" | "missed";
  submitted_early: boolean;
  submission: { points_earned: number; max_points: number; submitted_at: string } | null;
};
type StudentSummary = { student: { name: string; roll_number: string }; section: string; weeks: StudentWeek[] };
type RosterStudent = {
  id: number;
  full_name: string;
  roll_number: string;
  weeks: { week_number: number; topic: string; status: string; marks: number | null; max_points: number; submitted_at: string | null }[];
  completion_count: number;
  cycle_count: number;
  closed_count: number;
  marks_earned: number;
  marks_possible: number;
  grade_percent: number | null;
};
type TeacherRoster = {
  section: string;
  weeks: { week_number: number; topic: string; opens_at: string; deadline_at: string; max_points: number }[];
  students: RosterStudent[];
  next_deadline: string | null;
};
type TeacherNotification = { id: number; kind: string; message: string; created_at: string; quiz_id: number | null };
type StudentReport = {
  student: { id?: number; name?: string; full_name?: string; roll_number: string };
  completion: { submitted: number; total: number; percent: number };
  grade: { earned: number; possible: number; percent: number | null };
  attempted_average: { earned: number; possible: number; percent: number | null } | null;
  weekly_results: { week_number: number; topic: string; status: string; marks_earned?: number; marks_possible?: number; marks?: number | null; max_points?: number }[];
  topic_marks: { topic: string; earned: number; possible: number }[];
  generated_at?: string;
};
type StudentProfileResponse = {
  report_ready: boolean;
  report?: StudentReport;
  student?: StudentReport["student"];
  completion?: StudentReport["completion"];
  grade?: StudentReport["grade"];
  attempted_average?: StudentReport["attempted_average"];
  weekly_results?: StudentReport["weekly_results"];
  topic_marks?: StudentReport["topic_marks"];
};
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

  async function signOut() {
    try {
      await api("/logout", { method: "POST" });
      localStorage.removeItem("quizbox-token");
      setUser(null);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not end the session.");
    }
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
  const [summary, setSummary] = useState(data);
  const [activeQuiz, setActiveQuiz] = useState<number | null>(null);
  const [error, setError] = useState("");

  async function refresh() {
    try {
      setSummary(await api<StudentSummary>("/student/dashboard"));
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not refresh your quiz status.");
    }
  }

  if (activeQuiz !== null) {
    return <QuizScreen quizId={activeQuiz} onBack={() => { setActiveQuiz(null); void refresh(); }} />;
  }

  const currentWeek = summary.weeks.find((week) => week.status === "open")
    ?? summary.weeks.find((week) => week.status === "upcoming")
    ?? summary.weeks.at(-1);
  const completed = summary.weeks.filter((week) => week.status === "submitted").length;
  const formatDate = (value: string) => new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

  return (
    <>
      {error && <p className="alert error" role="alert">{error}</p>}
      {currentWeek ? (
        <section className="hero-card student-hero">
          <div className="current-quiz">
            <span className={`status-pill status-${currentWeek.status === "missed" ? "missed" : currentWeek.status === "submitted" ? "submitted" : currentWeek.status}`}>
              ● &nbsp;Week {currentWeek.week_number} · {statusLabel(currentWeek.status)}
            </span>
            <h2>{currentWeek.topic}</h2>
            <p>{currentWeek.status === "open" ? "Your quiz is ready. Take a moment, find a quiet spot and begin." : currentWeek.status === "submitted" ? "Nice work. Your quiz result is in." : currentWeek.status === "missed" ? "This quiz window has closed." : "This week’s quiz will open soon."}</p>
            <div className="current-quiz-meta"><span>DEADLINE</span><strong>{formatDate(currentWeek.deadline_at)} IST</strong></div>
            {currentWeek.status === "open" && <button className="button primary" onClick={() => setActiveQuiz(currentWeek.quiz_id)}>Start quiz <span aria-hidden="true">→</span></button>}
            {currentWeek.submission && <div className="student-result"><span>YOUR MARKS</span><strong>{currentWeek.submission.points_earned} <small>/ {currentWeek.submission.max_points}</small></strong></div>}
            {currentWeek.status === "missed" && <p className="missed-note">Missed quizzes count as 0 marks after the deadline.</p>}
          </div>
          <div className="hero-art" aria-hidden="true"><div className="orbit"><span>✦</span></div><div className="art-note">{String(currentWeek.week_number).padStart(2, "0")}<br /><small>OF 05</small></div></div>
          <div className="student-meta"><span><small>SECTION</small>{summary.section}</span><span><small>ROLL NUMBER</small>{user.roll_number}</span></div>
        </section>
      ) : (
        <section className="empty-quiz-card"><span className="status-pill status-upcoming">● &nbsp;Getting ready</span><h2>Your weekly quiz will appear here</h2><p>Your teacher is preparing the five-week cycle. Check back soon.</p></section>
      )}
      <section className="section-block">
        <div className="section-heading"><div><p className="eyebrow">YOUR JOURNEY</p><h2>Five weeks, one step at a time</h2></div><span className="muted tiny">{completed} of 5 submitted</span></div>
        <div className="week-strip">{[1, 2, 3, 4, 5].map((number) => {
          const week = summary.weeks.find((item) => item.week_number === number);
          const caption = week?.submission
            ? `${week.submission.points_earned}/${week.submission.max_points} marks`
            : week?.status === "missed"
              ? "Missed · 0 marks"
              : week ? statusLabel(week.status) : "Not scheduled";
          return <div className={`week-step ${week ? `week-${week.status}` : ""}`} key={number}><span className="week-number">{String(number).padStart(2, "0")}</span><span className="week-line" /><small>Week {number}</small><small className="week-caption">{caption}</small></div>;
        })}</div>
      </section>
    </>
  );
}

function statusLabel(status: string): string {
  return status === "submitted_early" ? "Submitted · awaiting close" :
    status === "submitted" ? "Submitted" :
      status === "missed" ? "Missed" :
        status === "open" ? "Open now" :
          status === "upcoming" ? "Upcoming" : status;
}

type QuizQuestion = { id: number; position: number; prompt: string; topic: string; choices: string[]; points: number };
type OpenQuiz = { quiz_id: number; week_number: number; topic: string; deadline_at: string; max_points: number; questions: QuizQuestion[] };

function QuizScreen({ quizId, onBack }: { quizId: number; onBack: () => void }) {
  const [quiz, setQuiz] = useState<OpenQuiz | null>(null);
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [questionIndex, setQuestionIndex] = useState(0);
  const [review, setReview] = useState(false);
  const [result, setResult] = useState<{ points_earned: number; max_points: number } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<OpenQuiz>(`/student/quizzes/${quizId}`).then(setQuiz).catch((reason: Error) => setError(reason.message));
  }, [quizId]);

  async function submit() {
    if (!quiz || Object.keys(answers).length !== quiz.questions.length) return;
    setBusy(true);
    setError("");
    try {
      const submitted = await api<{ points_earned: number; max_points: number }>(`/student/quizzes/${quizId}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers: Object.entries(answers).map(([question_id, selected_index]) => ({ question_id: Number(question_id), selected_index })) }),
      });
      setResult(submitted);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your answers could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return <section className="quiz-panel result-panel"><p className="eyebrow">WEEK {quiz?.week_number} · SUBMITTED</p><span className="result-check" aria-hidden="true">✓</span><h2>Your answers are in.</h2><p className="muted">Your marks have been recorded and shared with your teacher.</p><div className="result-score"><span>YOUR MARKS</span><strong>{result.points_earned}<small> / {result.max_points}</small></strong></div><button className="button primary" onClick={onBack}>Back to dashboard</button></section>;
  }
  if (!quiz) return <section className="quiz-panel">{error ? <p className="alert error" role="alert">{error}</p> : <p className="muted">Loading your quiz…</p>}<button className="text-button" onClick={onBack}>← Back to dashboard</button></section>;

  const question = quiz.questions[questionIndex];
  const answeredCount = Object.keys(answers).length;
  const progress = Math.round(answeredCount / quiz.questions.length * 100);
  return (
    <section className="quiz-panel">
      <button className="text-button back-button" onClick={onBack}>← Back to dashboard</button>
      <div className="quiz-heading"><div><p className="eyebrow">WEEK {quiz.week_number} · {quiz.topic}</p><h2>{review ? "Review your answers" : "Take your time."}</h2></div><span className="quiz-deadline">DEADLINE<br /><strong>{new Date(quiz.deadline_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })} IST</strong></span></div>
      <div className="quiz-progress"><div className="progress-label"><span>{review ? `${answeredCount} of ${quiz.questions.length} answered` : `Question ${questionIndex + 1} of ${quiz.questions.length}`}</span><span>{answeredCount}/{quiz.questions.length} answered</span></div><div className="progress-track" role="progressbar" aria-label="Quiz answer progress" aria-valuemin={0} aria-valuemax={quiz.questions.length} aria-valuenow={answeredCount}><span style={{ width: `${progress}%` }} /></div></div>
      {!review ? (
        <div className="question-card">
          <span className="question-tag">{question.topic} · {question.points} marks</span>
          <h3>{question.prompt}</h3>
          <fieldset className="choice-list"><legend className="sr-only">Choose one answer</legend>{question.choices.map((choice, index) => <label className={answers[question.id] === index ? "choice-option chosen" : "choice-option"} key={`${question.id}-${index}`}><input type="radio" name={`question-${question.id}`} checked={answers[question.id] === index} onChange={() => setAnswers((current) => ({ ...current, [question.id]: index }))} /><span className="choice-letter">{String.fromCharCode(65 + index)}</span><span>{choice}</span></label>)}</fieldset>
          <div className="quiz-nav">{questionIndex > 0 ? <button className="button secondary" onClick={() => setQuestionIndex((index) => index - 1)}>Previous</button> : <span className="muted tiny">Your answers are saved as you go.</span>}{questionIndex < quiz.questions.length - 1 ? <button className="button primary" onClick={() => setQuestionIndex((index) => index + 1)}>Next question →</button> : <button className="button primary" onClick={() => setReview(true)}>Review answers →</button>}</div>
        </div>
      ) : (
        <div className="review-card"><p className="muted">Check each response before you submit. You can go back and change an answer.</p><ol>{quiz.questions.map((item, index) => <li key={item.id}><strong>{index + 1}. {item.prompt}</strong><span>{answers[item.id] === undefined ? <em>Not answered</em> : item.choices[answers[item.id]]}</span><button className="text-button" onClick={() => { setQuestionIndex(index); setReview(false); }}>Edit</button></li>)}</ol>
          {answeredCount !== quiz.questions.length && <p className="alert info">Answer every question before submitting ({answeredCount} of {quiz.questions.length} complete).</p>}
          {error && <p className="alert error" role="alert">{error}</p>}
          <div className="quiz-nav"><button className="button secondary" onClick={() => setReview(false)}>Continue quiz</button><button className="button primary" disabled={busy || answeredCount !== quiz.questions.length} onClick={submit}>{busy ? "Submitting…" : "Submit quiz"}</button></div>
        </div>
      )}
    </section>
  );
}

function TeacherHome({ data }: { data: TeacherRoster }) {
  const [roster, setRoster] = useState(data);
  const [notifications, setNotifications] = useState<TeacherNotification[]>([]);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(new Date());
  const [profileStudentId, setProfileStudentId] = useState<number | null>(null);
  const students = roster.students.filter((student) => `${student.full_name} ${student.roll_number}`.toLowerCase().includes(search.toLowerCase()));

  async function refresh() {
    try {
      const [latestRoster, latestNotifications] = await Promise.all([
        api<TeacherRoster>("/teacher/roster"),
        api<{ notifications: TeacherNotification[] }>("/teacher/notifications"),
      ]);
      setRoster(latestRoster);
      setNotifications(latestNotifications.notifications);
      setUpdatedAt(new Date());
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not refresh the class roster.");
    }
  }

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 10000);
    return () => window.clearInterval(timer);
  }, []);

  if (profileStudentId !== null) {
    return <StudentProfile studentId={profileStudentId} onBack={() => { setProfileStudentId(null); void refresh(); }} />;
  }

  function weekStatusClass(status: string): string {
    return status === "missed" ? "status-missed" :
      status === "submitted" ? "status-submitted" :
        status === "submitted_early" ? "status-early" :
          status === "open" ? "status-open" : "status-upcoming";
  }

  return (
    <section className="section-block">
      <div className="stat-grid">
        <div className="stat-card"><span>ENROLLED STUDENTS</span><strong>{roster.students.length}</strong><small>in your section</small></div>
        <div className="stat-card"><span>QUIZ CYCLE</span><strong>{roster.weeks.length ? "5 weeks" : "Not scheduled"}</strong><small>{roster.weeks.length ? "weekly check-ins" : "set up your first cycle below"}</small></div>
        <div className="stat-card"><span>NEXT DEADLINE</span><strong className="stat-section">{roster.next_deadline ? new Date(roster.next_deadline).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium" }) : "—"}</strong><small>Last synced {updatedAt.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}</small></div>
      </div>
      <div className="section-heading roster-head"><div><p className="eyebrow">CLASS ROSTER</p><h2>Your students</h2></div><div className="roster-tools"><button className="text-button refresh-button" onClick={() => void refresh()}>↻ Refresh marks</button><label className="search-wrap"><span className="sr-only">Search by student name or roll number</span><span aria-hidden="true">⌕</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search students…" /></label></div></div>
      {error && <p className="alert error" role="alert">{error}</p>}
      <div className="table-card"><table><thead><tr><th>STUDENT · ROLL NO.</th>{roster.weeks.map((week) => <th key={week.week_number}>WEEK {week.week_number}<small className="th-topic">{week.topic}</small></th>)}<th>COMPLETION</th><th>CURRENT GRADE</th></tr></thead><tbody>
        {students.map((student) => <tr key={student.id}><td data-label="STUDENT · ROLL NO."><button className="student-link" onClick={() => setProfileStudentId(student.id)}>{student.full_name}</button><small className="roll-number">{student.roll_number}</small></td>
          {roster.weeks.map((week) => {
            const result = student.weeks.find((item) => item.week_number === week.week_number);
            return <td data-label={`WEEK ${week.week_number} · ${week.topic}`} key={week.week_number}>{result ? <div className="roster-week"><span className={`status-pill ${weekStatusClass(result.status)}`}>{statusLabel(result.status)}</span><strong className={result.status === "missed" ? "missed-mark" : ""}>{result.marks === null ? result.status === "missed" ? "0" : "—" : `${result.marks} / ${result.max_points}`}</strong></div> : <span className="grade-muted">—</span>}</td>;
          })}
          <td data-label="COMPLETION"><span className="completion-value">{student.completion_count} of {student.cycle_count || 5}</span><small className="roll-number">submitted</small></td>
          <td data-label="CURRENT GRADE">{student.marks_possible ? <><span className="grade-value">{student.marks_earned} / {student.marks_possible}</span><small className="roll-number">{student.grade_percent}%</small></> : <span className="grade-muted">Awaiting results</span>}</td></tr>)}
        {students.length === 0 && <tr><td colSpan={roster.weeks.length + 3} className="empty-cell">No students match “{search}”. Try a name or roll number.</td></tr>}
      </tbody></table></div>
      {notifications.length > 0 && <section className="weekly-summaries"><div className="section-heading"><div><p className="eyebrow">IN-APP UPDATES</p><h2>Weekly summaries</h2></div></div><div className="summary-list">{notifications.map((item) => <article className="summary-item" key={item.id}><span className="summary-icon" aria-hidden="true">✓</span><div><strong>{item.message}</strong><small>{new Date(item.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</small></div></article>)}</div></section>}
      {roster.weeks.length === 0 && <div className="empty-roster">There is no active quiz cycle for this class yet. Once the department subscription is active, create and preview your five weekly packs below.</div>}
      <ScheduleBuilder />
    </section>
  );
}

function StudentProfile({ studentId, onBack }: { studentId: number; onBack: () => void }) {
  const [profile, setProfile] = useState<StudentProfileResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<StudentProfileResponse>(`/teacher/students/${studentId}`)
      .then(setProfile)
      .catch((reason: Error) => setError(reason.message));
  }, [studentId]);

  if (error) return <section className="quiz-panel"><button className="text-button back-button" onClick={onBack}>← Back to class roster</button><p className="alert error" role="alert">{error}</p></section>;
  if (!profile) return <section className="quiz-panel"><button className="text-button back-button" onClick={onBack}>← Back to class roster</button><p className="muted">Loading student profile…</p></section>;

  const report = profile.report ?? (
    profile.student && profile.completion && profile.grade ? {
      student: profile.student,
      completion: profile.completion,
      grade: profile.grade,
      attempted_average: profile.attempted_average ?? null,
      weekly_results: profile.weekly_results ?? [],
      topic_marks: profile.topic_marks ?? [],
    } : undefined
  );
  if (!report) return <section className="quiz-panel"><p className="alert error" role="alert">The profile response is incomplete. Refresh the class roster and try again.</p><button className="text-button" onClick={onBack}>← Back to class roster</button></section>;
  const student = report.student;
  const name = student.name ?? student.full_name ?? "Student";
  const completion = report.completion;
  const grade = report.grade;
  const attempted = report.attempted_average;
  const weekly = report.weekly_results ?? [];
  const topics = report.topic_marks ?? [];

  return (
    <section className="profile-page">
      <button className="text-button back-button" onClick={onBack}>← Back to class roster</button>
      <div className="profile-heading"><div><p className="eyebrow">{profile.report_ready ? "FIVE-WEEK PROFILE" : "LIVE STUDENT PROFILE"}</p><h2>{name}</h2><p className="muted">Roll number {student.roll_number} · {profile.report_ready ? "Final quiz report" : "Cycle in progress"}</p></div><span className={profile.report_ready ? "status-pill status-submitted" : "status-pill status-upcoming"}>● &nbsp;{profile.report_ready ? "Report ready" : "Awaiting week five"}</span></div>
      <div className="profile-metrics">
        <article className="profile-metric"><span>COMPLETION</span><strong>{completion.submitted} of {completion.total} submitted</strong><small>{completion.percent}% completion</small></article>
        <article className="profile-metric"><span>FIVE-WEEK QUIZ GRADE</span><strong>{grade.earned} of {grade.possible} marks</strong><small>{grade.percent === null ? "Awaiting results" : `${grade.percent}% of closed-cycle marks`}</small></article>
      </div>
      <div className="profile-detail-grid">
        <section className="profile-card"><div className="section-heading"><div><p className="eyebrow">WEEK BY WEEK</p><h3>Quiz results</h3></div></div>
          {weekly.length === 0 ? <p className="muted">No quizzes have been scheduled for this cycle.</p> : <ol className="profile-week-list">{weekly.map((week) => {
            const earned = week.marks_earned ?? week.marks ?? 0;
            const possible = week.marks_possible ?? week.max_points ?? 0;
            return <li key={week.week_number}><span className="profile-week-index">{String(week.week_number).padStart(2, "0")}</span><span className="profile-week-topic"><strong>Week {week.week_number}</strong><small>{week.topic}</small></span><span className={`status-pill ${week.status === "missed" ? "status-missed" : week.status === "submitted" ? "status-submitted" : week.status === "submitted_early" ? "status-early" : "status-upcoming"}`}>{statusLabel(week.status)}</span><strong className={week.status === "missed" ? "missed-mark" : "profile-week-score"}>{week.status === "missed" ? `0 / ${possible}` : week.marks_earned === undefined && week.marks === null ? "—" : `${earned} / ${possible}`}</strong></li>;
          })}</ol>}
        </section>
        <section className="profile-card"><div className="section-heading"><div><p className="eyebrow">TOPIC BREAKDOWN</p><h3>Marks by topic</h3></div></div>
          {topics.length ? <div className="topic-list">{topics.map((topic) => {
            const percent = topic.possible ? topic.earned / topic.possible * 100 : 0;
            return <div className="topic-result" key={topic.topic}><div><strong>{topic.topic}</strong><span>{topic.earned} / {topic.possible}</span></div><div className="topic-track"><span style={{ width: `${percent}%` }} /></div></div>;
          })}</div> : <p className="muted">{profile.report_ready ? "No topic marks are available." : "Topic marks appear in the final report after week five closes."}</p>}
        </section>
      </div>
      <section className="attempted-average"><div><p className="eyebrow">SUBMITTED-QUIZ AVERAGE</p><strong>{attempted?.percent === null || !attempted ? "—" : `${attempted.earned} of ${attempted.possible} marks · ${attempted.percent}%`}</strong><small>This is separate from the current grade; missed quizzes are not included here.</small></div><span className="average-icon" aria-hidden="true">↗</span></section>
      {!profile.report_ready && <p className="profile-footnote">The persistent five-week report is generated as soon as the fifth deadline closes. Missed quizzes then count as zero in the grade denominator.</p>}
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
    const subscriptionId = pendingId ?? current.subscription.id;
    if (!subscriptionId) return;
    setBusy(true);
    setError("");
    try {
      await api(`/admin/subscriptions/${subscriptionId}/simulate-payment`, { method: "POST" });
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
  [
    { prompt: "Which structure follows FIFO order?", choices: "Queue | Stack | Tree | Graph", correct_index: 0 },
    { prompt: "Which operation adds an item to a queue?", choices: "Enqueue | Dequeue | Pop | Peek", correct_index: 0 },
  ],
  [
    { prompt: "What is the time complexity of binary search?", choices: "O(n) | O(log n) | O(n²) | O(1)", correct_index: 1 },
    { prompt: "Which notation describes an asymptotic upper bound?", choices: "Theta | Big O | Omega | little o", correct_index: 1 },
  ],
  [
    { prompt: "Which key uniquely identifies a table row?", choices: "Primary key | Foreign key | Index | View", correct_index: 0 },
    { prompt: "What does a foreign key reference?", choices: "A key in another table | A row count | An index size | A view name", correct_index: 0 },
  ],
  [
    { prompt: "Which protocol secures web page traffic?", choices: "HTTP | HTTPS | FTP | SSH", correct_index: 1 },
    { prompt: "Which HTML element represents the page's main content?", choices: "header | main | aside | footer", correct_index: 1 },
  ],
  [
    { prompt: "Which component schedules processes for the CPU?", choices: "CPU scheduler | Compiler | Page table | I/O controller", correct_index: 0 },
    { prompt: "What is a process waiting for I/O commonly called?", choices: "Ready | Running | Blocked | Terminated", correct_index: 2 },
  ],
];

function initialPacks(): QuizPackDraft[] {
  return sampleTopics.map((topic, index) => ({
    topic,
    questions: sampleQuestions[index].map((question) => ({
      prompt: question.prompt,
      topic,
      choices: question.choices,
      correct_index: question.correct_index,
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
