"""Business logic. One class per module (OOP). No GUI code here."""
import hashlib
import hmac
import json
import os
import re

from datetime import datetime, date, timedelta

APP_DIR = os.path.dirname(os.path.abspath(__file__))


class AppError(Exception):
    """Error with a translation key, so the GUI can show it in any language."""
    def __init__(self, key, **kw):
        super().__init__(key)
        self.key, self.kw = key, kw


def _valid_date(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def _mins(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(total):
    return f"{total // 60:02d}:{total % 60:02d}"


GENDERS = ("male", "female", "other", "not_say")      # Male, Female, Other, Prefer not to say
MAX_PHOTO_BYTES = 2 * 1024 * 1024                      # profile / doctor picture: max 2 MB, JPG, JPEG or PNG
PHOTO_TYPES = (".jpg", ".jpeg", ".png")
MAX_QUALIFICATION_WORDS = 200


def phone_digits(text):
    return re.sub(r"[\s-]", "", text or "")


def format_phone(text):
    """0123456789 -> 012-3456789 (the format kept in the database)."""
    d = phone_digits(text)
    return f"{d[:3]}-{d[3:]}" if d else ""


SPECIAL = set("!@#$%^&*()-_=+[]{};:'\",.<>/?\\|`~")


def password_rules(pw):
    """(long enough, has capital letter, has special character) - the app shows a tick for each."""
    pw = pw or ""
    return (len(pw) >= 8, any(c.isupper() for c in pw), any(c in SPECIAL for c in pw))


def dob_from_ic(ic):
    """IC = YYMMDD-PB-####. 50-99 means 1950-1999, small numbers mean 2000s (never in the future)."""
    d = "".join(c for c in (ic or "") if c.isdigit())
    if len(d) < 6:
        return None
    yy, mm, dd = int(d[:2]), int(d[2:4]), int(d[4:6])
    this_yy = date.today().year % 100
    for year in ((2000 + yy, 1900 + yy) if yy <= this_yy else (1900 + yy,)):
        try:
            born = date(year, mm, dd)
        except ValueError:
            return None
        if born <= date.today():
            return born.isoformat()
    return None


def picture_path(photo):
    """Full path of a saved picture, or None. The database keeps a path inside the app folder
    (works on any computer, written with / or \\) or a full path for pictures kept somewhere else."""
    if not photo or photo == "none":
        return None
    p = photo.replace("\\", "/")
    path = os.path.normpath(p if os.path.isabs(p) else os.path.join(APP_DIR, p))
    return path if os.path.exists(path) else None


def stored_path(path):
    """Path to keep in the database: relative to the app folder when the file is inside it."""
    full = os.path.abspath(path)
    try:
        if os.path.commonpath([full, APP_DIR]) == APP_DIR:
            return os.path.relpath(full, APP_DIR).replace(os.sep, "/")
    except ValueError:                       # another drive (Windows)
        pass
    return full


def _remove_own_picture(photo):
    """Delete a picture only if the app saved it in a 'photos' folder (never the sample pictures)."""
    path = picture_path(photo)
    if path and os.path.basename(os.path.dirname(path)) == "photos":
        os.remove(path)


def _is_past(day, time):
    return datetime.strptime(f"{day} {time}", "%Y-%m-%d %H:%M") <= datetime.now()


class NotificationManager:
    """Messages for the patient (shown with the bell in the top bar).
    The key + values are saved, so the text can be shown in any language."""

    def __init__(self, db):
        self.db = db

    def add(self, patient_id, key, appointment_id=None, **params):
        if patient_id:
            self.db.run("INSERT INTO notifications(patient_id,appointment_id,key,params,created) VALUES(?,?,?,?,?)",
                        (patient_id, appointment_id, key, json.dumps(params),
                         datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    def for_patient(self, patient_id, limit=60):
        rows = self.db.query("SELECT * FROM notifications WHERE patient_id=? ORDER BY id DESC LIMIT ?", (patient_id, limit))
        return [dict(r, params=json.loads(r["params"])) for r in rows]

    def unread(self, patient_id):
        return self.db.one("SELECT COUNT(*) FROM notifications WHERE patient_id=? AND seen=0", (patient_id,))[0]

    def mark_read(self, patient_id):
        self.db.run("UPDATE notifications SET seen=1 WHERE patient_id=?", (patient_id,))

    def clear(self, patient_id):
        self.db.run("DELETE FROM notifications WHERE patient_id=?", (patient_id,))

    def remind_upcoming(self, patient_id, hours=24):
        """Unique feature: when the patient logs in, remind about visits in the next 24 hours.
        Each visit is reminded only once. Returns how many reminders were added."""
        now = datetime.now()
        limit = (now + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
        rows = self.db.query("SELECT a.id,a.date,a.time,d.name FROM appointments a JOIN doctors d ON d.id=a.doctor_id "
                             "WHERE a.patient_id=? AND a.status='booked' AND (a.date||' '||a.time)>? AND (a.date||' '||a.time)<=?",
                             (patient_id, now.strftime("%Y-%m-%d %H:%M"), limit))
        done = {json.loads(n["params"]).get("appt") for n in
                self.db.query("SELECT params FROM notifications WHERE patient_id=? AND key='n_reminder'", (patient_id,))}
        added = 0
        for r in rows:
            if r["id"] in done:
                continue
            self.add(patient_id, "n_reminder", appointment_id=r["id"], doctor=r["name"], date=r["date"], time=r["time"], appt=r["id"])
            added += 1
        return added


class AuthManager:
    """Login, register and passwords. Default admin: admin / admin123 (can be changed in Settings)."""
    ADMIN_USER, ADMIN_PASS = "admin", "admin123"

    notes = None

    def __init__(self, db, patients):
        self.db, self.patients = db, patients
        self.ensure_admin()

    # ---- password hashing (salted PBKDF2)
    @staticmethod
    def hash_password(pw, salt=None):
        salt = salt or os.urandom(8).hex()
        h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 60000).hex()
        return f"{salt}${h}"

    @classmethod
    def check_password(cls, pw, stored):
        salt = stored.split("$")[0]
        return hmac.compare_digest(cls.hash_password(pw, salt), stored)

    def ensure_admin(self):
        if not self.db.one("SELECT 1 FROM users WHERE role='admin'"):
            self.db.run("INSERT INTO users(username,password,role) VALUES(?,?,'admin')",
                        (self.ADMIN_USER, self.hash_password(self.ADMIN_PASS)))

    def login(self, username, password, role=None):
        """role='admin' or 'patient' keeps the two login pages separate."""
        u = self.db.one("SELECT * FROM users WHERE username=?", ((username or "").strip(),))
        if not u or (role and u["role"] != role) or not self.check_password(password or "", u["password"]):
            raise AppError("msg_login_bad")
        if u["patient_id"] and self.notes and u["role"] == "patient":
            self.notes.remind_upcoming(u["patient_id"])
        return dict(u)

    @staticmethod
    def check_username(username):
        if not re.fullmatch(r"[A-Za-z0-9_.]{4,20}", username or ""):
            raise AppError("msg_user_bad")

    @staticmethod
    def check_new_password(password):
        if not all(password_rules(password)):
            raise AppError("msg_pass_bad")

    def check_ic_available(self, ic, name):
        """Used in register step 1: stops early if this IC already has an account."""
        existing = self.patients.by_ic(ic)
        if existing:
            if self.db.one("SELECT 1 FROM users WHERE patient_id=?", (existing["id"],)):
                raise AppError("msg_ic_registered")
            if existing["name"].strip().lower() != (name or "").strip().lower():
                raise AppError("msg_dup_ic", name=existing["name"])

    def check_account(self, username, password, password2):
        """Used in register step 3."""
        self.check_username((username or "").strip())
        self.check_new_password(password)
        if password != password2:
            raise AppError("msg_pass_match")
        if self.db.one("SELECT 1 FROM users WHERE username=?", ((username or "").strip(),)):
            raise AppError("msg_user_taken")

    def register(self, ic, name, phone, dob, gender, username, password, password2, emergency=None):
        username = (username or "").strip()
        self.check_username(username)
        self.check_new_password(password)
        if password != password2:
            raise AppError("msg_pass_match")
        if self.db.one("SELECT 1 FROM users WHERE username=?", (username,)):
            raise AppError("msg_user_taken")
        existing = self.patients.by_ic(ic)
        if existing:
            # record made by the admin: link it only if no account yet and the name matches
            has_acc = self.db.one("SELECT 1 FROM users WHERE patient_id=?", (existing["id"],))
            if has_acc:
                raise AppError("msg_ic_registered")
            if existing["name"].strip().lower() != (name or "").strip().lower():
                raise AppError("msg_dup_ic", name=existing["name"])
            pid = existing["id"]
            if emergency is not None:
                self.patients.check_fields(emergency=emergency)
                self.db.run("UPDATE patients SET emergency=? WHERE id=?", (format_phone(emergency), pid))
        else:
            pid = self.patients.add(ic, name, phone, dob or dob_from_ic(ic), gender, emergency)
        uid = self.db.run("INSERT INTO users(username,password,role,patient_id) VALUES(?,?,'patient',?)",
                          (username, self.hash_password(password), pid))
        return dict(self.db.one("SELECT * FROM users WHERE id=?", (uid,)))

    def change_password(self, user_id, old, new, new2):
        u = self.db.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not u or not self.check_password(old or "", u["password"]):
            raise AppError("msg_old_pass_bad")
        self.check_new_password(new)
        if new != new2:
            raise AppError("msg_pass_match")
        self.db.run("UPDATE users SET password=? WHERE id=?", (self.hash_password(new), user_id))
        if self.notes and u["patient_id"]:
            self.notes.add(u["patient_id"], "n_pass_changed")

    def change_username(self, user_id, new_username, password):
        u = self.db.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not u or not self.check_password(password or "", u["password"]):
            raise AppError("msg_old_pass_bad")
        new_username = (new_username or "").strip()
        self.check_username(new_username)
        other = self.db.one("SELECT id FROM users WHERE username=?", (new_username,))
        if other and other["id"] != user_id:
            raise AppError("msg_user_taken")
        self.db.run("UPDATE users SET username=? WHERE id=?", (new_username, user_id))

    def reset_password(self, patient_id, new="Reset@123"):
        """Admin: set a patient's password again (for patients who forgot it)."""
        self.db.run("UPDATE users SET password=? WHERE patient_id=?", (self.hash_password(new), patient_id))
        if self.notes:
            self.notes.add(patient_id, "n_pass_reset")

    def account_of(self, patient_id):
        return self.db.one("SELECT * FROM users WHERE patient_id=?", (patient_id,))


class PatientManager:
    """Module 1 (Leo Lim): patients. Unique feature: duplicate check by IC."""
    def __init__(self, db):
        self.db = db

    @staticmethod
    def check_fields(ic=None, name=None, phone=None, dob=None, emergency=None):
        """Checks only the parts that are given (the register page asks step by step)."""
        if ic is not None and not re.fullmatch(r"\d{12}", re.sub(r"[\s-]", "", ic or "")):
            raise AppError("msg_ic_bad")
        if ic is not None and not dob_from_ic(ic):
            raise AppError("msg_ic_date")
        if name is not None and not (name or "").strip():
            raise AppError("msg_name_bad")
        if phone is not None and not re.fullmatch(r"\d{9,12}", re.sub(r"[\s-]", "", phone or "")):
            raise AppError("msg_phone_bad")
        if dob is not None and (not _valid_date(dob) or dob > date.today().isoformat()):
            raise AppError("msg_dob_bad")
        if emergency is not None and not re.fullmatch(r"\d{9,12}", re.sub(r"[\s-]", "", emergency or "")):
            raise AppError("msg_emergency_bad")

    def _check(self, ic, name, phone, dob, exclude_id=None, emergency=None):
        ic, name, phone, dob = ic or "", name or "", phone or "", dob or ""      # empty = missing, so it is checked
        dob = dob or dob_from_ic(ic) or ""                                       # birthday comes from the IC
        if emergency is not None:
            emergency = emergency or ""
        self.check_fields(ic, name, phone, dob, emergency)
        ic = re.sub(r"[\s-]", "", ic)
        phone = format_phone(phone)
        dup = self.db.one("SELECT id,name FROM patients WHERE ic=?", (ic,))
        if dup and dup["id"] != exclude_id:
            raise AppError("msg_dup_ic", name=dup["name"])
        return ic, name.strip(), phone, dob

    @staticmethod
    def _check_gender(gender):
        if gender not in GENDERS:
            raise AppError("msg_pick_all")

    def add(self, ic, name, phone, dob, gender, emergency=None):
        ic, name, phone, dob = self._check(ic, name, phone, dob, emergency=emergency)
        self._check_gender(gender)
        return self.db.run("INSERT INTO patients(ic,name,phone,dob,gender,emergency) VALUES(?,?,?,?,?,?)",
                           (ic, name, phone, dob, gender, format_phone(emergency)))

    def update(self, pid, ic, name, phone, dob, gender, emergency=None):
        """emergency=None keeps the saved number; a text value is checked and saved."""
        ic, name, phone, dob = self._check(ic, name, phone, dob, exclude_id=pid, emergency=emergency)
        self._check_gender(gender)
        self.db.run("UPDATE patients SET ic=?,name=?,phone=?,dob=?,gender=? WHERE id=?",
                    (ic, name, phone, dob, gender, pid))
        if emergency is not None:
            self.db.run("UPDATE patients SET emergency=? WHERE id=?", (format_phone(emergency), pid))

    def delete(self, pid):
        if self.db.one("SELECT 1 FROM appointments WHERE patient_id=? AND status='booked'", (pid,)):
            raise AppError("msg_has_appt")
        self.db.run("DELETE FROM users WHERE patient_id=?", (pid,))
        self.db.run("DELETE FROM waiting_list WHERE patient_id=?", (pid,))
        self.db.run("DELETE FROM appointments WHERE patient_id=?", (pid,))
        self.db.run("DELETE FROM notifications WHERE patient_id=?", (pid,))
        self.db.run("DELETE FROM patients WHERE id=?", (pid,))

    def search(self, text=""):
        like = f"%{text.strip()}%"
        return self.db.query("SELECT * FROM patients WHERE name LIKE ? OR ic LIKE ? OR phone LIKE ? ORDER BY name",
                             (like, like, like))

    def by_ic(self, ic):
        ic = re.sub(r"[\s-]", "", ic or "")
        return self.db.one("SELECT * FROM patients WHERE ic=?", (ic,))

    def get(self, pid):
        return self.db.one("SELECT * FROM patients WHERE id=?", (pid,))


class DoctorManager:
    """Module 2 (Leo Lim): doctors."""
    def __init__(self, db, photo_folder=None):
        self.db, self.photo_folder = db, photo_folder

    @staticmethod
    def _check(name, specialty, qualification, license, phone=""):
        """Name, specialty, qualification and licence are required. The qualification has at most 200 words."""
        if not (name or "").strip() or not (specialty or "").strip():
            raise AppError("msg_name_bad")
        if not (qualification or "").strip() or not (license or "").strip():
            raise AppError("msg_name_bad")
        if len(qualification.split()) > MAX_QUALIFICATION_WORDS:
            raise AppError("msg_qual_long")
        if (phone or "").strip() and not re.fullmatch(r"\d{9,12}", phone_digits(phone)):
            raise AppError("msg_phone_bad")

    def add(self, name, specialty, phone="", active=1, qualification=None, license=None):
        self._check(name, specialty, qualification, license, phone)
        return self.db.run("INSERT INTO doctors(name,specialty,phone,active,qualification,license) VALUES(?,?,?,?,?,?)",
                           (name.strip(), specialty.strip(), format_phone(phone), int(active),
                            (qualification or "").strip(), (license or "").strip()))

    def update(self, did, name, specialty, phone="", active=1, qualification=None, license=None):
        self._check(name, specialty, qualification, license, phone)
        self.db.run("UPDATE doctors SET name=?,specialty=?,phone=?,active=?,qualification=?,license=? WHERE id=?",
                    (name.strip(), specialty.strip(), format_phone(phone), int(active),
                     qualification.strip(), license.strip(), did))

    def delete(self, did):
        if self.db.one("SELECT 1 FROM appointments WHERE doctor_id=? AND status='booked'", (did,)):
            raise AppError("msg_has_appt")
        self.db.run("DELETE FROM waiting_list WHERE doctor_id=?", (did,))
        self.db.run("DELETE FROM schedules WHERE doctor_id=?", (did,))
        self.db.run("UPDATE notifications SET appointment_id=NULL WHERE appointment_id IN "
                    "(SELECT id FROM appointments WHERE doctor_id=?)", (did,))
        self.db.run("DELETE FROM appointments WHERE doctor_id=?", (did,))
        self.db.run("DELETE FROM doctors WHERE id=?", (did,))

    def all(self, active_only=False, text=""):
        like = f"%{text.strip()}%"
        sql = "SELECT * FROM doctors WHERE (name LIKE ? OR specialty LIKE ?)" + (" AND active=1" if active_only else "")
        return self.db.query(sql + " ORDER BY name", (like, like))

    def get(self, did):
        return self.db.one("SELECT * FROM doctors WHERE id=?", (did,))

    @staticmethod
    def photo_file(photo):
        """Full path of a doctor's picture (the database keeps a path inside the app folder), or None."""
        return picture_path(photo)

    def set_photo_image(self, did, img):
        """Save a picture (from a file or the camera, already rotated) as the doctor's picture."""
        from PIL import Image, ImageOps
        if not self.get(did):
            raise AppError("msg_pick_doctor")
        os.makedirs(self.photo_folder, exist_ok=True)
        path = os.path.join(self.photo_folder, f"doctor_{did}.png")
        ImageOps.fit(img.convert("RGB"), (256, 256), method=Image.LANCZOS).save(path)
        self.db.run("UPDATE doctors SET photo=? WHERE id=?", (stored_path(path), did))
        return path

    def remove_photo(self, did):
        """'none' (not empty) so the sample picture is not put back when the app starts again."""
        row = self.get(did)
        if row:
            _remove_own_picture(row["photo"])
        self.db.run("UPDATE doctors SET photo='none' WHERE id=?", (did,))

    def set_demo_photos(self):
        """Sample doctors get the pictures in assets/doctors (named after the doctor)."""
        for d in self.all():
            if not d["photo"]:
                rel = "assets/doctors/" + re.sub(r"\W+", "_", d["name"].replace("Dr.", "").strip().lower()) + ".png"
                if picture_path(rel):
                    self.db.run("UPDATE doctors SET photo=? WHERE id=?", (rel, d["id"]))


class ScheduleManager:
    """Module 3 (Lee Wei Jian): doctor working hours and time slots."""
    def __init__(self, db):
        self.db = db

    def add(self, doctor_id, day, start, end, slot_min):
        if not doctor_id:
            raise AppError("msg_pick_doctor")
        if not _valid_date(day) or day < date.today().isoformat():
            raise AppError("msg_pick_all")
        try:
            start_m, end_m, slot_min = _mins(start), _mins(end), int(slot_min)
        except (ValueError, TypeError, AttributeError):
            raise AppError("msg_time_bad")
        if end_m <= start_m or slot_min <= 0:
            raise AppError("msg_time_bad")
        for s in self.for_doctor(doctor_id, day):
            if _mins(start) < _mins(s["end"]) and _mins(end) > _mins(s["start"]):
                raise AppError("msg_overlap")
        return self.db.run("INSERT INTO schedules(doctor_id,date,start,end,slot_min) VALUES(?,?,?,?,?)",
                           (doctor_id, day, start, end, slot_min))

    def add_weekly(self, doctor_id, day, start, end, slot_min, weeks=1):
        """Same hours on the same weekday for several weeks. Returns how many were added."""
        if not _valid_date(day):
            raise AppError("msg_pick_all")
        added, first_error = 0, None
        d0 = datetime.strptime(day, "%Y-%m-%d").date()
        for w in range(int(weeks)):
            try:
                self.add(doctor_id, (d0 + timedelta(days=7 * w)).isoformat(), start, end, slot_min)
                added += 1
            except AppError as e:
                first_error = first_error or e
        if not added:
            raise first_error
        return added

    def delete(self, sid):
        s = self.db.one("SELECT * FROM schedules WHERE id=?", (sid,))
        if s and self.db.one(
                "SELECT 1 FROM appointments WHERE doctor_id=? AND date=? AND status='booked' AND time>=? AND time<?",
                (s["doctor_id"], s["date"], s["start"], s["end"])):
            raise AppError("msg_has_appt")
        self.db.run("DELETE FROM schedules WHERE id=?", (sid,))

    def for_doctor(self, doctor_id, day=None):
        if day:
            return self.db.query("SELECT * FROM schedules WHERE doctor_id=? AND date=? ORDER BY start", (doctor_id, day))
        return self.db.query("SELECT * FROM schedules WHERE doctor_id=? AND date>=? ORDER BY date,start",
                             (doctor_id, date.today().isoformat()))

    def dates(self, doctor_id):
        rows = self.db.query("SELECT DISTINCT date FROM schedules WHERE doctor_id=? AND date>=? ORDER BY date",
                             (doctor_id, date.today().isoformat()))
        return [r["date"] for r in rows]

    def has_schedule(self, doctor_id, day):
        return bool(self.db.one("SELECT 1 FROM schedules WHERE doctor_id=? AND date=?", (doctor_id, day)))

    def all_times(self, doctor_id, day):
        times = []
        for s in self.for_doctor(doctor_id, day):
            t = _mins(s["start"])
            while t + s["slot_min"] <= _mins(s["end"]):
                times.append(_hhmm(t))
                t += s["slot_min"]
        return times


class AppointmentBooking:
    """Module 4 (Lee Wei Jian): booking. Unique feature: automatic double-booking check."""
    notes = None          # NotificationManager (set by HospitalSystem)
    after_free = None     # called when a time becomes free: after_free(doctor_id, day)

    def __init__(self, db, schedules, doctors):
        self.db, self.schedules, self.doctors = db, schedules, doctors

    def _note(self, patient_id, key, doctor_id, day, time, appointment_id=None, **extra):
        if self.notes:
            d = self.doctors.get(doctor_id)
            self.notes.add(patient_id, key, appointment_id, doctor=d["name"] if d else "", date=day, time=time, **extra)

    def _freed(self, doctor_id, day):
        if self.after_free:
            self.after_free(doctor_id, day)

    def taken(self, doctor_id, day, exclude_id=None):
        rows = self.db.query("SELECT time FROM appointments WHERE doctor_id=? AND date=? AND status IN ('booked','completed') AND id<>?",
                             (doctor_id, day, exclude_id or ''))
        return {r["time"] for r in rows}

    def slot_states(self, doctor_id, day, exclude_id=None):
        """List of (time, is_free). Taken or past times are not free (shown grey)."""
        taken = self.taken(doctor_id, day, exclude_id)
        return [(t, t not in taken and not _is_past(day, t)) for t in self.schedules.all_times(doctor_id, day)]

    def free_times(self, doctor_id, day, exclude_id=None):
        return [t for t, free in self.slot_states(doctor_id, day, exclude_id) if free]

    def day_status(self, doctor_id, day, exclude_id=None):
        """None = no schedule, 'free' = has free slot, 'full' = everything taken."""
        times = self.schedules.all_times(doctor_id, day)
        if not any(not _is_past(day, t) for t in times):      # no schedule, or every time has already passed
            return None
        return "free" if self.free_times(doctor_id, day, exclude_id) else "full"

    def _validate(self, patient_id, doctor_id, day, time, exclude_id=None):
        if not patient_id:
            raise AppError("msg_pick_patient")
        if not (doctor_id and day and time):
            raise AppError("msg_pick_all")
        doc = self.doctors.get(doctor_id)
        if not doc or not doc["active"]:
            raise AppError("msg_doctor_inactive")
        if _is_past(day, time):
            raise AppError("msg_past")
        if time not in self.schedules.all_times(doctor_id, day):
            raise AppError("msg_pick_all")
        if time in self.taken(doctor_id, day, exclude_id):          # double-booking check
            raise AppError("msg_taken")
        if self.db.one("SELECT 1 FROM appointments WHERE patient_id=? AND date=? AND time=? AND status='booked' AND id<>?",
                       (patient_id, day, time, exclude_id or '')):
            raise AppError("msg_patient_busy")

    def book(self, patient_id, doctor_id, day, time, reason=""):
        self._validate(patient_id, doctor_id, day, time)
        aid = self.db.run("INSERT INTO appointments(patient_id,doctor_id,date,time,reason,created) VALUES(?,?,?,?,?,?)",
                          (patient_id, doctor_id, day, time, (reason or "").strip(),
                           datetime.now().strftime("%Y-%m-%d %H:%M")))
        self.db.run("UPDATE waiting_list SET status='booked', appointment_id=? "
                    "WHERE patient_id=? AND doctor_id=? AND date=? AND status='waiting'",
                    (aid, patient_id, doctor_id, day))
        self._note(patient_id, "n_booked", doctor_id, day, time, aid)
        return aid

    def update(self, aid, doctor_id, day, time, reason, status):
        """Admin edit of any detail of an appointment."""
        a = self.get(aid)
        if not a:
            raise AppError("msg_pick_all")
        if status == "booked" and (a["doctor_id"], a["date"], a["time"], a["status"]) != (doctor_id, day, time, "booked"):
            self._validate(a["patient_id"], doctor_id, day, time, exclude_id=aid)
        self.db.run("UPDATE appointments SET doctor_id=?,date=?,time=?,reason=?,status=? WHERE id=?",
                    (doctor_id, day, time, (reason or "").strip(), status, aid))
        old = (a["doctor_id"], a["date"], a["time"])
        if status == "cancelled" and a["status"] != "cancelled":
            self._note(a["patient_id"], "n_cancelled", *old, appointment_id=aid)
            self._freed(a["doctor_id"], a["date"])
        elif status == "completed" and a["status"] != "completed":
            self._note(a["patient_id"], "n_done", doctor_id, day, time, aid)
        elif status == "booked" and a["status"] != "booked":
            self._note(a["patient_id"], "n_booked", doctor_id, day, time, aid)
        elif status == "booked" and old != (doctor_id, day, time):
            od = self.doctors.get(a["doctor_id"])
            self._note(a["patient_id"], "n_changed", doctor_id, day, time, aid, old_doctor=od["name"] if od else "",
                       old_date=a["date"], old_time=a["time"])
            self._freed(a["doctor_id"], a["date"])

    def delete(self, aid):
        a = self.get(aid)
        # keep the waiting list rows and messages, only cut the link to the deleted appointment
        self.db.run("UPDATE waiting_list SET appointment_id=NULL WHERE appointment_id=?", (aid,))
        self.db.run("UPDATE notifications SET appointment_id=NULL WHERE appointment_id=?", (aid,))
        self.db.run("DELETE FROM appointments WHERE id=?", (aid,))
        if a and a["status"] == "booked":
            self._note(a["patient_id"], "n_deleted", a["doctor_id"], a["date"], a["time"])
            self._freed(a["doctor_id"], a["date"])

    def get(self, aid):
        return self.db.one("SELECT * FROM appointments WHERE id=?", (aid,))

    _BASE = ("SELECT a.*, p.name AS patient_name, p.ic, p.phone, d.name AS doctor_name, d.specialty, d.photo AS doctor_photo "
             "FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id ")

    def for_patient(self, patient_id, upcoming=True):
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        if upcoming:
            return self.db.query(self._BASE + "WHERE a.patient_id=? AND a.status='booked' AND (a.date||' '||a.time)>? "
                                 "ORDER BY a.date,a.time", (patient_id, now))
        return self.db.query(self._BASE + "WHERE a.patient_id=? AND NOT (a.status='booked' AND (a.date||' '||a.time)>?) "
                             "ORDER BY a.date DESC,a.time DESC", (patient_id, now))

    def search(self, scope="upcoming", text=""):
        """Admin list. scope: today / upcoming / all."""
        like = f"%{text.strip()}%"
        today = date.today().isoformat()
        where, args = "(p.name LIKE ? OR p.ic LIKE ? OR d.name LIKE ?)", [like, like, like]
        if scope == "today":
            where += " AND a.date=?"
            args.append(today)
        elif scope == "upcoming":
            where += " AND a.date>=? AND a.status='booked'"
            args.append(today)
        return self.db.query(self._BASE + "WHERE " + where + " ORDER BY a.date,a.time", args)

    def full(self, aid):
        return self.db.one(self._BASE + "WHERE a.id=?", (aid,))

    def stats(self):
        today = date.today().isoformat()
        q = lambda sql, a=(): self.db.one(sql, a)[0]
        return {"patients": q("SELECT COUNT(*) FROM patients"),
                "doctors": q("SELECT COUNT(*) FROM doctors WHERE active=1"),
                "today": q("SELECT COUNT(*) FROM appointments WHERE date=? AND status='booked'", (today,)),
                "upcoming": q("SELECT COUNT(*) FROM appointments WHERE date>=? AND status='booked'", (today,)),
                "waiting": q("SELECT COUNT(*) FROM waiting_list WHERE status='waiting' AND date>=?", (today,))}


class WaitingListManager:
    """Module 6 (Poh Cuang Xu): waiting list. Unique feature: suggest freed slot to first patient."""
    notes = None

    def __init__(self, db, booking):
        self.db, self.booking = db, booking

    def notify_free(self, doctor_id, day):
        """A time was freed: tell the first patient in the waiting line."""
        sug = self.suggestion(doctor_id, day)
        if sug and self.notes:
            d = self.booking.doctors.get(doctor_id)
            self.notes.add(sug[1]["patient_id"], "n_slot_free", doctor=d["name"], date=day, time=sug[0])

    def add(self, patient_id, doctor_id, day):
        if not patient_id:
            raise AppError("msg_pick_patient")
        if not (doctor_id and day):
            raise AppError("msg_pick_all")
        if self.db.one("SELECT 1 FROM waiting_list WHERE patient_id=? AND doctor_id=? AND date=? AND status='waiting'",
                       (patient_id, doctor_id, day)):
            raise AppError("msg_wait_dup")
        wid = self.db.run("INSERT INTO waiting_list(patient_id,doctor_id,date) VALUES(?,?,?)",
                          (patient_id, doctor_id, day))
        self.booking._note(patient_id, "n_wait_added", doctor_id, day, "")
        return wid

    def remove(self, wid):
        w = self.db.one("SELECT * FROM waiting_list WHERE id=? AND status='waiting'", (wid,))
        self.db.run("UPDATE waiting_list SET status='removed' WHERE id=?", (wid,))
        if w:
            self.booking._note(w["patient_id"], "n_wait_removed", w["doctor_id"], w["date"], "")

    _BASE = ("SELECT w.*, p.name AS patient_name, p.phone, d.name AS doctor_name, d.specialty, d.photo AS doctor_photo FROM waiting_list w "
             "JOIN patients p ON p.id=w.patient_id JOIN doctors d ON d.id=w.doctor_id WHERE w.status='waiting' ")

    def entries(self, patient_id=None):
        if patient_id:
            return self.db.query(self._BASE + "AND w.patient_id=? AND w.date>=? ORDER BY w.date",
                                 (patient_id, date.today().isoformat()))
        return self.db.query(self._BASE + "AND w.date>=? ORDER BY w.created, w.id", (date.today().isoformat(),))

    def next_in_line(self, doctor_id, day):
        return self.db.one(
            "SELECT w.*, p.name AS patient_name, p.phone FROM waiting_list w JOIN patients p ON p.id=w.patient_id "
            "WHERE w.doctor_id=? AND w.date=? AND w.status='waiting' ORDER BY w.created, w.id LIMIT 1",
            (doctor_id, day))

    def suggestion(self, doctor_id, day):
        """Returns (first free time, next waiting patient) or None."""
        free = self.booking.free_times(doctor_id, day)
        nxt = self.next_in_line(doctor_id, day)
        return (free[0], nxt) if free and nxt else None

    def slot_for_patient(self, entry):
        """A free time for this waiting entry, only if the patient is first in line."""
        nxt = self.next_in_line(entry["doctor_id"], entry["date"])
        free = self.booking.free_times(entry["doctor_id"], entry["date"])
        if nxt and nxt["id"] == entry["id"] and free:
            return free[0]
        return None

    def accept(self, doctor_id, day, time, waiting_row):
        return self.booking.book(waiting_row["patient_id"], doctor_id, day, time)


class AppointmentChangeManager:
    """Module 5 (Poh Cuang Xu): reschedule and cancel."""
    def __init__(self, db, booking):
        self.db, self.booking = db, booking

    def cancel(self, aid):
        a = self.booking.get(aid)
        self.db.run("UPDATE appointments SET status='cancelled' WHERE id=?", (aid,))
        if a and a["status"] == "booked":
            self.booking._note(a["patient_id"], "n_cancelled", a["doctor_id"], a["date"], a["time"], aid)
            self.booking._freed(a["doctor_id"], a["date"])
        return a

    def reschedule(self, aid, new_day, new_time, new_doctor=None):
        a = self.booking.get(aid)
        if not a or a["status"] != "booked":
            raise AppError("msg_pick_all")
        did = new_doctor or a["doctor_id"]
        if (did, new_day, new_time) == (a["doctor_id"], a["date"], a["time"]):
            return a
        self.booking._validate(a["patient_id"], did, new_day, new_time, exclude_id=aid)
        self.db.run("UPDATE appointments SET doctor_id=?, date=?, time=? WHERE id=?", (did, new_day, new_time, aid))
        od = self.booking.doctors.get(a["doctor_id"])
        self.booking._note(a["patient_id"], "n_changed", did, new_day, new_time, aid, old_doctor=od["name"] if od else "",
                           old_date=a["date"], old_time=a["time"])
        self.booking._freed(a["doctor_id"], a["date"])
        return a


SYMPTOMS = [   # (key, specialties that can help, best first)
    ("fever", ("General Practice",)),
    ("general", ("General Practice",)),
    ("chest", ("Cardiology", "General Practice")),
    ("breath", ("Respiratory Medicine", "General Practice")),
    ("child", ("Paediatrics",)),
    ("skin", ("Dermatology",)),
    ("bone", ("Orthopaedics",)),
    ("ent", ("ENT",)),
    ("eye", ("Ophthalmology",)),
    ("women", ("Obstetrics & Gynaecology",)),
    ("head", ("Neurology", "General Practice")),
    ("mind", ("Psychiatry",)),
    ("stomach", ("Gastroenterology", "General Practice")),
    ("tooth", ("Dentistry",)),
]


class SymptomGuide:
    """Patients do not pick a doctor first. They pick a symptom and a date, and the system
    shows the suitable doctors who are free on that date."""

    def __init__(self, doctors, schedules, booking):
        self.doctors, self.schedules, self.booking = doctors, schedules, booking

    @staticmethod
    def keys():
        return [k for k, _ in SYMPTOMS]

    @staticmethod
    def specialties(key):
        return dict(SYMPTOMS).get(key, ("General Practice",))

    def doctors_for(self, key):
        specs = self.specialties(key)
        rows = [d for d in self.doctors.all(active_only=True) if d["specialty"] in specs]
        return sorted(rows, key=lambda d: (specs.index(d["specialty"]), d["name"]))

    def day_status(self, key, day):
        """None = no suitable doctor works that day, 'free' = a free time exists, 'full' = all taken."""
        statuses = [self.booking.day_status(d["id"], day) for d in self.doctors_for(key)]
        statuses = [x for x in statuses if x]
        if not statuses:
            return None
        return "free" if "free" in statuses else "full"

    URGENT = ("chest", "breath")      # symptoms that may be an emergency

    @classmethod
    def is_urgent(cls, key):
        return key in cls.URGENT

    def earliest(self, key, days=30):
        """Unique feature: the soonest free time among ALL suitable doctors.
        Returns {"doctor", "date", "time"} or None."""
        today = date.today()
        for i in range(days):
            day = (today + timedelta(days=i)).isoformat()
            best = None
            for d in self.doctors_for(key):
                free = self.booking.free_times(d["id"], day)
                if free and (best is None or free[0] < best["time"]):
                    best = {"doctor": d, "date": day, "time": free[0]}
            if best:
                return best
        return None

    def options(self, key, day):
        """Suitable doctors working on this day with their time slots [(time, is_free)]."""
        out = []
        for d in self.doctors_for(key):
            states = self.booking.slot_states(d["id"], day)
            if states:
                out.append({"doctor": d, "slots": states, "free": sum(1 for _, f in states if f)})
        return out


class ProfilePhotoManager:
    """Profile pictures (needs Pillow). The picture is cropped to a square and saved in the app folder."""

    def __init__(self, db, folder):
        self.db, self.folder = db, folder
        os.makedirs(folder, exist_ok=True)

    @staticmethod
    def load(src_path):
        """Open a picture file (upright, RGB). Used before the user rotates and confirms it."""
        from PIL import Image, ImageOps
        try:
            if os.path.splitext(src_path)[1].lower() not in PHOTO_TYPES or os.path.getsize(src_path) > MAX_PHOTO_BYTES:
                raise ValueError("type or size")
            return ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
        except Exception:
            raise AppError("msg_photo_bad")

    def set_photo(self, user_id, src_path):
        return self.set_photo_image(user_id, self.load(src_path))

    def set_photo_image(self, user_id, img):
        """Save a PIL picture (from a file or the camera, already rotated) as the profile picture."""
        from PIL import Image, ImageOps
        img = ImageOps.fit(img.convert("RGB"), (256, 256), method=Image.LANCZOS)
        path = os.path.join(self.folder, f"user_{user_id}.png")
        img.save(path)
        self.db.run("UPDATE users SET photo=? WHERE id=?", (stored_path(path), user_id))
        return path

    @staticmethod
    def _file(photo):
        """Full path of a picture. The database keeps a path inside the app folder, or a full path."""
        return picture_path(photo)

    def remove_photo(self, user_id):
        """Only a picture the user saved in the photos folder is deleted (never the sample pictures in assets).
        'none' (not empty) so the sample picture is not put back when the app starts again."""
        row = self.db.one("SELECT photo FROM users WHERE id=?", (user_id,))
        if row:
            _remove_own_picture(row["photo"])
        self.db.run("UPDATE users SET photo='none' WHERE id=?", (user_id,))

    def for_user(self, user_id):
        row = self.db.one("SELECT photo FROM users WHERE id=?", (user_id,))
        return self._file(row["photo"]) if row else None

    def for_patient(self, patient_id):
        row = self.db.one("SELECT photo FROM users WHERE patient_id=?", (patient_id,))
        return self._file(row["photo"]) if row else None

    def set_demo_photos(self):
        """Sample patients get the pictures in assets/patients (named after the username)."""
        for u in self.db.query("SELECT id,username,photo FROM users WHERE role='patient'"):
            if not u["photo"]:
                rel = "assets/patients/" + u["username"] + ".png"
                if picture_path(rel):
                    self.db.run("UPDATE users SET photo=? WHERE id=?", (rel, u["id"]))


DEMO_DOCTORS = [   # name, specialty, phone, working days (0=Mon), hours
    ("Dr. Aisyah Rahman", "General Practice", "0123456789", (0, 1, 2, 3, 4, 5), "A"),
    ("Dr. Hafiz Ismail", "General Practice", "0123450011", (0, 1, 2, 3, 4), "B"),
    ("Dr. Tan Wei Ming", "Cardiology", "0127654321", (0, 2, 4), "A"),
    ("Dr. Rajesh Kumar", "Cardiology", "0127650022", (1, 3, 5), "A"),
    ("Dr. Kavitha Nair", "Paediatrics", "0111234567", (0, 1, 2, 3, 4), "A"),
    ("Dr. Chong Siew Lan", "Paediatrics", "0111230033", (1, 3, 5), "B"),
    ("Dr. Lim Mei Ling", "Dermatology", "0139876543", (0, 1, 2, 3, 4), "A"),
    ("Dr. Farah Zainal", "Dermatology", "0139870044", (2, 4, 5), "B"),
    ("Dr. Ahmad Faizal", "Orthopaedics", "0125551234", (0, 1, 3, 4), "A"),
    ("Dr. Wong Kok Seng", "Orthopaedics", "0125550055", (2, 5), "B"),
    ("Dr. Priya Menon", "ENT", "0124447788", (0, 1, 2, 3, 4), "A"),
    ("Dr. Lee Jia Hui", "Ophthalmology", "0123334455", (0, 2, 4), "B"),
    ("Dr. Nurul Huda", "Obstetrics & Gynaecology", "0122223344", (0, 1, 2, 3, 4), "A"),
    ("Dr. Grace Teo", "Obstetrics & Gynaecology", "0122220066", (1, 3, 5), "A"),
    ("Dr. Vincent Ong", "Neurology", "0126667788", (1, 3), "A"),
    ("Dr. Sarah Abdullah", "Psychiatry", "0121112233", (0, 2, 4), "B"),
    ("Dr. Mohan Raj", "Gastroenterology", "0128889900", (0, 1, 3, 4), "A"),
    ("Dr. Amirul Hakim", "Dentistry", "0129990077", (0, 1, 2, 3, 4, 5), "A"),
    ("Dr. Chan Pui Yee", "Dentistry", "0129990088", (1, 3, 5), "B"),
    ("Dr. Zulkifli Hassan", "Respiratory Medicine", "0120001122", (0, 2, 3), "A"),
]
HOURS = {"A": (("09:00", "12:00", 30), ("14:00", "17:00", 30)), "B": (("10:00", "13:00", 20), ("15:00", "18:00", 30))}

SAMPLE_PASSWORD = "Patient@123"
SAMPLE_PATIENTS = [   # username, name, IC, phone, gender   (IC gives the birthday: 55 = 1955, 02 = 2002)
    ("ali_hassan", "Ali Hassan", "900101-07-1235", "012-3456781", "male"),
    ("siti_nur", "Siti Nur Aminah", "950202-08-1112", "013-4567892", "female"),
    ("tan_ah_kow", "Tan Ah Kow", "550615-07-5031", "016-7788990", "male"),
    ("mei_ling", "Chong Mei Ling", "020829-07-0344", "011-23456789", "female"),
    ("kumar_s", "Kumar Selvam", "780310-14-5567", "017-3344556", "male"),
    ("nurul_a", "Nurul Ain", "030112-10-0888", "014-5566778", "female"),
    ("jason_lee", "Jason Lee", "100420-07-0123", "012-9988776", "male"),
    ("grandma_lim", "Lim Siew Fong", "480909-05-5214", "019-6677889", "female"),
]


class HospitalSystem:
    """Puts all modules together. The GUI only talks to this class."""
    def __init__(self, db, data_dir="."):
        self.db = db
        self.patients = PatientManager(db)
        self.auth = AuthManager(db, self.patients)
        self.doctors = DoctorManager(db, os.path.join(data_dir, "photos"))
        self.schedules = ScheduleManager(db)
        self.booking = AppointmentBooking(db, self.schedules, self.doctors)
        self.waiting = WaitingListManager(db, self.booking)
        self.changes = AppointmentChangeManager(db, self.booking)
        self.guide = SymptomGuide(self.doctors, self.schedules, self.booking)
        self.photos = ProfilePhotoManager(db, os.path.join(data_dir, "photos"))
        self.notes = NotificationManager(db)
        for m in (self.auth, self.booking, self.waiting):
            m.notes = self.notes
        self.booking.after_free = self.waiting.notify_free

    # ------------------------------------------------------------ sample data (for testing)
    def load_demo_data(self):
        """Sample doctors (many types), working hours for 45 days, and sample patient accounts."""
        have = {d["name"] for d in self.doctors.all()}
        for n, (name, spec, phone, days, hours) in enumerate(DEMO_DOCTORS):
            if name not in have:
                self.doctors.add(name, spec, phone, 1, f"MBBS, Master of Medicine ({spec})", f"MMC {61000 + n * 137}")
        self.doctors.set_demo_photos()
        self._fill_schedules()
        self._sample_patients()
        self.photos.set_demo_photos()

    def _fill_schedules(self):
        today = date.today()
        pattern = {d[0]: d for d in DEMO_DOCTORS}
        existing = {(r["doctor_id"], r["date"]) for r in self.db.query("SELECT doctor_id,date FROM schedules WHERE date>=?", (today.isoformat(),))}
        rows = []
        for d in self.doctors.all(active_only=True):
            _, _, _, days, hours = pattern.get(d["name"], (None, None, None, (0, 1, 2, 3, 4, 5), "A"))
            for i in range(0, 46):
                day = today + timedelta(days=i)
                if day.weekday() not in days or (d["id"], day.isoformat()) in existing:
                    continue
                for start, end, slot in HOURS[hours]:
                    rows.append((d["id"], day.isoformat(), start, end, slot))
        if rows:
            self.db.conn.executemany("INSERT INTO schedules(doctor_id,date,start,end,slot_min) VALUES(?,?,?,?,?)", rows)
            self.db.conn.commit()

    def _sample_patients(self):
        if self.db.one("SELECT 1 FROM users WHERE username=?", (SAMPLE_PATIENTS[0][0],)):
            return
        ids = []
        for user, name, ic, phone, gender in SAMPLE_PATIENTS:
            try:
                u = self.auth.register(ic, name, phone, dob_from_ic(ic), gender, user, SAMPLE_PASSWORD, SAMPLE_PASSWORD,
                                       emergency="0192223333")
                ids.append(u["patient_id"])
            except AppError:
                pass
        # one patient made by the admin, with no login yet (to test "register with the same IC and name")
        try:
            self.patients.add("850505-01-5001", "Walk In Patient", "012-5550101", "1985-05-05", "male", "0192224444")
        except AppError:
            pass
        # some sample bookings, one full day and one waiting-list entry for testing
        try:
            gp = [d for d in self.doctors.all() if d["name"] == "Dr. Aisyah Rahman"][0]["id"]
            days = [x for x in self.schedules.dates(gp) if x > date.today().isoformat()][:3]
            for k, pid in enumerate(ids[:4]):
                free = self.booking.free_times(gp, days[0])
                self.booking.book(pid, gp, days[0], free[0], "Sample booking")
            for t in self.booking.free_times(gp, days[1]):          # day 2 is completely full
                self.booking.book(ids[4], gp, days[1], t, "Sample (full day)")
            self.waiting.add(ids[5], gp, days[1])
        except (AppError, IndexError):
            pass
        self.db.run("DELETE FROM notifications")        # sample data should not fill the bell
