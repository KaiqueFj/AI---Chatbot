from sqlite3 import Connection
from time import time


MAX_TURNS = 30
RETENTION_SECONDS = 7 * 24 * 60 * 60
MAX_REPLY_LENGTH = 4000


class ConversationHistory:
    @staticmethod
    def initialize(db: Connection) -> None:
        db.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY,
                session_id TEXT NOT NULL,
                message TEXT NOT NULL,
                reply TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
        """)
        db.execute('CREATE INDEX IF NOT EXISTS chat_history_session ON chat_history(session_id, id)')
        db.execute('CREATE INDEX IF NOT EXISTS chat_history_expiration ON chat_history(created_at)')
        ConversationHistory.expire(db)

    @staticmethod
    def expire(db: Connection) -> None:
        db.execute('DELETE FROM chat_history WHERE created_at <= ?', (int(time()) - RETENTION_SECONDS,))

    @staticmethod
    def record(db: Connection, session_id: str, message: str, reply: str) -> None:
        ConversationHistory.expire(db)
        if len(reply) > MAX_REPLY_LENGTH:
            reply = reply[:MAX_REPLY_LENGTH - 1] + '…'
        db.execute(
            'INSERT INTO chat_history(session_id, message, reply, created_at) VALUES (?, ?, ?, ?)',
            (session_id, message, reply, int(time())),
        )
        db.execute(
            """
            DELETE FROM chat_history WHERE session_id = ? AND id IN (
                SELECT id FROM chat_history WHERE session_id = ?
                ORDER BY id DESC LIMIT -1 OFFSET ?
            )
            """,
            (session_id, session_id, MAX_TURNS),
        )

    @staticmethod
    def read(db: Connection, session_id: str) -> list[dict[str, str]]:
        rows = db.execute(
            """
            SELECT message, reply FROM chat_history
            WHERE session_id = ? AND created_at > ?
            ORDER BY id DESC LIMIT ?
            """,
            (session_id, int(time()) - RETENTION_SECONDS, MAX_TURNS),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]
