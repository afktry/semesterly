-- Semesterly schema, version 1.
-- Dates are 'YYYY-MM-DD' and times are 'HH:MM', always in the student's own
-- time zone. Columns ending in _at are exact moments, stored in UTC.
-- There are no ON DELETE CASCADE rules: deletes go through db.Change so that
-- every removed row can be restored by Undo.

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL            -- JSON
);

CREATE TABLE subjects (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL,
    color       TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'manual',   -- manual | import | sample
    catalog_source TEXT NOT NULL DEFAULT '',      -- where the official name came from
    catalog_term   TEXT NOT NULL DEFAULT '',
    verified    INTEGER NOT NULL DEFAULT 0,       -- 1 only when matched to a verified catalog
    created_at  TEXT NOT NULL
);

-- One row per weekly class meeting. weekday: 0 = Monday ... 6 = Sunday.
CREATE TABLE class_meetings (
    id          TEXT PRIMARY KEY,
    subject_id  TEXT NOT NULL REFERENCES subjects(id),
    weekday     INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time  TEXT NOT NULL,
    end_time    TEXT NOT NULL,
    room        TEXT NOT NULL DEFAULT '',
    slot        TEXT NOT NULL DEFAULT '',
    start_date  TEXT NOT NULL,                    -- first day the class can happen
    end_date    TEXT,                             -- last day, or NULL for open-ended
    source      TEXT NOT NULL DEFAULT 'manual',   -- manual | import | sample
    edited      INTEGER NOT NULL DEFAULT 0        -- 1 once the student corrects an import
);

-- Personal commitments. weekdays is '' for a one-off block, or e.g. '0,2,4'.
CREATE TABLE busy_blocks (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    weekdays    TEXT NOT NULL DEFAULT '',
    start_date  TEXT NOT NULL,                    -- the day itself for a one-off block
    end_date    TEXT,
    start_time  TEXT NOT NULL,
    end_time    TEXT NOT NULL
);

-- "Only this week" changes to one occurrence of a class or recurring block.
CREATE TABLE occurrence_exceptions (
    id              TEXT PRIMARY KEY,
    owner_type      TEXT NOT NULL CHECK (owner_type IN ('class', 'busy')),
    owner_id        TEXT NOT NULL,
    occurrence_date TEXT NOT NULL,                -- the date it normally falls on
    cancelled       INTEGER NOT NULL DEFAULT 0,
    new_date        TEXT,
    new_start       TEXT,
    new_end         TEXT,
    new_room        TEXT,
    UNIQUE (owner_type, owner_id, occurrence_date)
);

CREATE TABLE assignments (
    id                TEXT PRIMARY KEY,           -- made by the browser, so a retry cannot duplicate
    subject_id        TEXT NOT NULL REFERENCES subjects(id),
    title             TEXT NOT NULL,
    due_date          TEXT NOT NULL,
    due_time          TEXT,                       -- NULL means the student gave only a date
    instructions      TEXT NOT NULL DEFAULT '',
    link              TEXT NOT NULL DEFAULT '',
    estimated_minutes INTEGER,
    status            TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in_progress', 'submitted')),
    work_completed_at TEXT,                       -- separate from submission on purpose
    submitted_at      TEXT,
    reminder_offsets  TEXT,                       -- JSON minutes-before list, NULL = use settings
    created_at        TEXT NOT NULL
);

CREATE TABLE steps (
    id                TEXT PRIMARY KEY,
    assignment_id     TEXT NOT NULL REFERENCES assignments(id),
    title             TEXT NOT NULL,
    estimated_minutes INTEGER,
    position          INTEGER NOT NULL DEFAULT 0,
    completed_at      TEXT
);

-- When the student plans to work. Independent of the due date.
CREATE TABLE work_sessions (
    id               TEXT PRIMARY KEY,
    assignment_id    TEXT NOT NULL REFERENCES assignments(id),
    step_id          TEXT REFERENCES steps(id),
    start_date       TEXT NOT NULL,
    start_time       TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    created_at       TEXT NOT NULL
);

CREATE TABLE exams (
    id               TEXT PRIMARY KEY,
    subject_id       TEXT NOT NULL REFERENCES subjects(id),
    title            TEXT NOT NULL,
    exam_date        TEXT NOT NULL,
    start_time       TEXT,
    duration_minutes INTEGER,
    room             TEXT NOT NULL DEFAULT ''
);

CREATE TABLE topics (
    id         TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL REFERENCES subjects(id),
    title      TEXT NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0,
    covered_at TEXT
);

-- Notes, links and private files. assignment_id is set when attached to a task.
CREATE TABLE resources (
    id            TEXT PRIMARY KEY,
    subject_id    TEXT NOT NULL REFERENCES subjects(id),
    assignment_id TEXT REFERENCES assignments(id),
    kind          TEXT NOT NULL CHECK (kind IN ('note', 'link', 'file')),
    title         TEXT NOT NULL,
    body          TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL DEFAULT '',
    stored_name   TEXT NOT NULL DEFAULT '',       -- random name on disk, never the uploaded one
    mime          TEXT NOT NULL DEFAULT '',
    size          INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE focus_sessions (
    id              TEXT PRIMARY KEY,
    assignment_id   TEXT NOT NULL REFERENCES assignments(id),
    step_id         TEXT REFERENCES steps(id),
    planned_minutes INTEGER NOT NULL,
    started_at      TEXT NOT NULL,
    paused_at       TEXT,                         -- set while paused
    paused_seconds  INTEGER NOT NULL DEFAULT 0,   -- total of earlier pauses
    ended_at        TEXT,
    focused_seconds INTEGER
);

-- Reminders are calculated, not stored. This only remembers what the student
-- has already seen, snoozed or dismissed. The key contains the due time, so
-- moving a deadline automatically gives it fresh reminders.
CREATE TABLE reminder_state (
    key          TEXT PRIMARY KEY,
    seen_at      TEXT,
    hidden_until TEXT,
    dismissed    INTEGER NOT NULL DEFAULT 0
);

-- Course names and slot timings loaded from a file the student chooses.
CREATE TABLE catalog_courses (
    code     TEXT NOT NULL,
    term     TEXT NOT NULL DEFAULT '',
    name     TEXT NOT NULL,
    source   TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (code, term)
);

CREATE TABLE slot_times (
    slot       TEXT NOT NULL,
    campus     TEXT NOT NULL DEFAULT '',
    term       TEXT NOT NULL DEFAULT '',
    weekday    INTEGER NOT NULL,
    start_time TEXT NOT NULL,
    end_time   TEXT NOT NULL,
    source     TEXT NOT NULL,
    verified   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (slot, campus, term, weekday, start_time)
);

-- Undo history: the rows as they were before each change.
CREATE TABLE change_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    label      TEXT NOT NULL,
    rows       TEXT NOT NULL,                     -- JSON [{table, id, before}]
    created_at TEXT NOT NULL,
    undone_at  TEXT
);

CREATE INDEX idx_assignments_due ON assignments(due_date);
CREATE INDEX idx_sessions_start ON work_sessions(start_date);
CREATE INDEX idx_meetings_subject ON class_meetings(subject_id);
