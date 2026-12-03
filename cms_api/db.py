from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


class Database:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5, options="-c timezone=UTC") as conn:
            yield conn

    def migrate(self):
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(826034)")
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY)")
            versions = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
            for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                if migration.stem not in versions:
                    conn.execute(migration.read_text(encoding="utf-8"))
                    conn.execute("INSERT INTO schema_migrations VALUES (%s)", (migration.stem,))
