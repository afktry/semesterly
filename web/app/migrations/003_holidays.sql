-- Inclusive local dates. Class series stay intact across breaks.
CREATE TABLE holidays (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL CHECK (end_date >= start_date)
);
CREATE INDEX holidays_dates ON holidays(end_date, start_date);
