# QuizBox

QuizBox is a proposed subscription-based quiz service for university departments. A department subscribes to a five-week digital quiz pack for a class. The teacher prepares the questions and sets a weekly schedule. Each week, students receive a quiz, submit their answers and see their marks. The teacher can follow the class’s progress without collecting scores by hand.

## From signup to the fifth week

1. A department admin selects a quiz pack and records a simulated payment.
2. A teacher assigns the pack to a section, sets the release dates and deadlines, and previews all five quizzes.
3. Students take each quiz during its scheduled window. Their marks appear in the teacher’s roster after submission.
4. Once the fifth deadline passes, the teacher receives a profile for every enrolled student, including anyone who missed all five quizzes.

## What the teacher sees

Each profile includes the student’s name and roll number, weekly scores, missed quizzes, completion rate, quiz grade and marks by topic. Completion counts submitted quizzes. The current quiz grade uses points earned across quizzes whose deadlines have passed. A missed quiz earns zero after its deadline.

For example, a student who scores **8, 7, missed, 9 and 6** on five ten-mark quizzes has completed **4/5 (80%)**. Their five-week quiz grade is **30/50 (60%)**, and their average on submitted quizzes is **30/40 (75%)**.

## Project scope

The subscription product is a digital quiz pack, the subscriber is a department, and delivery happens when a scheduled quiz opens for its section. The planned stack is React with TypeScript, FastAPI and SQLite.
