# Codex build prompts
Open the repository in Codex. Paste prompt 0 first, then run prompts 1–5 individually. Each prompt ends with the same checkpoint: review the diff, run the relevant checks, commit the finished change and push it.

## 0. Set up Git and publish the project brief

Use the current project folder. Initialize Git if needed. Check the branch, status, remotes and GitHub authentication. If no remote is configured and my GitHub account is authenticated, create a private GitHub repository called quizbox and configure origin. Preserve any existing remote and history. Stage README.md and PROMPTS.md. If they have changes, commit them with “Document the five-week quiz project” and push the current branch with upstream tracking. If the files are already committed, push the existing commit. If authentication is required, tell me the exact sign-in step and resume after I sign in. Show me the repository URL and the pushed commit hash.

## 1. Build the foundation
Read README.md. Implement a local university app using React, TypeScript and Vite, FastAPI and SQLite. Create student, teacher and department-admin roles with server-side authentication and authorization. Seed fictional users, one section and its enrolments. Give each role a working landing page. Document exact setup, seed, run and test commands, and local demo credentials. Verify that a student cannot access teacher or admin routes or another student's records. Run the app and tests and tell me how to try each role.

After the checks pass, review and stage only this task’s changes, commit and push the current branch to origin. Suggested commit message: “Add role-based accounts and section enrolment”. Adjust it to match the actual diff. Verify the remote branch contains the commit and report its short hash.

## 2. Set up the subscription and quiz cycle
Implement a department admin screen for a digital weekly quiz-pack product, department subscriber, five-week plan, simulated payment receipt and subscription status. The teacher selects a subscribed section, start date, local release time and weekly deadline in Asia/Kolkata. They create five weekly MCQ packs with topic tags, choices, correct answers and points. Validate the schedule and question data before activation. Freeze the section roster and published question versions for each cycle. Show the teacher all five delivery dates before confirmation. Test active versus unpaid subscriptions and ownership checks.

After the checks pass, review and stage only this task’s changes, commit and push the current branch to origin. Suggested commit message: “Schedule five weekly quizzes for subscribed sections”. Adjust it to match the actual diff. Verify the remote branch contains the commit and report its short hash.

## 3. Deliver and grade weekly quizzes
Implement a persistent scheduled worker with a documented run command. Release each scheduled pack once to its enrolled section, recover after restarts and close submissions at the deadline. Give students upcoming, open, submitted and missed states. Let them submit once, score on the server and show their marks. Keep answer keys out of student responses while a quiz is open. Update the teacher's marks table on submission and add an in-app weekly summary at closing. Use a controllable clock to test release, restart, duplicate submission, missed deadlines and teacher visibility.

After the checks pass, review and stage only this task’s changes, commit and push the current branch to origin. Suggested commit message: “Release weekly quizzes and record student marks”. Adjust it to match the actual diff. Verify the remote branch contains the commit and report its short hash.

## 4. Generate the five-week profiles
Add a live teacher roster with each student's completed quizzes, closed quizzes, current quiz grade and next deadline. Calculate the live grade as marks earned on closed quizzes divided by their total possible marks. Before the first deadline show “Awaiting results.” Show early submissions separately until closure. Immediately after week five closes, generate one persistent report per roster member, including those with zero submissions, and notify the section teacher in-app. Include student name and roll number, five weekly statuses and marks, completion percentage, total earned/possible, current grade as a percentage, and topic-wise marks. Missed closed quizzes earn zero. Label attempted-only average separately and show a dash if none were attempted. Use the README example as an automated test. Test week-five restart, no duplicate reports or notifications, an all-absent student, and isolation between sections.

After the checks pass, review and stage only this task’s changes, commit and push the current branch to origin. Suggested commit message: “Generate five-week student progress profiles”. Adjust it to match the actual diff. Verify the remote branch contains the commit and report its short hash.

## 5. Verify the full demo
Add a local demo command using fictional data and a simulated clock to move through five weeks in minutes. Exercise a department payment, teacher setup, weekly delivery, submission, marking, missed quiz and final report. Include students completing all, some and none of the quizzes. Run the documented setup from a fresh database, run tests and production build, fix failures, and add a short presentation walkthrough. Report the commands you actually verified and any remaining limitations.

After the checks pass, review and stage only this task’s changes, commit and push the current branch to origin. Suggested commit message: “Add a repeatable five-week class demo”. Adjust it to match the actual diff. Verify the remote branch contains the commit and report its short hash.
