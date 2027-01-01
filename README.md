# Semesterly

A study planner for college students. Semesterly combines a timetable, assignments and planned study sessions in a calendar, with a Today view for upcoming work.

**Live demo:** [Open Semesterly](https://semesterly-student-planner.vercel.app)

The hosted app uses Google sign-in and private Supabase planner storage.
For local development and storage details, see [Accounts and cloud setup](docs/ACCOUNTS_AND_CLOUD.md).

![Semesterly Today dashboard](docs/screenshots/today.png)

## Example workflow

1. Import a timetable or enter classes manually.
2. Add a lab report due Friday and plan its outline for Wednesday.
3. If Wednesday becomes busy, review a suggested alternative slot. Accept it to move the work session.
4. The report deadline stays on Friday unless you edit it.
5. Start a focus session, then mark the work complete and submitted separately.

## What works

- Assignments with an optional due time, steps, estimates, links and instructions
- Week, month and agenda views, with one-day or every-week changes to classes
- Personal blocks, exams and planned work sessions
- Suggested times that avoid classes, exams, personal blocks and other sessions, with plain rules and no AI
- A Today page that puts work in order and explains why
- In-app reminders and a focus timer that survives a refresh
- Subject pages with a syllabus checklist, notes, links and private PDF or Word files
- Timetable import with a review step, plus full manual setup
- Undo for changes to the plan
- Light and dark themes, with a saved preference on each device
- Holiday and semester-break dates that skip scheduled classes

## Interface

Today lists priority work, the next class and upcoming deadlines. The week view displays classes and work sessions on the same calendar.

The screenshots use invented sample data from a local instance. Hosted users sign in with Google to access their own planner.

![Weekly calendar](docs/screenshots/week.png)

## Optional tools

Open **Student tools** from Today or Settings for exam revision, attendance estimates, personal logs, expenses, weekly AI news and desktop reminders. Saved entries follow the planner account. See [setup and limitations](docs/ROADMAP.md).

Drag a planned work session in Week view and confirm the new time. The assignment deadline stays fixed. In Subjects, use **Search inside files** to search a DOCX or the first 50 pages of a text PDF.

## Planning settings

Settings keeps reminder preferences and the usual work-session length available. Time-zone and weekday/weekend study-hour controls are hidden from the interface. Existing values remain in the planner settings and continue to guide scheduling.

## Run it on Windows

You need [Python 3.11 or newer](https://www.python.org/downloads/) (tested on 3.12). Tick **Add Python to PATH** in the installer.

1. Double-click `setup.bat` once. It installs everything into this folder.
2. Double-click `run.bat`. Your browser opens. Keep the black window open while you use it.

The database is created the first time it starts, in `web/data`. To begin with example content, press **Load sample subjects** on the Today page. The samples are invented and labelled as samples.

| Command | What it does |
|---|---|
| `run.bat` | Starts the app |
| `run.bat dev` | Starts it and restarts after every Python edit |
| `test.bat` | Runs every test. The browser tests use Chrome or Edge, and never touch your data |

**Start again from empty:** stop the app and rename `web/data`. **Back up:** stop the app and copy `web/data`.

## Optional: read a timetable image with AI

Everything works without this. To let the app read an image, get a free key from [OpenRouter](https://openrouter.ai/keys), copy `.env.example` to `.env`, and put the key there. The app only accepts free models. Before anything is sent, it shows the image and says where it is going. The image is not saved.

Course names and slot times are not included, because this project has no verified VIT list. You can load your own from a file. See [web/sample_data/README.md](web/sample_data/README.md).

## Known limits

- Local password accounts stay on the computer. Hosted Google accounts use Supabase.
- Hosted document uploads are limited to 4 MB. Existing local uploads need to be uploaded again to the hosted app.
- Browser alerts require an open tab. Local email delivery needs a scheduled task and SMTP settings.
- Live OpenRouter tests reached preview for a six-class table, a six-class grid and a 27-class VIT-style sample. The reader recognizes matching highlighted grids and groups each class with its original day and time labels. Free providers can be slow or unavailable. A timer shows elapsed time, and you can stop waiting or retry with the same picture. Review the rows before saving. Automated tests use simulated replies.
- No student has tried it yet. The plan for that is in [docs/STUDENT_TRIAL.md](docs/STUDENT_TRIAL.md).
- Marking something submitted is your own record. Nothing is uploaded to a college portal.

## Further reading

[Planner comparison](docs/COMPARISON.md) covers alternatives and potential improvements.

See [the cloud setup guide](docs/ACCOUNTS_AND_CLOUD.md) for configuration and storage details.

## How it is built

A small Python server (FastAPI), one SQLite file, and plain HTML, CSS and JavaScript with no build step.

- **Why no framework in the browser:** every file can be read as it is, and there is nothing to compile.
- **Why its own calendar grid:** it supports keyboard interaction without a calendar library.
- **Why SQLite:** the whole plan is one file that needs no setup.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) shows how the parts fit. [docs/WALKTHROUGHS.md](docs/WALKTHROUGHS.md) follows one click at a time through the code. [docs/ROADMAP.md](docs/ROADMAP.md) lists what is planned and not built.

Shared styles and themes live in `web/static/css`. Browser tests cover responsive navigation and theme persistence.

The font is [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next), under the SIL Open Font License. Semesterly is available under the [MIT License](LICENSE).

## Cloud deployment

The production app runs on Vercel with Google Identity Services and Supabase.
Configure the environment variables in [.env.example](.env.example) on the
server, apply the SQL files in `supabase/migrations`, and register the HTTPS
origin and Google redirect URI in Google Cloud. Keep secrets in server
environment settings.
