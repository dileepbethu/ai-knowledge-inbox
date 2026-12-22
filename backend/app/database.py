import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from app.errors import AppError

class Database:
    def __init__(self, path: str):
        self.path = path

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def init(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS items(
                    id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    source_type TEXT NOT NULL CHECK(source_type IN ('note','url')),
                    source_url TEXT, raw_content TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('queued','processing','ready','failed')),
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS chunks(
                    item_id TEXT REFERENCES items(id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL, text TEXT NOT NULL,
                    embedding TEXT NOT NULL, embedding_model TEXT NOT NULL,
                    PRIMARY KEY(item_id, chunk_index)
                );
                CREATE INDEX IF NOT EXISTS idx_items_status ON items(status,created_at);
                CREATE INDEX IF NOT EXISTS idx_chunks_model ON chunks(embedding_model);
            """)
            # Single local worker; recover a job interrupted by a restart.
            db.execute("UPDATE items SET status='queued', error=NULL WHERE status='processing'")

    def add(self, source_type: str, content: str, title: str | None):
        item_id = uuid4().hex
        default_title = content.splitlines()[0][:75] if source_type == "note" else content[:150]
        with self.connect() as db:
            # Serialize the duplicate check and insert in one write transaction.
            db.execute("BEGIN IMMEDIATE")
            duplicate = db.execute(
                """SELECT id FROM items
                   WHERE source_type=? AND
                   ((source_type='note' AND raw_content=?) OR
                    (source_type='url' AND source_url=?))
                   LIMIT 1""",
                (source_type, content, content),
            ).fetchone()
            if duplicate:
                raise AppError(
                    "This source is already saved. Check Saved content, or retry it if indexing failed.",
                    409,
                )
            db.execute("""INSERT INTO items(id,title,source_type,source_url,raw_content,created_at,status)
                VALUES(?,?,?,?,?,?,'queued')""",
                (item_id, title or default_title, source_type,
                 content if source_type == "url" else None,
                 content if source_type == "note" else "",
                 datetime.now(timezone.utc).isoformat()))
        return self.get(item_id)

    def _items_query(self, db, filter_sql="", params=()):
        return db.execute("""SELECT i.id,i.title,i.source_type,i.source_url,i.created_at,i.status,i.error,
            substr(i.raw_content,1,180) AS preview,
            (SELECT count(*) FROM chunks c WHERE c.item_id=i.id) AS chunk_count
            FROM items i """ + filter_sql + " ORDER BY i.created_at DESC", params).fetchall()

    def get(self, item_id):
        with self.connect() as db:
            rows = self._items_query(db, "WHERE i.id=?", (item_id,))
            return dict(rows[0]) if rows else None

    def list_items(self):
        with self.connect() as db:
            return [dict(r) for r in self._items_query(db)]

    def claim(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM items WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if row is None:
                return None
            db.execute("UPDATE items SET status='processing' WHERE id=?", (row["id"],))
            return dict(row)

    def index(self, item_id, content, title, chunk_texts, embeddings, model):
        if len(chunk_texts) != len(embeddings):
            raise ValueError("Embedding count mismatch")
        with self.connect() as db:
            db.execute("DELETE FROM chunks WHERE item_id=?", (item_id,))
            db.executemany("INSERT INTO chunks VALUES(?,?,?,?,?)",
                [(item_id,i,t,json.dumps(v),model) for i,(t,v) in enumerate(zip(chunk_texts,embeddings))])
            db.execute("UPDATE items SET raw_content=?,title=?,status='ready',error=NULL WHERE id=?",
                       (content,title,item_id))

    def fail(self, item_id, message):
        with self.connect() as db:
            db.execute("UPDATE items SET status='failed',error=? WHERE id=?", (message,item_id))

    def retry(self, item_id):
        with self.connect() as db:
            result = db.execute("UPDATE items SET status='queued',error=NULL WHERE id=? AND status='failed'", (item_id,))
            return result.rowcount == 1

    def delete(self, item_id):
        with self.connect() as db:
            # Keep the status check and deletion atomic with respect to claim/retry.
            db.execute("BEGIN IMMEDIATE")
            item = db.execute("SELECT status FROM items WHERE id=?", (item_id,)).fetchone()
            if item is None:
                raise AppError("Item not found.", 404)
            if item["status"] in ("queued", "processing"):
                raise AppError("Wait until indexing finishes before deleting this source.", 409)
            # Foreign keys are enabled by connect(): all indexed chunks cascade.
            db.execute("DELETE FROM items WHERE id=?", (item_id,))

    def ready_chunks(self, embedding_model):
        with self.connect() as db:
            rows = db.execute("""SELECT c.item_id,c.chunk_index,c.text,c.embedding,i.title,i.source_url,i.source_type
                FROM chunks c JOIN items i ON i.id=c.item_id
                WHERE i.status='ready' AND c.embedding_model=?""", (embedding_model,)).fetchall()
            return [dict(row) for row in rows]
