"""SQLite database wrapper (works on desktop and Android)."""
import sqlite3


class Database:
    def __init__(self, path="hospital.db"):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS patients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ic TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
            phone TEXT NOT NULL, dob TEXT NOT NULL, gender TEXT NOT NULL,
            emergency TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS doctors(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, specialty TEXT NOT NULL, phone TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1, photo TEXT DEFAULT '',
            qualification TEXT DEFAULT '', license TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS schedules(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id INTEGER NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
            slot_min INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS appointments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            doctor_id INTEGER NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'booked', reason TEXT DEFAULT '', created TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'patient',
            patient_id INTEGER REFERENCES patients(id));
        CREATE TABLE IF NOT EXISTS waiting_list(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            doctor_id INTEGER NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            appointment_id INTEGER REFERENCES appointments(id));
        CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            appointment_id INTEGER REFERENCES appointments(id),
            key TEXT NOT NULL, params TEXT NOT NULL DEFAULT '{}',
            created TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
        """)
        cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(appointments)")]
        ucols = [r["name"] for r in self.conn.execute("PRAGMA table_info(users)")]
        dcols = [r["name"] for r in self.conn.execute("PRAGMA table_info(doctors)")]
        pcols = [r["name"] for r in self.conn.execute("PRAGMA table_info(patients)")]
        for table in ("waiting_list", "notifications"):      # link to the appointment (ERD)
            if "appointment_id" not in [r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")]:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN appointment_id INTEGER REFERENCES appointments(id)")
        if "photo" not in dcols:            # upgrade an older database file
            self.conn.execute("ALTER TABLE doctors ADD COLUMN photo TEXT DEFAULT ''")
        for col in ("qualification", "license"):
            if col not in dcols:
                self.conn.execute(f"ALTER TABLE doctors ADD COLUMN {col} TEXT DEFAULT ''")
        if "emergency" not in pcols:
            self.conn.execute("ALTER TABLE patients ADD COLUMN emergency TEXT DEFAULT ''")
        if "photo" not in ucols:
            self.conn.execute("ALTER TABLE users ADD COLUMN photo TEXT DEFAULT ''")
        if "created" not in cols:          # upgrade an older database file
            self.conn.execute("ALTER TABLE appointments ADD COLUMN created TEXT DEFAULT ''")
        self.conn.commit()

    def query(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def close(self):
        self.conn.close()

    def run(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return cur.lastrowid
