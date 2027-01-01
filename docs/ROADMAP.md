# Optional tools and roadmap

Open **Student tools** from Today or Settings. Saving an entry stores it in the current planner, including cloud storage for hosted users. Delete an entry from Saved entries. Up to 500 entries or 200,000 serialized characters fit in one planner's log.

## Exam preparation

Choose a subject and load its syllabus or type one topic per line. Paste past questions one per line in the form `CAT 1 | Q3 Explain recursion`. Use a distinct paper name per sitting. Semesterly counts exact case-insensitive topic mentions across papers, shows matching lines, and spreads a first revision pass across days before the exam. Days without new topics are available for review. The daily allowance is a time budget. The saved plan is a reference list and does not reserve calendar slots.

The optional AI button sends the topics and question lines to OpenRouter's free model pool. Remove personal information first. Check draft questions against the syllabus. Past mentions cannot predict future exams. Payments remain deferred pending [student trials](STUDENT_TRIAL.md).

## Student life

- Attendance uses confirmed totals and a percentage supplied by the student. Weighted labs, exemptions and college-specific rounding require separate checks.
- Log sleep, meals and exercise by date. Budget entries track expenses in rupees with a current-month total.
- Enable the seven-day AI news digest to read linked ScienceDaily stories in Student tools. The feed refreshes when the page opens. No email subscription is created.
- Desktop alerts require notification permission and a running browser tab. The preference applies to this browser. Use the original in-app reminders on unsupported devices.

## Timetable and documents

- Add an optional `university` field to every course and slot row in the [catalog file](../web/sample_data/README.md). Select the combined university and term during review. Lists are supplied by the student.
- For local timetable imports, run Ollama on the same machine as Semesterly and set `OLLAMA_MODEL` in the root .env to an installed local vision model. The reader uses the loopback Ollama chat endpoint. Hosted instances ignore this option. Test with a sample image before using personal data.
- In the week calendar, drag unfinished work and confirm the new time. Use the existing move dialog on touch devices or for keyboard entry.
- In a subject's study materials, choose Search inside files. Search returns up to ten snippets per document. Scans, legacy DOC files and PDF pages beyond 50 are excluded.

## Local email reminders

For a single-user installation only, configure the default local planner with `SEMESTERLY_MAIL_PROFILE=default` and set `SEMESTERLY_SMTP_HOST`, `SEMESTERLY_SMTP_USER`, `SEMESTERLY_SMTP_PASSWORD` and `SEMESTERLY_MAIL_TO` privately in .env. Use a mail account supporting SMTP over TLS on port 465. Messages include assignment names and due times. Check the recipient carefully.

Use Task Scheduler to run the project's `.venv\Scripts\python.exe` with the absolute path to `web\email_reminders.py` every five minutes without overlapping runs. The computer must be awake. Each run sends newly due reminders and records delivery after SMTP succeeds. No email is sent by default. Hosted background delivery and university-specific attendance rules remain future work.
