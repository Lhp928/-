-- 售后有据 API 初始结构（契约 5：items / evidence_files / timeline_events /
-- extraction_jobs / export_jobs / idempotency_records）。所有写操作在事务内完成。

CREATE TABLE IF NOT EXISTS items (
    id             TEXT PRIMARY KEY,
    owner_id       TEXT NOT NULL,
    name           TEXT NOT NULL,
    model          TEXT NOT NULL DEFAULT '',
    category       TEXT NOT NULL DEFAULT '未分类',
    merchant       TEXT NOT NULL DEFAULT '',
    price_in_cents INTEGER,
    purchase_date  TEXT,
    status         TEXT NOT NULL DEFAULT 'pending',
    source         TEXT NOT NULL DEFAULT 'manual',
    missing        TEXT NOT NULL DEFAULT '',
    quote          TEXT NOT NULL DEFAULT '',
    duration       TEXT NOT NULL DEFAULT '',
    deadline       TEXT,
    icon           TEXT NOT NULL DEFAULT 'package',
    art            TEXT NOT NULL DEFAULT 'generic',
    revision       INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_owner ON items (owner_id);

CREATE TABLE IF NOT EXISTS evidence_files (
    id          TEXT PRIMARY KEY,
    item_id     TEXT NOT NULL,
    owner_id    TEXT NOT NULL,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    mime_type   TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    storage_key TEXT NOT NULL,
    uploaded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_files_item ON evidence_files (item_id);
CREATE INDEX IF NOT EXISTS idx_files_owner ON evidence_files (owner_id);

CREATE TABLE IF NOT EXISTS timeline_events (
    id         TEXT PRIMARY KEY,
    item_id    TEXT NOT NULL,
    owner_id   TEXT NOT NULL,
    date       TEXT NOT NULL,
    title      TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_item ON timeline_events (item_id);

CREATE TABLE IF NOT EXISTS extraction_jobs (
    id            TEXT PRIMARY KEY,
    item_id       TEXT NOT NULL,
    owner_id      TEXT NOT NULL,
    item_revision INTEGER NOT NULL,
    status        TEXT NOT NULL,
    file_ids      TEXT NOT NULL DEFAULT '[]',
    result        TEXT,
    error         TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_extraction_item ON extraction_jobs (item_id);
CREATE INDEX IF NOT EXISTS idx_extraction_status ON extraction_jobs (status);

CREATE TABLE IF NOT EXISTS export_jobs (
    id            TEXT PRIMARY KEY,
    item_id       TEXT NOT NULL,
    owner_id      TEXT NOT NULL,
    item_revision INTEGER NOT NULL,
    status        TEXT NOT NULL,
    snapshot      TEXT,
    artifact_path TEXT,
    error         TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    expires_at    TEXT
);

CREATE INDEX IF NOT EXISTS idx_export_item ON export_jobs (item_id);
CREATE INDEX IF NOT EXISTS idx_export_status ON export_jobs (status);

CREATE TABLE IF NOT EXISTS idempotency_records (
    user_id         TEXT NOT NULL,
    method          TEXT NOT NULL,
    path            TEXT NOT NULL,
    key             TEXT NOT NULL,
    request_hash    TEXT NOT NULL,
    state           TEXT NOT NULL,
    response_status INTEGER,
    response_body   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (user_id, method, path, key)
);