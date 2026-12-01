-- Support requests from volunteers and organizations, answered by administrators.

-- up
CREATE TABLE support_requests (
    request_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    topic          TEXT NOT NULL CHECK (topic IN ('account', 'event', 'hours', 'verification', 'bug', 'other')),
    subject        TEXT NOT NULL CHECK (length(subject) BETWEEN 5 AND 120),
    event_id       INTEGER REFERENCES events(event_id) ON DELETE SET NULL,
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'resolved')),
    assigned_to    INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    helpful        INTEGER CHECK (helpful IN (0, 1)),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    waiting_since  TEXT,
    first_reply_at TEXT,
    last_staff_at  TEXT,
    user_seen_at   TEXT,
    resolved_at    TEXT
);
CREATE INDEX idx_support_requests_status ON support_requests(status, waiting_since);
CREATE INDEX idx_support_requests_user ON support_requests(user_id, created_at);

CREATE TABLE support_messages (
    message_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES support_requests(request_id) ON DELETE CASCADE,
    user_id     INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    is_staff    INTEGER NOT NULL DEFAULT 0 CHECK (is_staff IN (0, 1)),
    body        TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 4000),
    file_path   TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX idx_support_messages_request ON support_messages(request_id, created_at);

-- down
DROP TABLE support_messages;
DROP TABLE support_requests;
