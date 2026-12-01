-- History of date, time and place changes of an event, shown to registered volunteers.

-- up
CREATE TABLE event_changes (
    change_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    field       TEXT NOT NULL CHECK (field IN ('date', 'time', 'address', 'city')),
    old_value   TEXT,
    new_value   TEXT,
    changed_by  INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    changed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX idx_event_changes_event ON event_changes(event_id, changed_at);

-- down
DROP TABLE event_changes;
