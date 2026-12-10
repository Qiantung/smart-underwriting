"""SQLite 数据库连接与 schema.sql 自动初始化底座（成员 A & B 共用）"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app.core.config import SCHEMA_SQL_PATH, SQLITE_DB_PATH, UPLOAD_DIR


def get_connection() -> sqlite3.Connection:
    SQLITE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(SQLITE_DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_database() -> None:
    """启动时幂等执行 docs/contracts/schema.sql，确保表结构与 5 款官方种子产品就绪"""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if not SCHEMA_SQL_PATH.exists():
        raise FileNotFoundError(f"未找到冻结表结构契约文件: {SCHEMA_SQL_PATH}")
    ddl_script = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with db_session() as conn:
        conn.executescript(ddl_script)
