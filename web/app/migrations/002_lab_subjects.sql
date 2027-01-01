-- A lab and a lecture may have the same official course code.
ALTER TABLE subjects ADD COLUMN component TEXT NOT NULL DEFAULT 'theory'
    CHECK (component IN ('theory', 'lab'));
