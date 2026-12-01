"""Hospital Appointment System, phone web app version (Python + Flask).

Run:    python web.py            then open  http://<PC-IP>:5000  on the phone (same Wi-Fi)
Admin login:    admin / admin123
Test patients:  ali_hassan, siti_nur, ...   password  Patient@123

It reuses services.py, database.py and i18n.py from the desktop version. Only the screens are new.
"""
import calendar
import io
import os
import re
import secrets
from datetime import date, datetime, timedelta

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)
from markupsafe import Markup
from PIL import Image, ImageOps

from database import Database
from i18n import LANGS, MONTHS, WEEKDAYS, Translator
from services import (AppError, DEMO_DOCTORS, GENDERS, HospitalSystem, MAX_PHOTO_BYTES, PHOTO_TYPES, SymptomGuide, dob_from_ic, password_rules,
                      picture_path)

HERE = os.path.dirname(os.path.abspath(__file__))
SPECIALTIES = ["General Practice", "Cardiology", "Paediatrics", "Dermatology", "Orthopaedics", "ENT", "Ophthalmology",
               "Obstetrics & Gynaecology", "Neurology", "Psychiatry", "Gastroenterology", "Dentistry", "Respiratory Medicine"]
TIMES = [f"{h:02d}:{m:02d}" for h in range(6, 23) for m in (0, 30)]
SYM_ICON = {"fever": "🤒", "general": "🩺", "chest": "❤️", "breath": "🫁", "child": "👶", "skin": "🧴", "bone": "🦴",
            "ent": "👂", "eye": "👁️", "women": "🤰", "head": "🧠", "mind": "😴", "stomach": "🍽️", "tooth": "🦷"}
STATUS_COLOR = {"booked": "primary", "completed": "green", "cancelled": "red", "waiting": "accent"}


def fmt_ic(text):
    d = re.sub(r"\D", "", text or "")
    return f"{d[:6]}-{d[6:8]}-{d[8:]}" if len(d) > 8 else (f"{d[:6]}-{d[6:]}" if len(d) > 6 else d)


def fmt_phone(text):
    d = re.sub(r"\D", "", text or "")
    return f"{d[:3]}-{d[3:]}" if len(d) > 3 else d


def create_app(db_path=None, demo=True):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.path.join(HERE, "hospital.db")
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    key_file = os.path.join(os.path.dirname(os.path.abspath(app.config["DB_PATH"])), ".web_secret")
    if os.path.exists(key_file):
        app.secret_key = open(key_file).read().strip()
    else:
        app.secret_key = secrets.token_hex(24)
        try:
            with open(key_file, "w") as f:
                f.write(app.secret_key)
        except OSError:
            pass
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True, PERMANENT_SESSION_LIFETIME=timedelta(days=7))

    if demo:                                                     # sample doctors, schedules and patients
        boot = Database(app.config["DB_PATH"])
        HospitalSystem(boot, HERE).load_demo_data()
        boot.conn.close()

    # ------------------------------------------------------------------ per request
    @app.before_request
    def setup():
        g.db = Database(app.config["DB_PATH"])
        g.sys = HospitalSystem(g.db, HERE)
        lang = session.get("lang", "en")
        g.tr = Translator(lang if lang in LANGS else "en")
        g.user = None
        uid = session.get("uid")
        if uid:
            row = g.db.one("SELECT * FROM users WHERE id=?", (uid,))
            if row:
                g.user = dict(row)
            else:
                session.pop("uid", None)
        if request.method == "POST":
            if not secrets.compare_digest(request.form.get("csrf", ""), session.get("csrf", "x")):
                abort(400)

    @app.teardown_request
    def close_db(_):
        db = g.pop("db", None)
        if db:
            db.conn.close()

    @app.after_request
    def headers(resp):
        if request.endpoint not in ("static", "service_worker"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return Markup(f'<input type="hidden" name="csrf" value="{session["csrf"]}">')

    def eff_status(a):
        st = a["status"]
        if st == "booked" and f"{a['date']} {a['time']}" <= datetime.now().strftime("%Y-%m-%d %H:%M"):
            st = "completed"
        return st

    def user_photo(uid):
        row = g.db.one("SELECT photo FROM users WHERE id=?", (uid,)) if uid else None
        return url_for("photo_user", uid=uid) if row and picture_path(row["photo"]) else None

    def patient_photo(pid):
        row = g.db.one("SELECT id,photo FROM users WHERE patient_id=?", (pid,)) if pid else None
        return url_for("photo_user", uid=row["id"]) if row and picture_path(row["photo"]) else None

    def doctor_photo(photo, did):
        return url_for("photo_doctor", did=did) if picture_path(photo) else None

    def note_text(n):
        try:
            return g.tr.t(n["key"], **n["params"])
        except (KeyError, IndexError):
            return g.tr.t(n["key"])

    @app.context_processor
    def inject():
        unread = 0
        if g.user and g.user["role"] == "patient" and g.user["patient_id"]:
            unread = g.sys.notes.unread(g.user["patient_id"])
        return dict(t=g.tr.t, spec=g.tr.spec, lang=g.tr.lang, LANGS=LANGS, user=g.user, csrf=csrf, unread=unread,
                    eff_status=eff_status, fmt_ic=fmt_ic, fmt_phone=fmt_phone, user_photo=user_photo,
                    patient_photo=patient_photo, doctor_photo=doctor_photo, SYM_ICON=SYM_ICON, STATUS_COLOR=STATUS_COLOR,
                    weekday=lambda iso: WEEKDAYS[g.tr.lang][date.fromisoformat(iso).weekday()],
                    initial=lambda name: next((p[0].upper() for p in (name or "").replace(".", " ").split()
                                               if p and p.lower() != "dr"), "?"),
                    note_text=note_text, today=date.today().isoformat())

    # ------------------------------------------------------------------ helpers
    def say(key, kind="ok", **kw):
        flash((kind, g.tr.t(key, **kw)))

    def attempt(fn):
        """Run fn; show the translated message when the rules say no. Returns True when it worked."""
        try:
            fn()
            return True
        except AppError as e:
            say(e.key, "err", **e.kw)
            return False

    def need(role):
        if not g.user or g.user["role"] != role:
            return redirect(url_for("welcome"))
        return None

    def safe_next(target, default):
        """Only go to a page of this app (never to another website)."""
        return target if target and target.startswith("/") and not target.startswith("//") else default

    def back_to(default, **kw):
        return redirect(safe_next(request.form.get("next"), url_for(default, **kw)))

    def save_upload(file, saver):
        """Open an uploaded picture (any phone format) and hand the PIL image to saver."""
        if not file or not file.filename:
            return False
        data = file.stream.read(MAX_PHOTO_BYTES + 1)
        if os.path.splitext(file.filename)[1].lower() not in PHOTO_TYPES or len(data) > MAX_PHOTO_BYTES:
            say("msg_photo_bad", "err")                  # only JPG, JPEG or PNG, at most 2 MB
            return False
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        except Exception:
            say("msg_photo_bad", "err")
            return False
        saver(img)
        return True

    def month_grid(year, month, status_fn, any_future=False):
        """Weeks of day cells. status_fn(iso) -> None / 'free' / 'full'. Past days and days without a doctor are off."""
        today = date.today().isoformat()
        weeks = []
        for week in calendar.Calendar(0).monthdatescalendar(year, month):
            row = []
            for d in week:
                iso = d.isoformat()
                inside = d.month == month
                st = status_fn(iso) if inside and iso >= today else None
                row.append(dict(iso=iso, day=d.day, inside=inside, status=st, on=bool(st) or (any_future and inside and iso >= today),
                                today=iso == today))
            weeks.append(row)
        prev = date(year, month, 1) - timedelta(days=1)
        nxt = date(year, month, 28) + timedelta(days=5)
        return dict(weeks=weeks, title=f"{MONTHS[g.tr.lang][month - 1]} {year}", weekdays=WEEKDAYS[g.tr.lang],
                    prev=f"{prev.year}-{prev.month:02d}", next=f"{nxt.year}-{nxt.month:02d}",
                    can_prev=(year, month) > (date.today().year, date.today().month))

    def pick_month(selected=None):
        m = request.args.get("m", "")
        if re.fullmatch(r"\d{4}-\d{2}", m) and 1 <= int(m[5:]) <= 12:
            return int(m[:4]), int(m[5:])
        base = date.fromisoformat(selected) if selected else date.today()
        return base.year, base.month

    def valid_day(s):
        try:
            return date.fromisoformat(s or "").isoformat()
        except ValueError:
            return None

    app.jinja_env.globals["month_grid"] = month_grid

    # ------------------------------------------------------------------ pwa + pictures
    @app.route("/offline")
    def offline():
        return render_template("offline.html", title=g.tr.t("app_title"))

    @app.route("/sw.js")
    def service_worker():
        resp = send_from_directory(os.path.join(HERE, "static"), "sw.js", mimetype="application/javascript")
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.route("/manifest.webmanifest")
    def manifest():
        return send_from_directory(os.path.join(HERE, "static"), "manifest.json", mimetype="application/manifest+json")

    @app.route("/photo/user/<uid>")
    def photo_user(uid):
        if not g.user:
            abort(403)
        row = g.db.one("SELECT photo FROM users WHERE id=?", (uid,))
        path = picture_path(row["photo"]) if row else None
        if not path:
            abort(404)
        return send_file(path, max_age=60)

    @app.route("/photo/doctor/<did>")
    def photo_doctor(did):
        row = g.db.one("SELECT photo FROM doctors WHERE id=?", (did,))
        path = picture_path(row["photo"]) if row else None
        if not path:
            abort(404)
        return send_file(path, max_age=60)

    @app.route("/lang/<code>")
    def set_lang(code):
        if code in LANGS:
            session["lang"] = code
        return redirect(safe_next(request.args.get("next"), url_for("welcome")))

    # ------------------------------------------------------------------ welcome, login, register
    @app.route("/")
    def welcome():
        if g.user:
            return redirect(url_for("home" if g.user["role"] == "patient" else "admin_dash"))
        return render_template("welcome.html", title=g.tr.t("app_title"))

    def login_page(role):
        if request.method == "POST":
            try:
                u = g.sys.auth.login(request.form.get("username"), request.form.get("password"), role)
            except AppError as e:
                say(e.key, "err", **e.kw)
            else:
                session.clear()
                session["uid"] = u["id"]
                session["lang"] = g.tr.lang
                session.permanent = True
                return redirect(url_for("home" if role == "patient" else "admin_dash"))
        return render_template("login.html", role=role, title=g.tr.t("patient_login" if role == "patient" else "admin_login"))

    @app.route("/login/patient", methods=["GET", "POST"])
    def login_patient():
        return login_page("patient")

    @app.route("/login/admin", methods=["GET", "POST"])
    def login_admin():
        return login_page("admin")

    @app.route("/logout", methods=["POST"])
    def logout():
        lang = g.tr.lang
        session.clear()
        session["lang"] = lang
        return redirect(url_for("welcome"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(url_for("welcome"))
        reg = session.get("reg") or {}
        step = int(request.args.get("step", reg.get("step", 1)) or 1)
        step = min(max(step, 1), 4)
        if request.method == "POST":
            f = request.form
            go = f.get("go", "next")
            step = int(f.get("step", 1))
            if go == "back":
                reg["step"] = max(1, step - 1)
                session["reg"] = reg
                return redirect(url_for("register"))
            ok = True
            if step == 1:
                reg.update(name=f.get("name", "").strip(), ic=re.sub(r"[\s-]", "", f.get("ic", "")))
                ok = attempt(lambda: (g.sys.patients.check_fields(name=reg["name"], ic=reg["ic"]),
                                      g.sys.auth.check_ic_available(reg["ic"], reg["name"])))
            elif step == 2:
                reg.update(phone=re.sub(r"[\s-]", "", f.get("phone", "")), emerg=re.sub(r"[\s-]", "", f.get("emerg", "")),
                           gender=f.get("gender") if f.get("gender") in GENDERS else "male")
                reg["dob"] = dob_from_ic(reg.get("ic", "")) or ""
                ok = attempt(lambda: g.sys.patients.check_fields(phone=reg["phone"], dob=reg["dob"], emergency=reg["emerg"]))
            elif step == 3:
                reg.update(user=f.get("user", "").strip(), pw=f.get("pw", ""), pw2=f.get("pw2", ""))
                ok = attempt(lambda: g.sys.auth.check_account(reg["user"], reg["pw"], reg["pw2"]))
            else:
                try:
                    u = g.sys.auth.register(reg.get("ic"), reg.get("name"), reg.get("phone"), reg.get("dob"), reg.get("gender", "male"),
                                            reg.get("user"), reg.get("pw"), reg.get("pw2"), reg.get("emerg", ""))
                except AppError as e:
                    say(e.key, "err", **e.kw)
                    return redirect(url_for("register"))
                save_upload(request.files.get("photo"), lambda img: g.sys.photos.set_photo_image(u["id"], img))
                lang = g.tr.lang
                session.clear()
                session["uid"] = u["id"]
                session["lang"] = lang
                session.permanent = True
                say("msg_registered")
                return redirect(url_for("home"))
            if ok:
                reg["step"] = step + 1
            else:
                reg["step"] = step
            session["reg"] = reg
            return redirect(url_for("register"))
        reg["step"] = step
        session["reg"] = reg
        return render_template("register.html", step=step, reg=reg, dob=dob_from_ic(reg.get("ic", "")), title=g.tr.t("register"))

    # ------------------------------------------------------------------ notifications (bell)
    @app.route("/notifications", methods=["GET", "POST"])
    def notifications():
        if not g.user or g.user["role"] != "patient":
            return redirect(url_for("welcome"))
        pid = g.user["patient_id"]
        if request.method == "POST":
            g.sys.notes.clear(pid)
            return redirect(url_for("notifications"))
        rows = g.sys.notes.for_patient(pid)
        fresh = {r["id"] for r in rows if not r["seen"]}
        g.sys.notes.mark_read(pid)
        return render_template("notifications.html", rows=rows, fresh=fresh, title=g.tr.t("notif_title"))

    # ------------------------------------------------------------------ patient pages
    @app.route("/home")
    def home():
        if (r := need("patient")):
            return r
        pid = g.user["patient_id"]
        p = g.sys.patients.get(pid)
        nxt = g.sys.booking.for_patient(pid)
        waits = [(w, g.sys.waiting.slot_for_patient(w)) for w in g.sys.waiting.entries(pid)]
        return render_template("home.html", p=p, nxt=nxt[0] if nxt else None, waits=waits, title=g.tr.t("nav_home"))

    @app.route("/book")
    def book():
        if (r := need("patient")):
            return r
        guide = g.sys.guide
        sym = request.args.get("sym")
        if sym not in guide.keys():
            return render_template("book_sym.html", keys=guide.keys(), title=g.tr.t("nav_book"))
        day = valid_day(request.args.get("date"))
        if day and day < date.today().isoformat():
            day = None
        year, month = pick_month(day)
        cal = month_grid(year, month, lambda iso: guide.day_status(sym, iso))
        opts = guide.options(sym, day) if day else []
        did = request.args.get("did", type=str)
        time = request.args.get("time")
        pick = None
        if day and did and time and any(o["doctor"]["id"] == did and (time, True) in o["slots"] for o in opts):
            pick = dict(doctor=g.sys.doctors.get(did), time=time)
        return render_template("book.html", sym=sym, specs=guide.specialties(sym), urgent=guide.is_urgent(sym),
                               earliest=guide.earliest(sym), cal=cal, day=day, opts=opts, pick=pick, month=f"{year}-{month:02d}",
                               title=g.tr.t("nav_book"))

    @app.route("/book/confirm", methods=["POST"])
    def book_confirm():
        if (r := need("patient")):
            return r
        f = request.form
        did, day, time = f.get("did", type=str), f.get("date"), f.get("time")
        if attempt(lambda: g.sys.booking.book(g.user["patient_id"], did, day, time, f.get("reason", ""))):
            d = g.sys.doctors.get(did)
            say("msg_booked", doctor=d["name"], date=day, time=time)
            return redirect(url_for("appts"))
        return redirect(url_for("book", sym=f.get("sym"), date=day, did=did, time=time))

    @app.route("/book/wait", methods=["POST"])
    def book_wait():
        if (r := need("patient")):
            return r
        f = request.form
        if attempt(lambda: g.sys.waiting.add(g.user["patient_id"], f.get("did", type=str), f.get("date"))):
            say("msg_wait_added")
        return redirect(url_for("book", sym=f.get("sym"), date=f.get("date")))

    @app.route("/appts")
    def appts():
        if (r := need("patient")):
            return r
        pid = g.user["patient_id"]
        tab = "history" if request.args.get("tab") == "history" else "upcoming"
        rows = g.sys.booking.for_patient(pid, upcoming=tab == "upcoming")
        waits = [(w, g.sys.waiting.slot_for_patient(w)) for w in g.sys.waiting.entries(pid)] if tab == "upcoming" else []
        return render_template("appts.html", tab=tab, rows=rows, waits=waits, title=g.tr.t("nav_appts"))

    @app.route("/appts/<aid>")
    def appt_detail(aid):
        if (r := need("patient")):
            return r
        a = g.sys.booking.full(aid)
        if not a or a["patient_id"] != g.user["patient_id"]:
            abort(404)
        return render_template("appt_detail.html", a=a, title=g.tr.t("details"))

    @app.route("/appts/<aid>/change")
    def appt_change(aid):
        if (r := need("patient")):
            return r
        a = g.sys.booking.full(aid)
        if not a or a["patient_id"] != g.user["patient_id"] or a["status"] != "booked":
            abort(404)
        day = valid_day(request.args.get("date"))
        year, month = pick_month(day or a["date"])
        cal = month_grid(year, month, lambda iso: g.sys.booking.day_status(a["doctor_id"], iso, exclude_id=aid))
        slots = g.sys.booking.slot_states(a["doctor_id"], day, exclude_id=aid) if day else []
        return render_template("appt_change.html", a=a, cal=cal, day=day, slots=slots, month=f"{year}-{month:02d}",
                               title=g.tr.t("reschedule"))

    @app.route("/appts/<aid>/change", methods=["POST"])
    def appt_change_save(aid):
        if (r := need("patient")):
            return r
        a = g.sys.booking.get(aid)
        if not a or a["patient_id"] != g.user["patient_id"]:
            abort(404)
        f = request.form
        if attempt(lambda: g.sys.changes.reschedule(aid, f.get("date"), f.get("time"))):
            say("msg_resched", date=f.get("date"), time=f.get("time"))
            return redirect(url_for("appt_detail", aid=aid))
        return redirect(url_for("appt_change", aid=aid, date=f.get("date")))

    @app.route("/appts/<aid>/cancel", methods=["POST"])
    def appt_cancel(aid):
        if (r := need("patient")):
            return r
        a = g.sys.booking.get(aid)
        if not a or a["patient_id"] != g.user["patient_id"] or a["status"] != "booked":
            abort(404)
        g.sys.changes.cancel(aid)
        say("msg_cancelled")
        return redirect(url_for("appts"))

    @app.route("/waiting/<wid>/take", methods=["POST"])
    def wait_take(wid):
        if (r := need("patient")):
            return r
        w = next((x for x in g.sys.waiting.entries(g.user["patient_id"]) if x["id"] == wid), None)
        if not w:
            abort(404)
        slot = g.sys.waiting.slot_for_patient(w)
        if slot and attempt(lambda: g.sys.waiting.accept(w["doctor_id"], w["date"], slot, w)):
            say("msg_booked", doctor=w["doctor_name"], date=w["date"], time=slot)
        return back_to("appts")

    @app.route("/waiting/<wid>/leave", methods=["POST"])
    def wait_leave(wid):
        if (r := need("patient")):
            return r
        w = next((x for x in g.sys.waiting.entries(g.user["patient_id"]) if x["id"] == wid), None)
        if not w:
            abort(404)
        g.sys.waiting.remove(wid)
        return back_to("appts")

    @app.route("/profile", methods=["GET", "POST"])
    def profile():
        if (r := need("patient")):
            return r
        p = g.sys.patients.get(g.user["patient_id"])
        if request.method == "POST":
            f = request.form
            if attempt(lambda: g.sys.patients.update(p["id"], p["ic"], f.get("name"), f.get("phone"), p["dob"], p["gender"],
                                                     f.get("emerg", ""))):
                say("msg_saved")
            return redirect(url_for("profile"))
        return render_template("profile.html", p=p, title=g.tr.t("nav_profile"))

    @app.route("/account/password", methods=["POST"])
    def change_password():
        if not g.user:
            return redirect(url_for("welcome"))
        f = request.form
        if attempt(lambda: g.sys.auth.change_password(g.user["id"], f.get("op"), f.get("np"), f.get("np2"))):
            say("msg_pass_changed")
        return redirect(url_for("profile" if g.user["role"] == "patient" else "admin_settings"))

    @app.route("/account/username", methods=["POST"])
    def change_username():
        if (r := need("admin")):
            return r
        f = request.form
        if attempt(lambda: g.sys.auth.change_username(g.user["id"], f.get("nu"), f.get("nup"))):
            say("msg_saved")
        return redirect(url_for("admin_settings"))

    @app.route("/account/photo", methods=["POST"])
    def account_photo():
        if not g.user:
            return redirect(url_for("welcome"))
        if request.form.get("remove"):
            g.sys.photos.remove_photo(g.user["id"])
            say("msg_saved")
        elif save_upload(request.files.get("photo"), lambda img: g.sys.photos.set_photo_image(g.user["id"], img)):
            say("msg_photo_ok")
        return redirect(url_for("profile" if g.user["role"] == "patient" else "admin_settings"))

    # ------------------------------------------------------------------ admin pages
    @app.route("/admin")
    def admin_dash():
        if (r := need("admin")):
            return r
        return render_template("admin_dash.html", st=g.sys.booking.stats(), rows=g.sys.booking.search("today"),
                               title=g.tr.t("nav_dash"))

    @app.route("/admin/appts")
    def admin_appts():
        if (r := need("admin")):
            return r
        scope = request.args.get("scope") if request.args.get("scope") in ("today", "upcoming", "all") else "upcoming"
        q = request.args.get("q", "")
        rows = g.sys.booking.search(scope, q)
        return render_template("admin_appts.html", scope=scope, q=q, rows=rows[:80], title=g.tr.t("nav_appts"))

    def appt_form(aid=None):
        s = g.sys
        a = s.booking.full(aid) if aid else None
        if aid and not a:
            abort(404)
        f = request.values
        pid = f.get("patient", type=str) or (a["patient_id"] if a else None)
        did = f.get("doctor", type=str) or (a["doctor_id"] if a else None)
        day = valid_day(f.get("date")) or (a["date"] if a and "doctor" not in f else None)
        time = f.get("time") or (a["time"] if a and "doctor" not in f else None)
        reason = f.get("reason") if "reason" in f else (a["reason"] if a else "")
        status = f.get("status") or (a["status"] if a else "booked")
        slots = s.booking.slot_states(did, day, exclude_id=aid) if did and day else []
        docs = list(s.doctors.all(active_only=True))
        if a and a["doctor_id"] not in [d["id"] for d in docs]:
            docs.append(s.doctors.get(a["doctor_id"]))
        return dict(a=a, patients=s.patients.search(""), doctors=docs, pid=pid, did=did, day=day, time=time, reason=reason,
                    status=status, slots=slots)

    @app.route("/admin/appts/new", methods=["GET", "POST"])
    @app.route("/admin/appts/<aid>", methods=["GET", "POST"])
    def admin_appt(aid=None):
        if (r := need("admin")):
            return r
        if request.method == "POST" and request.form.get("do") == "save":
            f = request.form
            v = appt_form(aid)
            if aid:
                ok = attempt(lambda: g.sys.booking.update(aid, v["did"], v["day"], v["time"], v["reason"], v["status"]))
            else:
                ok = attempt(lambda: g.sys.booking.book(v["pid"], v["did"], v["day"], v["time"], v["reason"]))
            if ok:
                say("msg_saved")
                return redirect(url_for("admin_appts"))
            return render_template("admin_appt_form.html", **v, title=g.tr.t("edit_appt" if aid else "new_appt"))
        v = appt_form(aid)
        return render_template("admin_appt_form.html", **v, title=g.tr.t("edit_appt" if aid else "new_appt"))

    @app.route("/admin/appts/<aid>/<action>", methods=["POST"])
    def admin_appt_action(aid, action):
        if (r := need("admin")):
            return r
        a = g.sys.booking.get(aid)
        if not a:
            abort(404)
        if action == "done":
            g.sys.booking.update(aid, a["doctor_id"], a["date"], a["time"], a["reason"], "completed")
        elif action == "cancel":
            g.sys.changes.cancel(aid)
        elif action == "delete":
            g.sys.booking.delete(aid)
        else:
            abort(404)
        say("msg_saved" if action != "delete" else "msg_deleted")
        return redirect(url_for("admin_appts"))

    @app.route("/admin/patients")
    def admin_patients():
        if (r := need("admin")):
            return r
        q = request.args.get("q", "")
        return render_template("admin_patients.html", q=q, rows=g.sys.patients.search(q)[:100], title=g.tr.t("nav_patients"))

    @app.route("/admin/patients/new", methods=["GET", "POST"])
    @app.route("/admin/patients/<pid>", methods=["GET", "POST"])
    def admin_patient(pid=None):
        if (r := need("admin")):
            return r
        p = g.sys.patients.get(pid) if pid else None
        if pid and not p:
            abort(404)
        if request.method == "POST":
            f = request.form
            if pid:
                ok = attempt(lambda: g.sys.patients.update(pid, f.get("ic"), f.get("name"), f.get("phone"), f.get("dob"),
                                                           f.get("gender", "male"), f.get("emerg", "")))
            else:
                ok = attempt(lambda: g.sys.patients.add(f.get("ic"), f.get("name"), f.get("phone"), f.get("dob"),
                                                        f.get("gender", "male"), f.get("emerg", "")))
            if ok:
                say("msg_saved")
                return redirect(url_for("admin_patients"))
            p = dict(id=pid, ic=f.get("ic"), name=f.get("name"), phone=f.get("phone"), dob=f.get("dob"),
                     gender=f.get("gender"), emergency=f.get("emerg"))
        acc = g.sys.auth.account_of(pid) if pid else None
        hist = g.db.query("SELECT a.*, d.name AS doctor_name FROM appointments a JOIN doctors d ON d.id=a.doctor_id "
                          "WHERE a.patient_id=? ORDER BY a.date DESC, a.time DESC LIMIT 8", (pid,)) if pid else []
        return render_template("admin_patient.html", p=p, pid=pid, acc=acc, hist=hist,
                               title=g.tr.t("edit_patient" if pid else "new_patient"))

    @app.route("/admin/patients/<pid>/<action>", methods=["POST"])
    def admin_patient_action(pid, action):
        if (r := need("admin")):
            return r
        if not g.sys.patients.get(pid):
            abort(404)
        if action == "reset":
            g.sys.auth.reset_password(pid)
            say("msg_pass_reset")
            return redirect(url_for("admin_patient", pid=pid))
        if action == "delete":
            if attempt(lambda: g.sys.patients.delete(pid)):
                say("msg_deleted")
                return redirect(url_for("admin_patients"))
            return redirect(url_for("admin_patient", pid=pid))
        abort(404)

    @app.route("/admin/doctors")
    def admin_doctors():
        if (r := need("admin")):
            return r
        q, spec = request.args.get("q", ""), request.args.get("spec", "")
        act = request.args.get("active")
        rows = [d for d in g.sys.doctors.all(text=q) if (not spec or d["specialty"] == spec) and (act not in ("0", "1") or d["active"] == int(act))]
        return render_template("admin_doctors.html", q=q, fspec=spec, act=act, rows=rows, specs=SPECIALTIES, title=g.tr.t("nav_doctors"))

    @app.route("/admin/doctors/new", methods=["GET", "POST"])
    @app.route("/admin/doctors/<did>", methods=["GET", "POST"])
    def admin_doctor(did=None):
        if (r := need("admin")):
            return r
        d = g.sys.doctors.get(did) if did else None
        if did and not d:
            abort(404)
        if request.method == "POST":
            f = request.form
            act = 1 if f.get("active", "1") == "1" else 0
            new_id = []

            def go():
                if did:
                    g.sys.doctors.update(did, f.get("name"), f.get("spec"), f.get("phone"), act, f.get("qual", ""), f.get("lic", ""))
                else:
                    new_id.append(g.sys.doctors.add(f.get("name"), f.get("spec"), f.get("phone"), act, f.get("qual", ""), f.get("lic", "")))
            if attempt(go):
                target = did or new_id[0]
                save_upload(request.files.get("photo"), lambda img: g.sys.doctors.set_photo_image(target, img))
                if f.get("remove_photo"):
                    g.sys.doctors.remove_photo(target)
                say("msg_saved")
                return redirect(url_for("admin_doctors"))
            d = dict(id=did, name=f.get("name"), specialty=f.get("spec"), phone=f.get("phone"), active=act,
                     qualification=f.get("qual"), license=f.get("lic"), photo=d["photo"] if d else "")
        return render_template("admin_doctor.html", d=d, did=did, specs=SPECIALTIES, title=g.tr.t("edit_doctor" if did else "new_doctor"))

    @app.route("/admin/doctors/<did>/delete", methods=["POST"])
    def admin_doctor_delete(did):
        if (r := need("admin")):
            return r
        if attempt(lambda: g.sys.doctors.delete(did)):
            say("msg_deleted")
            return redirect(url_for("admin_doctors"))
        return redirect(url_for("admin_doctor", did=did))

    @app.route("/admin/schedule", methods=["GET", "POST"])
    def admin_sched():
        if (r := need("admin")):
            return r
        docs = g.sys.doctors.all(active_only=True)
        did = request.values.get("doctor", type=str)
        if request.method == "POST":
            f = request.form
            if f.get("do") == "delete":
                attempt(lambda: g.sys.schedules.delete(f.get("sid", type=str)))
            else:
                res = {}

                def go():
                    res["n"] = g.sys.schedules.add_weekly(did, f.get("date"), f.get("start"), f.get("end"), f.get("slot"), f.get("weeks", 1))
                if attempt(go):
                    say("sched_added", n=res["n"])
            return redirect(url_for("admin_sched", doctor=did, date=f.get("date"), m=(f.get("date") or "")[:7]))
        day = valid_day(request.args.get("date"))
        year, month = pick_month(day)
        cal = month_grid(year, month, lambda iso: "free" if did and g.sys.schedules.has_schedule(did, iso) else None, any_future=True) if did else None
        rows, counts = [], {}
        if did:
            rows = g.sys.schedules.for_doctor(did)[:40]
            for s in rows:
                counts[s["id"]] = g.db.one("SELECT COUNT(*) FROM appointments WHERE doctor_id=? AND date=? AND status='booked' AND time>=? AND time<?",
                                           (did, s["date"], s["start"], s["end"]))[0]
        return render_template("admin_sched.html", docs=docs, did=did, doc=g.sys.doctors.get(did) if did else None, cal=cal, day=day,
                               rows=rows, counts=counts, times=TIMES, month=f"{year}-{month:02d}", title=g.tr.t("nav_sched"))

    @app.route("/admin/waiting")
    def admin_wait():
        if (r := need("admin")):
            return r
        return render_template("admin_wait.html", rows=g.sys.waiting.entries(), title=g.tr.t("m_wait"))

    @app.route("/admin/waiting/<wid>/<action>", methods=["POST"])
    def admin_wait_action(wid, action):
        if (r := need("admin")):
            return r
        w = next((x for x in g.sys.waiting.entries() if x["id"] == wid), None)
        if not w:
            abort(404)
        if action == "remove":
            g.sys.waiting.remove(wid)
        elif action == "offer":
            sug = g.sys.waiting.suggestion(w["doctor_id"], w["date"])
            if not sug:
                say("msg_no_slot", "err")
            else:
                time, nxt = sug
                if attempt(lambda: g.sys.waiting.accept(w["doctor_id"], w["date"], time, nxt)):
                    say("msg_booked", doctor=w["doctor_name"], date=w["date"], time=time)
        else:
            abort(404)
        return redirect(url_for("admin_wait"))

    @app.route("/admin/settings")
    def admin_settings():
        if (r := need("admin")):
            return r
        return render_template("admin_settings.html", title=g.tr.t("m_settings"))

    @app.route("/admin/more")
    def admin_more():
        if (r := need("admin")):
            return r
        return render_template("admin_more.html", title=g.tr.t("menu"))

    @app.route("/api/password-rules", methods=["POST"])
    def api_rules():
        return jsonify(password_rules(request.form.get("pw", "")))

    @app.errorhandler(400)
    def bad(_):
        return render_template("error.html", title="400", code=400), 400

    @app.errorhandler(404)
    def missing(_):
        return render_template("error.html", title="404", code=404), 404

    return app


if __name__ == "__main__":
    import socket
    port = int(os.environ.get("PORT", 5000))
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "your-pc-ip"
    print(f"\n  On this PC:  http://localhost:{port}\n  On the phone (same Wi-Fi):  http://{ip}:{port}\n")
    create_app().run(host="0.0.0.0", port=port, debug=False)
