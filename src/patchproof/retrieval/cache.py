"""Persistent SQLite embedding cache.

Key: (provider, model, model_version, sha256(normalised input), config). Stores only vectors and
hashes: no credentials, no case provenance, no private data. Provenance (which chunk/commit used a
vector) stays in the chunk/evidence layer.
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS embeddings (
  provider TEXT NOT NULL, model TEXT NOT NULL, model_version TEXT NOT NULL,
  content_sha256 TEXT NOT NULL, config TEXT NOT NULL,
  dim INTEGER NOT NULL, vector BLOB NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY (provider, model, model_version, content_sha256, config)
);
"""


def normalise_text(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def input_hash(text: str) -> str:
    return hashlib.sha256(normalise_text(text).encode("utf-8")).hexdigest()


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    api_calls: int = 0
    embedded_items: int = 0
    embed_latency_ms: float = 0.0
    corrupt_entries_dropped: int = 0
    db_recreated: bool = False
    batch_sizes: list[int] = field(default_factory=list)


class EmbeddingCache:
    def __init__(
        self, path: Path, *, provider: str, model: str, model_version: str, config: str
    ) -> None:
        self.path = Path(path)
        self.key = (provider, model, model_version or "unknown")
        self.config = config
        self.stats = CacheStats()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._open()

    def _open(self) -> None:
        try:
            self.db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)
            self.db.execute("SELECT count(*) FROM embeddings").fetchone()
        except sqlite3.DatabaseError:
            try:
                self.db.close()
            except Exception:  # noqa: BLE001, S110
                pass
            quarantine = self.path.with_suffix(f".corrupt-{int(time.time())}")
            self.path.rename(quarantine)
            for suffix in ("-wal", "-shm"):
                Path(str(self.path) + suffix).unlink(missing_ok=True)
            self.stats.db_recreated = True
            self.db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)

    def get(self, text: str) -> list[float] | None:
        h = input_hash(text)
        try:
            row = self.db.execute(
                "SELECT dim, vector FROM embeddings WHERE provider=? AND model=? AND model_version=? "
                "AND content_sha256=? AND config=?",
                (*self.key, h, self.config),
            ).fetchone()
        except sqlite3.DatabaseError:
            self.stats.misses += 1
            return None
        if row is None:
            self.stats.misses += 1
            return None
        dim, blob = row
        vec = _decode(blob, dim)
        if vec is None:  # corrupt entry: drop and treat as miss
            self.db.execute(
                "DELETE FROM embeddings WHERE provider=? AND model=? AND model_version=? "
                "AND content_sha256=? AND config=?",
                (*self.key, h, self.config),
            )
            self.stats.corrupt_entries_dropped += 1
            self.stats.misses += 1
            return None
        self.stats.hits += 1
        return vec

    def put_many(self, items: list[tuple[str, list[float]]]) -> None:
        rows = []
        for text, vec in items:
            if not vec or not all(math.isfinite(v) for v in vec):
                raise ValueError("refusing to cache empty or non-finite vector")
            rows.append(
                (*self.key, input_hash(text), self.config, len(vec), _encode(vec), time.time())
            )
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.executemany("INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?,?,?,?,?)", rows)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def count(self) -> int:
        return self.db.execute("SELECT count(*) FROM embeddings").fetchone()[0]

    def close(self) -> None:
        self.db.close()


def _encode(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _decode(blob: bytes, dim: int) -> list[float] | None:
    if not isinstance(blob, bytes) or dim <= 0 or len(blob) != dim * 4:
        return None
    vec = list(struct.unpack(f"<{dim}f", blob))
    return vec if all(math.isfinite(v) for v in vec) else None
