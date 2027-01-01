# Learning walkthroughs

One short session per milestone, about 15 minutes each. Open the files named here and follow one click from the screen to the database and back. The "try it" edits are optional and small. After any edit, run `test.bat`. If a test fails, read which one, because it tells you what your change affected.

Interface edits appear when you refresh the page. For Python edits, start the app with `run.bat dev` and it restarts by itself.

---

## 1. Save an assignment (week 1)

**Trace:** press **Add assignment**, fill it in, press **Save assignment**.

1. `web/static/js/editors.js`, `openNewAssignment`: draws the form and calls `newId()` once, when the form opens.
2. `web/static/js/ui.js`, `form`: ignores a second click while the first is saving, and keeps your text if saving fails.
3. `web/app/routes/assignments.py`, `NewAssignment`: lists the allowed fields. A blank title or an impossible date stops here with a message for that field.
4. `add_assignment` in the same file: if the id already exists it returns the saved one, so a retry cannot make a copy.
5. `web/app/db.py`, `Change.insert`: writes one row to the `assignments` table.
6. Back in the browser, `saved()` in `app.js` shows the message and calls `refresh()`. The calendar asks the server for the week again and draws what it gets.

**See it:** add an assignment, then open <http://127.0.0.1:8000/api/assignments>. That is the stored record.

**Try it:** in `openNewAssignment`, change the message `Saved ${result.item.title}`.

**Explain it back:** why does the id come from the browser and not from the database?

---

## 2. Keep it after a restart (week 2)

**Trace:** what happens when the server starts.

1. `web/app/main.py`, `lifespan`: calls `db.migrate()` before the first request.
2. `db.py`, `migrate`: compares the database's version number with the files in `web/app/migrations` and runs only the new ones.
3. `db.py`, `changing`: starts a transaction. Everything inside is saved together, or nothing is.

**See it:** add something, press Ctrl+C, run `run.bat` again and refresh.

**Why dates need care:** `due_date` and `due_time` are separate text columns. A date-only deadline has an empty time, not midnight, so the app never pretends you gave a time. `clock.py` is the only file that reads the clock.

**Try it:** in `db.py`, change `session_offset` in `DEFAULT_SETTINGS` from 10 to 15. Your saved settings win over defaults, so check it in a fresh database.

**Explain it back:** what could go wrong if two tables were saved in two separate transactions?

---

## 3. Edit, finish, submit, undo (week 3)

**Trace:** press **Mark work complete**, then **Undo**.

1. `routes/assignments.py`, `set_progress`: sets `work_completed_at`. The `status` column stays `in_progress`.
2. `planning.py`, `status_label`: turns those two facts into "Work complete, awaiting submission".
3. `db.py`, `Change._remember`: before the edit, the old row was copied into `change_log`.
4. `db.py`, `undo`: puts the copy back, unless a newer change touched the same row.

**See it:** Settings has a Recent changes list. Undo two things in the wrong order and read the message.

**Try it:** change the wording in `status_label`, run `test.bat`, and see which tests notice. Then change it back.

**Explain it back:** why are "finished" and "submitted" two different columns?

---

## 4. Import a timetable (stage 1)

**Trace:** choose a picture, press send, review the rows, preview, confirm.

1. `routes/timetable.py`, `read_picture`: the only place in the app that contacts an AI service, and only after you press the button.
2. `timetable/extract.py`, `clean_image` then `ask`: checks the file really is a picture, makes a smaller copy without location data, and sends it. `is_free` refuses any paid model.
3. `extract.py`, `parse_answer` and `clean_row`: the reply is treated as untrusted. Anything that is not a sensible code, day or time is dropped, never guessed.
4. `timetable/reconcile.py`, `describe`: matches codes to the course list you loaded and writes the warnings beside each row.
5. `reconcile.py`, `compare`: works out new, changed and unchanged classes without saving.
6. `routes/timetable.py`, `confirm`: works it out again and saves inside one `changing()`, so one Undo removes the whole import.

**See it:** no key is needed to add classes by hand on the same screen. Import the same rows twice and check that the second preview says nothing is new.

**Try it:** copy `web/sample_data/courses.sample.csv`, change a name, and load your copy on the import page.

**Explain it back:** why does the server compare again on confirm, when the browser already has the preview?

---

## 5. Calendar and subject pages (stage 2)

**Trace:** open a class in the calendar, choose **Only** that day, change the time.

1. `editors.js`, `openClass`: offers "only this day" and "every week".
2. `routes/calendar.py`, `edit_one_occurrence`: saves one row in `occurrence_exceptions`. The class itself is not edited.
3. `occurrences.py`, `expand`: turns weekly classes into real dates and swaps in the exceptions. The calendar, the conflict check and the scheduler all call this one function.
4. `views/calendar.js`, `lanes`: puts overlapping items side by side.

**Try it:** in `views/calendar.js`, change `SCALE` to `1.4` to make the week taller.

**Explain it back:** what would break if the calendar and the scheduler each worked out class dates in their own way?

---

## 6. Replanning (stage 3)

**Trace:** plan work on Wednesday, then add a personal block on top of it.

1. `planning.py`, `add_problems`: compares each session with everything else at that time. Nothing is stored; it is worked out on every request.
2. `planning.py`, `today`: lists sessions with a conflict or with unfinished work under "Needs a new time".
3. `planning.py`, `suggest_for`: collects busy times and calls the scheduler.
4. `scheduler.py`, `free_gaps` then `suggest`: lists the free gaps before the deadline and takes the earliest one that fits.
5. `js/suggestion.js`, `accept`: only this click moves the session. The due date is in another table and is never touched.

**See it:** `web/tests/test_scheduler.py` is the easiest test file to read. Each test is one rule.

**Try it:** change `STEP` in `scheduler.py` from 15 to 30 and predict which tests fail before you run them.

**Explain it back:** why does the scheduler take plain times instead of reading the database itself?

---

## 7. Reminders and the focus timer (stage 4)

**Trace:** start a 25-minute session and refresh the page.

1. `routes/today.py`, `start_focus`: stores the start time and moves a To do assignment to In progress.
2. `focus.py`, `elapsed_seconds`: now, minus the start, minus the pauses. No countdown is stored, so a refresh cannot change it.
3. `js/focus.js`, `tick`: only draws the number.
4. `reminders.py`, `due_reminders`: works out what is due now. The `key` contains the due date, so a moved deadline counts as a new reminder.

**See it:** finish the work, check the reminder is still there, then mark it submitted.

**Try it:** in `openStart` in `js/focus.js`, add `start(15)` beside the other two buttons.

**Explain it back:** why do deadline reminders snooze while session reminders can be dismissed?

---

## 8. How we know it works (stage 5)

- `web/tests/conftest.py` gives every test its own empty database and a clock it can move.
- `web/tests/test_browser_story.py` is the lab report story, clicked through in a real browser at laptop and phone size.

**Try it:** write one test for a rule you care about. Copy a short one from `test_planner.py`.
