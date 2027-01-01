# How Semesterly fits together

One Python server, a local account registry, one SQLite planner per student and plain JavaScript in the browser. No build step. See [Accounts and cloud setup](ACCOUNTS_AND_CLOUD.md).

```
web/app/            the server
  main.py           starts everything, error format, security headers
  accounts.py       local registration, password verification and revocable sessions
  db.py             connection, schema updates, settings, Change (undo)
  clock.py          the only place that reads the time
  occurrences.py    weekly classes and blocks -> real dates
  scheduler.py      pure rules that find a free slot
  planning.py       deadlines, conflicts, suggestions, Today
  reminders.py      in-app reminders, calculated on request
  focus.py          focus timer calculations
  timetable/        reading, checking and comparing an imported timetable
  removal.py        deletes a thing and what belongs to it
  validation.py     shared field checks
  routes/           one file of URLs per part of the app
  migrations/       numbered SQL files, run in order on start
web/static/         the interface
  js/app.js         screens, refresh, saved(), undo()
  js/api.js ui.js dates.js   helpers
  js/editors.js     dialogs for assignments, classes, blocks, exams, sessions
  js/views/         one file per screen
  css/              base.css (shared), views.css, subjects.css, import.css, polish.css
web/tests/          pytest, including browser tests
web/data/           your database and files (ignored by Git)
```

## Rules every part follows

1. **One record.** Views never keep their own copy. After a save they ask the server again (`refresh()`).
2. **Local plan, UTC moments.** Plan dates are `YYYY-MM-DD` and times `HH:MM` in the student's zone. Columns ending `_at` are UTC, made by `clock.stamp()`. Never call `datetime.now()` or `new Date()` for "today": use `clock.local_now(tz)` and `today()` from `dates.js`.
3. **Edits go through `changing()`.** `with changing(conn, "Label") as change:` then `change.insert/update/delete/delete_where`. All-or-nothing, and it gives Undo for free. Never write to plan tables any other way.
4. **Replies.** Saves return `{"item"?: ..., "change": change.summary()}`. Errors are `{"error": "sentence", "fields": {"name": "sentence"}}`, raised with `validation.fail(status, message, fields=...)`.
5. **New ids** come from the browser (`newId()`), once per form, and the server ignores a repeat.
6. **Text only.** Build elements with `h()`. Never `innerHTML`. No inline styles in HTML (the security policy blocks them); `h(..., {style: {...}})` is fine.

The final stylesheet, `polish.css`, supplies the dashboard styling and responsive refinements. Screen behavior remains in the JavaScript views.

## Interface helpers

- `ui.js`: `h, field, input, select, form, dialog, confirm, toast, button, badge, stripe, empty, closeDialogs`
- `app.js`: `saved(message, result)` shows a toast with Undo and redraws; `refresh()`; `go("#/subjects/ID")`; `where()`
- A screen exports `async function render(main, { id, query })` and appends to `main`.
- `editors.js`: `openNewAssignment({ subject_id, due_date })`, `openAssignment(id)`, `openClass({ id, date, item } | { subject_id })`, `openBusy({ id, date, item } | { date, time })` (leave out `item` to edit every week), `openExam({ id } | { subject_id })`, `openSession({ assignment_id, step_id, id })` (id only when moving one), `openNewSubject()`, `openEditSubject(subject)`
- CSS tokens and shared classes are in `base.css` (`.card .row .cols .list .badge .notice .empty .btn .btn.primary .stripe .muted .hint`). Screens put their own rules in their own file.
