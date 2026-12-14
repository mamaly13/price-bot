"""ذخیره هشدارهای قیمت در SQLite."""
import os
import sqlite3

PATH = os.environ.get("DB_PATH", "alerts.db")
LIMIT = 10


def _run(sql, args=()):
    db = sqlite3.connect(PATH, timeout=10)
    try:
        with db:
            return db.execute(sql, args).fetchall()
    finally:
        db.close()


def init():
    folder = os.path.dirname(os.path.abspath(PATH))
    os.makedirs(folder, exist_ok=True)
    _run("CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, chat INTEGER,"
         " symbol TEXT, target REAL, unit TEXT, above INTEGER)")


def add(chat, symbol, target, unit, above) -> bool:
    """False اگر این چت به سقف LIMIT هشدار رسیده باشد."""
    if len(of(chat)) >= LIMIT:
        return False
    _run("INSERT INTO alerts(chat,symbol,target,unit,above) VALUES(?,?,?,?,?)",
         (chat, symbol, target, unit, int(above)))
    return True


def of(chat):
    """هشدارهای یک چت: (id, symbol, target, unit, above)"""
    return _run("SELECT id,symbol,target,unit,above FROM alerts WHERE chat=? ORDER BY id", (chat,))


def every():
    return _run("SELECT id,chat,symbol,target,unit,above FROM alerts")


def delete(alert_id, chat):
    _run("DELETE FROM alerts WHERE id=? AND chat=?", (alert_id, chat))


def delete_chat(chat):
    """وقتی کاربر ربات را بلاک کرده یا چت پاک شده."""
    _run("DELETE FROM alerts WHERE chat=?", (chat,))
