import sqlite3
from datetime import datetime


class Repository:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS processed_files (
                    file_path TEXT PRIMARY KEY,
                    original_name TEXT,
                    new_name TEXT,
                    document_type TEXT,
                    company_name TEXT,
                    confidence REAL,
                    status TEXT,
                    reason TEXT,
                    processed_at TEXT
                )
            """)
            conn.commit()

    def is_processed(self, file_path: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM processed_files WHERE file_path = ?",
                (file_path,)
            ).fetchone()
            return row is not None

    def save_result(self, file_path, original_name, new_name, document_type, company_name, confidence, status, reason):
        with self._connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO processed_files (
                    file_path, original_name, new_name, document_type,
                    company_name, confidence, status, reason, processed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                file_path,
                original_name,
                new_name,
                document_type,
                company_name,
                confidence,
                status,
                reason,
                datetime.utcnow().isoformat(),
            ))
            conn.commit()