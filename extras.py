"""Event log database."""
import sqlite3


class EventLog:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, "
                        "time TEXT DEFAULT (datetime('now','localtime')), action TEXT, detail TEXT)")
        self.db.commit()

    def add(self, action, detail=""):
        self.db.execute("INSERT INTO events (action, detail) VALUES (?, ?)", (action, str(detail)))
        self.db.commit()

    def recent(self):
        return self.db.execute(
            "SELECT time, action, detail FROM events ORDER BY id DESC LIMIT 300").fetchall()
