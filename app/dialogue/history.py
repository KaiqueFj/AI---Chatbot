from time import time

from app.persistence.database import DatabaseConnection


MAX_TURNS = 30
RETENTION_SECONDS = 7 * 24 * 60 * 60
MAX_REPLY_LENGTH = 4000


class ConversationHistory:
    @staticmethod
    def expire(db: DatabaseConnection) -> None:
        db.execute('DELETE FROM chat_history WHERE created_at <= ?', (int(time()) - RETENTION_SECONDS,))

    @staticmethod
    def record(db: DatabaseConnection, session_id: str, message: str, reply: str) -> None:
        ConversationHistory.expire(db)
        if len(reply) > MAX_REPLY_LENGTH:
            reply = reply[:MAX_REPLY_LENGTH - 1] + '…'
        db.execute(
            'INSERT INTO chat_history(session_id, message, reply, created_at) VALUES (?, ?, ?, ?)',
            (session_id, message, reply, int(time())),
        )
        db.execute(
            """
            DELETE FROM chat_history WHERE session_id = ? AND id < (
                SELECT id FROM chat_history WHERE session_id = ?
                ORDER BY id DESC LIMIT 1 OFFSET ?
            )
            """,
            (session_id, session_id, MAX_TURNS - 1),
        )

    @staticmethod
    def read(db: DatabaseConnection, session_id: str) -> list[dict[str, str]]:
        rows = db.execute(
            """
            SELECT message, reply FROM chat_history
            WHERE session_id = ? AND created_at > ?
            ORDER BY id DESC LIMIT ?
            """,
            (session_id, int(time()) - RETENTION_SECONDS, MAX_TURNS),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]
