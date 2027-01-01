# Course names and slot timings

Semesterly does not know any real VIT course names, codes or slot timings, and it
never guesses them. You can give it a list in a small file.

**The files in this folder are made up.** They only show the format. Do not use
them for your real timetable.

## Make your own files

1. Copy `courses.sample.csv` and `slots.sample.csv` and give the copies new names.
2. Open the copies in Excel or Notepad and delete every sample line. Keep the first line.
3. Fill them in from VIT's official documents, such as your course registration page
   and the slot timetable published for your campus and term.
4. In `source`, write which document you used and its date.
5. Put `1` in `verified` only for lines you compared with that document. Otherwise put `0`.
6. In Semesterly, open **Import timetable**, then **Course names and slot timings**, and choose the file.

## Course list: one line for each course

| column | meaning |
| --- | --- |
| `code` | course code as printed on the timetable. Spaces, dashes and capitals do not matter |
| `name` | official course name |
| `term` | the term the list is for. Use exactly the same words in both files |
| `source` | where you got it |
| `verified` | `1` if you checked it, otherwise `0` |

A line with the same code and term replaces the older one.

## Slot timings: one line for each weekly meeting of a slot

A slot that meets on Monday and Wednesday needs two lines.

| column | meaning |
| --- | --- |
| `slot` | slot label as printed on the timetable |
| `campus` | your campus |
| `term` | the term these timings are for |
| `weekday` | `Monday` to `Sunday`, or `0` (Monday) to `6` (Sunday) |
| `start_time`, `end_time` | 24-hour times, for example `09:00` |
| `source`, `verified` | same as above |

Loading slot timings replaces all older timings for the same campus and term.

## JSON

One JSON file can hold both lists. See `catalog.sample.json`.

## If something is wrong

Lines with a mistake are skipped, and Semesterly tells you the line number and the
reason. The other lines are still loaded.
