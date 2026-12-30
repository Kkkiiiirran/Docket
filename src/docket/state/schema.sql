CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    ts TEXT NOT NULL,
    type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    task_id TEXT,
    inputs TEXT NOT NULL,
    outputs TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    valid_to TEXT,
    source_id TEXT NOT NULL,
    source_version TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    tier TEXT NOT NULL,
    produced_by TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    parent_id TEXT,
    deps TEXT NOT NULL,
    capability TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    status TEXT NOT NULL,
    approval_id TEXT,
    due TEXT
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    payload_hash TEXT NOT NULL,
    source_versions TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS effects (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    committed_at TEXT NOT NULL
);
