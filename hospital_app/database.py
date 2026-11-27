"""SQLite database wrapper (works on desktop and Android)."""
import re
import sqlite3

# ID codes (Data Dictionary): P0001 patient, U0001 user, D0001 doctor, S0001 schedule,
# A0001 appointment, N0001 notification, W0001 waiting list entry
PREFIX = {"patients": "P", "users": "U", "doctors": "D", "schedules": "S",
          "appointments": "A", "notifications": "N", "waiting_list": "W"}
# columns that keep the code of another table
LINKS = {"schedules": {"doctor_id": "D"}, "appointments": {"patient_id": "P", "doctor_id": "D"},
         "users": {"patient_id": "P"}, "waiting_list": {"patient_id": "P", "doctor_id": "D", "appointment_id": "A"},
         "notifications": {"patient_id": "P", "appointment_id": "A"}}
ORDER = ["patients", "doctors", "schedules", "appointments", "users", "waiting_list", "notifications"]


class Database:
    def __init__(self, path="hospital.db"):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self._upgrade_ids()
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()

    def _create_tables(self, upgrade=True):
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS patients(
            id TEXT PRIMARY KEY,
            ic TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
            phone TEXT NOT NULL, dob TEXT NOT NULL, gender TEXT NOT NULL,
            emergency TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS doctors(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL, specialty TEXT NOT NULL, phone TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1, photo TEXT DEFAULT '',
            qualification TEXT NOT NULL DEFAULT '', license TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS schedules(
            id TEXT PRIMARY KEY,
            doctor_id TEXT NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
            slot_min INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS appointments(
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL REFERENCES patients(id),
            doctor_id TEXT NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'booked', reason TEXT DEFAULT '', created TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'patient',
            patient_id TEXT REFERENCES patients(id), photo TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS waiting_list(
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL REFERENCES patients(id),
            doctor_id TEXT NOT NULL REFERENCES doctors(id),
            date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            appointment_id TEXT REFERENCES appointments(id));
        CREATE TABLE IF NOT EXISTS notifications(
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL REFERENCES patients(id),
            appointment_id TEXT REFERENCES appointments(id),
            key TEXT NOT NULL, params TEXT NOT NULL DEFAULT '{}',
            created TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
        """)
        if not upgrade:
            return
        cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(appointments)")]
        ucols = [r["name"] for r in self.conn.execute("PRAGMA table_info(users)")]
        dcols = [r["name"] for r in self.conn.execute("PRAGMA table_info(doctors)")]
        pcols = [r["name"] for r in self.conn.execute("PRAGMA table_info(patients)")]
        for table in ("waiting_list", "notifications"):      # link to the appointment (ERD)
            if "appointment_id" not in [r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")]:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN appointment_id TEXT REFERENCES appointments(id)")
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
        for table, col in (("patients", "phone"), ("patients", "emergency"), ("doctors", "phone")):   # 0123456789 -> 012-3456789
            for r in self.conn.execute(f"SELECT id,{col} FROM {table} WHERE {col} GLOB '[0-9]*' AND {col} NOT LIKE '%-%'").fetchall():
                self.conn.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (r[1][:3] + "-" + r[1][3:], r["id"]))
        if "patients" not in [r["table"] for r in self.conn.execute("PRAGMA foreign_key_list(notifications)")]:
            self._rebuild_notifications()          # older file: add the PatientID foreign key (DBDL)
        self.conn.commit()

    def _rebuild_notifications(self):
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("ALTER TABLE notifications RENAME TO old_notifications")
        self.conn.executescript("""
        CREATE TABLE notifications(
            id TEXT PRIMARY KEY,
            patient_id TEXT NOT NULL REFERENCES patients(id),
            appointment_id TEXT REFERENCES appointments(id),
            key TEXT NOT NULL, params TEXT NOT NULL DEFAULT '{}',
            created TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
        INSERT INTO notifications SELECT * FROM old_notifications WHERE patient_id IN (SELECT id FROM patients);
        DROP TABLE old_notifications;""")
        self.conn.execute("PRAGMA foreign_keys = ON")

    def _upgrade_ids(self):
        """An old database file has number IDs (1, 2, 3). Copy it into tables that use P0001-style codes."""
        old = {r["name"]: r["type"] for r in self.conn.execute("PRAGMA table_info(patients)")}
        if not old or old.get("id", "TEXT").upper() != "INTEGER":
            return
        self.conn.commit()
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("PRAGMA legacy_alter_table = ON")
        for t in ORDER:
            self.conn.execute(f"ALTER TABLE {t} RENAME TO old_{t}")
        self._create_tables(upgrade=False)
        for t in ORDER:
            new = [r["name"] for r in self.conn.execute(f"PRAGMA table_info({t})")]
            have = [r["name"] for r in self.conn.execute(f"PRAGMA table_info(old_{t})")]
            cols = [c for c in new if c in have]
            codes = dict(LINKS.get(t, {}), id=PREFIX[t])
            sel = [f"CASE WHEN {c} IS NULL THEN NULL ELSE printf('{codes[c]}%04d', {c}) END" if c in codes else c for c in cols]
            self.conn.execute(f"INSERT INTO {t}({','.join(cols)}) SELECT {','.join(sel)} FROM old_{t}")
        for t in ORDER:
            self.conn.execute(f"DROP TABLE old_{t}")
        self.conn.execute("PRAGMA legacy_alter_table = OFF")
        self.conn.commit()

    def next_id(self, table):
        last = self.conn.execute(f"SELECT MAX(id) FROM {table}").fetchone()[0]
        return f"{PREFIX[table]}{(int(last[1:]) + 1) if last else 1:04d}"

    def query(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def close(self):
        self.conn.close()

    def run(self, sql, args=()):
        """Runs one change. A new row in a table with a code ID gets the next code (P0001, P0002 ...), and the code is returned."""
        m = re.match(r"\s*INSERT INTO (\w+)\(", sql)
        new_id = None
        if m and m.group(1) in PREFIX:
            new_id = self.next_id(m.group(1))
            sql = sql.replace("(", "(id,", 1).replace("VALUES(", "VALUES(?,", 1)
            args = (new_id,) + tuple(args)
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return new_id if new_id else cur.lastrowid
