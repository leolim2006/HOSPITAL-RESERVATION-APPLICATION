"""All screens and dialogs (Tkinter). The patient app and the admin app share the same building blocks."""
import json
import os
import tempfile
import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog

from PIL import ImageOps

import fx
from i18n import MONTHS, WEEKDAYS
from services import AppError, DoctorManager, GENDERS, SYMPTOMS, dob_from_ic, password_rules
from tkui import (BORDER, logo_image, ACCENT, BG, BLUE, DARK, GREEN, GREY, MUTED, PRIMARY, PRIMARY_DARK, PRIMARY_TXT, RED, STATUS_COLOR, WHITE, ON, TINT, TINT_RED,
                  WARN_TXT, FAINT, Avatar,
                  Btn, Calendar, Card, Chip, Choice, Field, Header, Lbl, PasswordRules, S, Scroll, SlotChip, Space,
                  StepBar, SortBar, bind_click, circle_image, icon_image, legend, rr_image, slot_grid, apply_mask, F, pil_circle, pil_fit)

HINTS = {"ic": "010203-04-0123", "phone": "012-34567890", "dob": "2000-01-31", "user": "ali_01", "name": "Ali Bin Abu"}
SYM_ICON = {"fever": "thermometer", "general": "stethoscope", "chest": "heart-pulse", "breath": "lungs",
            "child": "baby-face-outline", "skin": "hand-back-right", "bone": "bone", "ent": "ear-hearing", "eye": "eye",
            "women": "human-pregnant", "head": "brain", "mind": "sleep", "stomach": "stomach", "tooth": "tooth"}
SPECIALTIES = ["General Practice", "Cardiology", "Paediatrics", "Dermatology", "Orthopaedics", "ENT", "Ophthalmology",
               "Obstetrics & Gynaecology", "Neurology", "Psychiatry", "Gastroenterology", "Dentistry", "Respiratory Medicine"]
TIMES = [f"{h:02d}:{m:02d}" for h in range(6, 23) for m in (0, 30)]


def initials(name):
    parts = [p for p in name.replace(".", " ").split() if p and p.lower() != "dr"]
    return (parts[0][0] if parts else "?").upper()


def fmt(kind, text):
    return apply_mask(kind, text or "")


# ====================================================================== helpers shared by pages and dialogs
class FormMixin:
    """Needs self.app and self.vals."""

    def t(self, key, **kw):
        return self.app.tr.t(key, **kw)

    # ---- one neat "appointment details" card (used by patient and admin)
    def doctor_head(self, box, doctor_id=None, name=None, photo=None, text=None, size=52, bg=None, color=None, pady=0):
        """Doctor picture with text beside it. Give doctor_id (looked up) or name + photo."""
        bg = bg or box.cget("bg")
        if doctor_id:
            d = self.app.system.doctors.get(doctor_id)
            if not d:
                return None
            name, photo = d["name"], d["photo"]
            text = text or f"{d['name']}\n{self.app.tr.spec(d['specialty'])}"
        row = tk.Frame(box, bg=bg)
        Avatar(row, initials(name), size, photo=DoctorManager.photo_file(photo), bg=bg).pack(side="left", padx=(0, S(12)))
        Lbl(row, text or name, 17, True, color or DARK, bg=bg).pack(side="left", fill="x", expand=True)
        row.pack(fill="x", pady=(0, S(pady)))
        return row

    def eff_status(self, a):
        st = a["status"]
        if st == "booked" and f"{a['date']} {a['time']}" <= datetime.now().strftime("%Y-%m-%d %H:%M"):
            st = "completed"
        return st

    def detail_card(self, box, a):
        """Doctor (with picture) on top, then date and time big and clear, then the reason."""
        lang = self.app.tr.lang
        card = Card(box, pad=18)
        self.put(box, card, 14)
        top = tk.Frame(card.body, bg=WHITE)
        top.pack(fill="x")
        Avatar(top, initials(a["doctor_name"]), 72, photo=DoctorManager.photo_file(a["doctor_photo"])).pack(side="left", padx=(0, S(14)))
        mid = tk.Frame(top, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True)
        Lbl(mid, a["doctor_name"], 19, True, DARK, bg=WHITE).pack(fill="x")
        Lbl(mid, self.app.tr.spec(a["specialty"]), 15, False, MUTED, bg=WHITE).pack(fill="x", pady=(0, S(6)))
        st = self.eff_status(a)
        Chip(mid, self.t("st_" + st), STATUS_COLOR.get(st, GREY), bg=WHITE).pack(anchor="w")
        tk.Frame(card.body, bg=BORDER, height=1).pack(fill="x", pady=S(14))
        when = tk.Frame(card.body, bg=WHITE)
        when.pack(fill="x")
        wd = WEEKDAYS[lang][date.fromisoformat(a["date"]).weekday()]
        for i, (icon, label, value) in enumerate((("calendar-month", "date", f"{a['date']}\n{wd}"), ("clock-outline", "time", a["time"]))):
            when.columnconfigure(i, weight=1, uniform="w")
            cell = tk.Frame(when, bg=WHITE)
            cell.grid(row=0, column=i, sticky="nw")
            tk.Label(cell, image=icon_image(icon, S(30), PRIMARY), bg=WHITE).pack(side="left", padx=(0, S(10)), anchor="n")
            col = tk.Frame(cell, bg=WHITE)
            col.pack(side="left")
            Lbl(col, self.t(label), 13, False, MUTED, bg=WHITE, wrap=False).pack(anchor="w")
            Lbl(col, value, 17, True, DARK, bg=WHITE, wrap=False).pack(anchor="w")
        tk.Frame(card.body, bg=BORDER, height=1).pack(fill="x", pady=S(14))
        row = tk.Frame(card.body, bg=WHITE)
        row.pack(fill="x")
        tk.Label(row, image=icon_image("note-text-outline", S(26), PRIMARY), bg=WHITE).pack(side="left", padx=(0, S(10)), anchor="n")
        col = tk.Frame(row, bg=WHITE)
        col.pack(side="left", fill="x", expand=True)
        Lbl(col, self.t("reason_short"), 13, False, MUTED, bg=WHITE).pack(fill="x")
        Lbl(col, a["reason"] or "-", 16, False, DARK, bg=WHITE).pack(fill="x")
        if a["created"]:
            Lbl(card.body, f"{self.t('created')}: {a['created']}", 13, False, MUTED, bg=WHITE).pack(fill="x", pady=(S(12), 0))
        return card

    def put(self, box, w, pady=12):
        w.pack(fill="x", pady=(0, S(pady)))
        return w

    def field(self, box, key, label_key, password=False, kind=None, hint=None, on_submit=None, on_change=None, pady=12):
        kind = kind or {"ic": "ic", "phone": "phone", "pphone": "phone", "dob": "dob"}.get(key, "")
        hint = hint if hint is not None else HINTS.get(kind or key, "")

        def changed(v):
            self.vals[key] = v
            if on_change:
                on_change(v)
        f = Field(box, self.t(label_key), kind=kind, password=password, hint=hint, text=str(self.vals.get(key, "")),
                  on_change=changed, on_submit=on_submit)
        return self.put(box, f, pady)

    def pick(self, box, key, label_key, options, default=None, on_pick=None, placeholder="", pady=12):
        """Drop-down. options = [(value, label)]. The value (not the label) is saved in self.vals[key]."""
        labels = {v: l for v, l in options}
        inverse = {l: v for v, l in options}
        cur = self.vals.get(key, default)
        shown = labels.get(cur, placeholder)

        def picked(label):
            self.vals[key] = inverse[label]
            if on_pick:
                on_pick(inverse[label])
        ch = Choice(box, [l for _, l in options], shown, label=self.t(label_key) if label_key else None, on_pick=picked)
        if cur is None and default is not None:
            self.vals[key] = default
        return self.put(box, ch, pady)

    def btn(self, box, text, cb, color=None, outline=False, icon=None, height=56, translate=True, pady=10):
        b = Btn(box, self.t(text) if translate else text, cb, color=color, outline=outline, icon=icon, height=height)
        return self.put(box, b, pady)

    def btns(self, box, specs, pady=10, height=56):
        """A row of equal buttons: (text, cmd, color, outline, icon)."""
        r = tk.Frame(box, bg=box.cget("bg"))
        for i, (text, cmd, color, outline, icon) in enumerate(specs):
            r.columnconfigure(i, weight=1, uniform="b")
            Btn(r, self.t(text), cmd, color=color, outline=outline, icon=icon, height=height).grid(row=0, column=i, sticky="ew", padx=S(4))
        return self.put(box, r, pady)

    def section(self, box, key, raw=False, pady=8):
        return self.put(box, Lbl(box, key if raw else self.t(key), 19, True, PRIMARY_TXT), pady)

    def text(self, box, text, size=16, bold=False, color=None, pady=6, anchor="w"):
        return self.put(box, Lbl(box, text, size, bold, color, anchor=anchor), pady)

    def info(self, key, **kw):
        self.app.popup(self.t(key, **kw))

    def guard(self, fn):
        try:
            fn()
            return True
        except AppError as e:
            self.info(e.key, **e.kw)
            return False

    def password_block(self, box, key, label_key, key2=None):
        """Password box + live ticks for the 3 rules."""
        rules = [None]

        def changed(v):
            if rules[0]:
                rules[0].update_pw(v)
        self.field(box, key, label_key, password=True, on_change=changed, pady=6)
        rules[0] = PasswordRules(box, self.app.tr, password_rules)
        rules[0].update_pw(self.vals.get(key, ""))
        self.put(box, rules[0], 12)

    def account_section(self, box):
        user = self.app.user
        self.section(box, "change_pass")
        self.field(box, "op", "old_password", password=True)
        self.password_block(box, "np", "new_password")
        self.field(box, "np2", "password2", password=True)

        def go():
            v = self.vals
            if self.guard(lambda: self.app.system.auth.change_password(user["id"], v.get("op"), v.get("np"), v.get("np2"))):
                for k in ("op", "np", "np2"):
                    v.pop(k, None)
                self.info("msg_pass_changed")
                self.refresh()
        self.btn(box, "change_pass", go, GREEN)
        if user["role"] == "admin":
            Space(box, 10).pack()
            self.section(box, "change_user")
            self.text(box, f"{self.t('username')}: {user['username']}", 16, True)
            self.field(box, "nu", "new_username")
            self.field(box, "nup", "password", password=True)

            def go2():
                v = self.vals
                if self.guard(lambda: self.app.system.auth.change_username(user["id"], v.get("nu"), v.get("nup"))):
                    user["username"] = v["nu"].strip()
                    for k in ("nu", "nup"):
                        v.pop(k, None)
                    self.info("msg_saved")
                    self.refresh()
            self.btn(box, "change_user", go2, GREEN)

    def pick_photo(self, on_img):
        """Choose a picture from a file or the camera, turn it if needed, then call on_img(image)."""
        sysm = self.app.system

        def confirmed(img):
            on_img(img)
            return True

        def from_file():
            f = filedialog.askopenfilename(parent=getattr(self, 'top', self.app), title=self.t("photo_title"),
                                           filetypes=[(self.t("photo_types"), "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), ("*", "*.*")])
            if not f:
                return
            try:
                img = sysm.photos.load(f)
            except AppError as e:
                return self.info(e.key)
            PhotoEditor(self.app, img, confirmed).open()

        def from_camera():
            CameraDialog(self.app, confirmed).start()
        self.app.photo_source_menu(from_file, from_camera)

    def photo_block(self, box, user_id, name, size=96, doctor_id=None):
        """Round picture with buttons to change / remove it (for a user, or for a doctor when doctor_id is given)."""
        sysm = self.app.system
        if doctor_id:
            path = DoctorManager.photo_file(sysm.doctors.get(doctor_id)["photo"])
            save, drop = (lambda img: sysm.doctors.set_photo_image(doctor_id, img)), (lambda: sysm.doctors.remove_photo(doctor_id))
        else:
            path = sysm.photos.for_user(user_id)
            save, drop = (lambda img: sysm.photos.set_photo_image(user_id, img)), (lambda: sysm.photos.remove_photo(user_id))
        row = tk.Frame(box, bg=box.cget("bg"))
        Avatar(row, initials(name), size, photo=path).pack(side="left", padx=(0, S(14)))
        col = tk.Frame(row, bg=box.cget("bg"))
        col.pack(side="left", fill="x", expand=True)

        def refresh_after():
            self.app.build_bar()
            self.refresh(keep=True)
            if getattr(self, "on_photo", None):
                self.on_photo()

        def confirmed(img):
            if self.guard(lambda: save(img)):
                refresh_after()
                return True

        def from_file():
            f = filedialog.askopenfilename(parent=getattr(self, 'top', self.app), title=self.t("photo_title"),
                                           filetypes=[(self.t("photo_types"), "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), ("*", "*.*")])
            if not f:
                return
            try:
                img = sysm.photos.load(f)
            except AppError as e:
                return self.info(e.key)
            PhotoEditor(self.app, img, confirmed).open()

        def from_camera():
            CameraDialog(self.app, confirmed).start()

        def choose():
            self.app.photo_source_menu(from_file, from_camera)

        def remove():
            drop()
            refresh_after()
        Btn(col, self.t("change_photo"), choose, color=PRIMARY, icon="camera", height=46, size=15).pack(fill="x", pady=(0, S(8)))
        if path and not doctor_id:      # a doctor's picture is only added or changed, never removed
            Btn(col, self.t("remove_photo"), remove, color=RED, outline=True, icon="delete", height=46, size=15).pack(fill="x")
        row.pack(fill="x", pady=(0, S(10)))
        return row


class Page(FormMixin, tk.Frame):
    """One screen. It rebuilds itself when shown or when the language changes."""

    def __init__(self, app):
        super().__init__(app.body, bg=BG)
        self.app, self.vals = app, {}
        self.sc = Scroll(self)
        self.sc.pack(fill="both", expand=True)

    @property
    def sys(self):
        return self.app.system

    def refresh(self, keep=False):
        pos = self.sc.pos() if keep else 0
        for c in self.sc.inner.winfo_children():
            c.destroy()
        self.box = tk.Frame(self.sc.inner, bg=BG)
        self.box.pack(fill="x", padx=S(18), pady=S(16))
        self.build(self.box)
        if keep:
            self.sc.restore(pos)
        else:
            self.sc.to_top()

    def build(self, box):
        raise NotImplementedError

    def resched(self, a):
        AppointmentDialog(self.app, appt=self.sys.booking.get(a["id"]), mode="resched", on_done=self.refresh).open()

    def cancel(self, a):
        def go():
            self.sys.changes.cancel(a["id"])
            self.info("msg_cancelled")
            self.refresh()
        self.app.confirm(self.t("msg_confirm_cancel"), go)

    def sorting(self, box, fields, keys, rows, default, default_desc=False):
        """Show the sort bar (drop-down + A-Z / 1-9 button) and return the rows in that order.
        fields = [(key, label_key, 'text'|'num')], keys = {key: function(row)}."""
        bar = SortBar(box, self.t("sort_by"), [(k, self.t(l), kind) for k, l, kind in fields], self.vals.setdefault("_sort", {}),
                      default, default_desc, lambda: self.refresh(keep=True))
        self.put(box, bar, 12)
        st = self.vals["_sort"]
        fn = keys[st["field"]]
        return sorted(rows, key=lambda r: (fn(r), r["id"] if "id" in r.keys() else 0), reverse=st["desc"])

    def appt_card(self, box, a, on_tap=None, wrap_buttons=None):
        """One appointment in a list."""
        lang = self.app.tr.lang
        d = date.fromisoformat(a["date"])
        mon = MONTHS[lang][d.month - 1]
        mon = mon[:3] if lang != "zh" else mon
        card = Card(box)
        row = tk.Frame(card.body, bg=WHITE)
        row.pack(fill="x")
        left = tk.Frame(row, bg=WHITE, width=S(60))
        left.pack(side="left", padx=(0, S(12)))
        Lbl(left, str(d.day), 30, True, PRIMARY, bg=WHITE, anchor="center", wrap=False).pack()
        Lbl(left, mon, 14, False, MUTED, bg=WHITE, anchor="center", wrap=False).pack()
        st = a["status"]
        if st == "booked" and f"{a['date']} {a['time']}" <= datetime.now().strftime("%Y-%m-%d %H:%M"):
            st = "completed"
        Chip(row, self.t("st_" + st), STATUS_COLOR.get(st, GREY), bg=WHITE).pack(side="right")
        Avatar(row, initials(a["doctor_name"]), 50, photo=DoctorManager.photo_file(a["doctor_photo"]), bg=WHITE).pack(side="left", padx=(0, S(12)))
        mid = tk.Frame(row, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True, padx=(0, S(8)))
        Lbl(mid, a["doctor_name"], 17, True, DARK, bg=WHITE).pack(fill="x")
        sub = a["patient_name"] if self.app.is_admin else self.app.tr.spec(a["specialty"])
        Lbl(mid, f"{a['time']}   |   {sub}", 15, False, MUTED, bg=WHITE).pack(fill="x")
        if on_tap:
            bind_click(card, on_tap)
        return card

    def person_card(self, box, name, line1, line2, on_tap, photo=None, color=None, icon=None):
        card = Card(box, pad=14)
        row = tk.Frame(card.body, bg=WHITE)
        row.pack(fill="x")
        Avatar(row, initials(name), 54, color=color, photo=photo, icon=icon).pack(side="left", padx=(0, S(14)))
        tk.Label(row, image=icon_image("chevron-right", S(28), PRIMARY), bg=WHITE).pack(side="right")
        mid = tk.Frame(row, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True)
        Lbl(mid, line1, 18, True, DARK, bg=WHITE).pack(fill="x")
        Lbl(mid, line2, 14, False, MUTED, bg=WHITE).pack(fill="x")
        bind_click(card, on_tap)
        return card


# ====================================================================== slot picker (calendar + times)
class SlotPicker(tk.Frame):
    """Calendar + time slots for one doctor.  Taken times are grey and cannot be picked."""

    def __init__(self, parent, app, did, exclude_id=None, day=None, time=None, on_change=None):
        super().__init__(parent, bg=parent.cget("bg"))
        self.app, self.did, self.excl, self.on_change = app, did, exclude_id, on_change
        self.date, self.time = day, time
        s = app.system
        Calendar(self, app.tr, lambda iso: s.booking.day_status(did, iso, exclude_id), self.day_picked, selected=day).pack(fill="x")
        legend(self, app.tr).pack(fill="x", pady=S(6))
        self.slots = tk.Frame(self, bg=self.cget("bg"))
        self.slots.pack(fill="x")
        self.draw()

    def day_picked(self, iso):
        self.date, self.time = iso, None
        self.draw()
        if self.on_change:
            self.on_change()

    def time_picked(self, t):
        self.time = t
        self.draw()
        if self.on_change:
            self.on_change()

    def draw(self):
        for c in self.slots.winfo_children():
            c.destroy()
        tr, bg = self.app.tr, self.cget("bg")
        if not self.date:
            Lbl(self.slots, tr.t("pick_date_first"), 15, False, MUTED, bg=bg).pack(fill="x", pady=S(6))
            return
        states = self.app.system.booking.slot_states(self.did, self.date, self.excl)
        if not states:
            Lbl(self.slots, tr.t("no_schedule"), 15, False, MUTED, bg=bg).pack(fill="x", pady=S(6))
            return
        if not any(f for _, f in states):
            Lbl(self.slots, tr.t("day_full"), 15, True, WARN_TXT, bg=bg).pack(fill="x", pady=S(6))
        Lbl(self.slots, tr.t("choose_time"), 16, True, DARK, bg=bg).pack(fill="x", pady=(S(4), S(4)))
        slot_grid(self.slots, states, self.time, self.time_picked).pack(fill="x")

    @property
    def day_is_full(self):
        return bool(self.date) and self.app.system.booking.day_status(self.did, self.date, self.excl) == "full"


# ====================================================================== dialogs
class Dialog(FormMixin):
    def __init__(self, app, title, w=520, h=860):
        self.app, self.vals = app, {}
        self.top = tk.Toplevel(app)
        self.top.withdraw()
        self.top.configure(bg=BG)
        self.top.title(title)
        self.top.transient(app)
        W, H = S(w), min(S(h), app.winfo_screenheight() - S(90))
        x = app.winfo_rootx() + max(0, (app.winfo_width() - W) // 2)
        y = max(10, app.winfo_rooty() + max(0, (app.winfo_height() - H) // 2) - S(10))
        self.top.geometry(f"{W}x{H}+{x}+{y}")
        head = tk.Frame(self.top, bg=PRIMARY, height=S(60))
        head.pack(fill="x")
        head.pack_propagate(False)
        Lbl(head, title, 20, True, ON, bg=PRIMARY, wrap=False).pack(side="left", padx=S(18))
        x_btn = tk.Label(head, image=icon_image("close", S(28), ON), bg=PRIMARY, cursor="hand2")
        x_btn.pack(side="right", padx=S(14))
        x_btn.bind("<ButtonRelease-1>", lambda e: self.close())
        self.sc = Scroll(self.top)
        self.sc.pack(fill="both", expand=True)
        self.prev_grab = app.grab_current()
        self.top.protocol("WM_DELETE_WINDOW", self.close)     # window X button: same as Close (stops the camera too)

    def open(self):
        self.top.deiconify()
        try:
            self.top.wait_visibility()
            self.top.grab_set()
        except tk.TclError:
            pass
        self.top.update_idletasks()
        self.refresh()
        self.top.lift()

    def close(self):
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()
        if self.prev_grab is not None:
            try:
                self.prev_grab.grab_set()
            except tk.TclError:
                pass

    def refresh(self, keep=True):
        pos = self.sc.pos() if keep else 0
        for c in self.sc.inner.winfo_children():
            c.destroy()
        box = tk.Frame(self.sc.inner, bg=BG)
        box.pack(fill="x", padx=S(18), pady=S(16))
        self.build(box)
        self.sc.restore(pos)

    def build(self, box):
        raise NotImplementedError


class AppointmentDialog(Dialog):
    """Admin: add / edit an appointment.  Patient: change the date and time (mode='resched')."""

    def __init__(self, app, appt=None, mode="admin", on_done=None):
        super().__init__(app, app.tr.t("edit_appt" if appt else "new_appt"))
        self.appt, self.mode, self.on_done = appt, mode, on_done
        if appt:
            self.vals.update(date=appt["date"], time=appt["time"], reason=appt["reason"] or "", status=appt["status"],
                             doctor=appt["doctor_id"], patient=appt["patient_id"])
        self.vals.setdefault("status", "booked")

    def build(self, box):
        s = self.app.system
        docs = [(d["id"], f"{d['name']} - {self.app.tr.spec(d['specialty'])}") for d in s.doctors.all(active_only=True)]
        if self.appt and self.vals.get("doctor") not in [i for i, _ in docs]:
            d = s.doctors.get(self.appt["doctor_id"])
            docs.append((d["id"], f"{d['name']} - {self.app.tr.spec(d['specialty'])}"))
        if self.mode == "admin":
            pats = [(p["id"], f"{p['name']} ({fmt('ic', p['ic'])})") for p in s.patients.search("")]
            self.section(box, "patient")
            if self.appt:
                self.text(box, dict(pats).get(self.vals["patient"], ""), 17, True)
            else:
                self.pick(box, "patient", None, pats, placeholder=self.t("choose_patient"))
            self.section(box, "doctor")
            self.pick(box, "doctor", None, docs, placeholder=self.t("choose_doctor"), on_pick=self._doc_changed)
            if self.vals.get("doctor"):
                self.doctor_head(box, self.vals["doctor"], pady=12)
        else:
            self.doctor_head(box, self.vals["doctor"], pady=12)
        did = self.vals.get("doctor")
        if did:
            self.section(box, "choose_date")
            self.picker = SlotPicker(box, self.app, did, self.appt["id"] if self.appt else None,
                                     self.vals.get("date"), self.vals.get("time"), self._picked)
            self.put(box, self.picker, 12)
        if self.mode == "admin":
            self.field(box, "reason", "reason")
            if self.appt:
                keys = ["booked", "completed", "cancelled"]
                self.pick(box, "status", "status", [(k, self.t("st_" + k)) for k in keys])
                if self.appt["created"]:
                    self.text(box, f"{self.t('created')}: {self.appt['created']}", 14, False, MUTED)
        self.btns(box, [("save", self.save, GREEN, False, None), ("cancel", self.close, GREY, False, None)])

    def _doc_changed(self, v):
        self.vals.pop("date", None)
        self.vals.pop("time", None)
        self.top.after(10, self.refresh)

    def _picked(self):
        self.vals["date"], self.vals["time"] = self.picker.date, self.picker.time

    def save(self):
        v, s = self.vals, self.app.system
        if self.mode == "resched":
            ok = self.guard_in(lambda: s.changes.reschedule(self.appt["id"], v.get("date"), v.get("time")))
            msg = ("msg_resched", dict(date=v.get("date"), time=v.get("time")))
        elif self.appt:
            ok = self.guard_in(lambda: s.booking.update(self.appt["id"], v.get("doctor"), v.get("date"), v.get("time"), v.get("reason"), v["status"]))
            msg = ("msg_saved", {})
        else:
            ok = self.guard_in(lambda: s.booking.book(v.get("patient"), v.get("doctor"), v.get("date"), v.get("time"), v.get("reason")))
            msg = ("msg_saved", {})
        if ok:
            self.close()
            self.app.popup(self.t(msg[0], **msg[1]))
            if self.on_done:
                self.on_done()

    guard_in = FormMixin.guard


class BookingDetailDialog(Dialog):
    """Patient taps one of his bookings: neat details, and Change time / Cancel when the visit is still ahead."""

    def __init__(self, app, aid, on_resched, on_cancel, on_done):
        super().__init__(app, app.tr.t("edit_appt"), h=760)
        self.aid, self.on_resched, self.on_cancel, self.on_done = aid, on_resched, on_cancel, on_done

    def build(self, box):
        a = self.app.system.booking.full(self.aid)
        if not a:
            return self.close()
        self.detail_card(box, a)
        if self.eff_status(a) == "booked":
            self.btns(box, [("reschedule", lambda: self.go(self.on_resched), PRIMARY, False, "calendar-clock"),
                            ("cancel_appt", lambda: self.go(self.on_cancel), RED, True, "close-circle")], pady=10)
        self.btn(box, "close", self.close, GREY, outline=True)

    def go(self, fn):
        self.close()
        fn(self.app.system.booking.full(self.aid))


class AppointmentDetailDialog(Dialog):
    def __init__(self, app, aid, on_done):
        super().__init__(app, app.tr.t("edit_appt"))
        self.aid, self.on_done = aid, on_done

    def build(self, box):
        a = self.app.system.booking.full(self.aid)
        if not a:
            return self.close()
        st = a["status"]
        head = tk.Frame(box, bg=BG)
        Avatar(head, initials(a["patient_name"]), 60, photo=self.app.system.photos.for_patient(a["patient_id"])).pack(side="left", padx=(0, S(14)))
        Lbl(head, f"{a['patient_name']}\nIC {fmt('ic', a['ic'])}   |   {fmt('phone', a['phone'])}", 17, True, DARK).pack(side="left", fill="x", expand=True)
        self.put(box, head, 14)
        self.detail_card(box, a)
        self.btn(box, self.t("edit"), self.edit, PRIMARY, icon="pencil", translate=False)
        if st == "booked":
            self.btn(box, self.t("mark_done"), self.done, GREEN, icon="check-circle", translate=False)
            self.btn(box, self.t("cancel_appt"), self.cancel_appt, ACCENT, icon="close-circle", translate=False)
        self.btn(box, self.t("delete"), self.delete, RED, icon="delete", translate=False)
        self.btn(box, "close", self.close, GREY, outline=True)

    def edit(self):
        self.close()
        AppointmentDialog(self.app, appt=self.app.system.booking.get(self.aid), on_done=self.on_done).open()

    def done(self):
        a = self.app.system.booking.get(self.aid)
        self.app.system.booking.update(self.aid, a["doctor_id"], a["date"], a["time"], a["reason"], "completed")
        self.close()
        self.on_done()

    def cancel_appt(self):
        def go():
            self.app.system.changes.cancel(self.aid)
            self.close()
            self.info("msg_cancelled")
            self.on_done()
        self.app.confirm(self.t("msg_confirm_cancel"), go)

    def delete(self):
        def go():
            self.app.system.booking.delete(self.aid)
            self.close()
            self.info("msg_deleted")
            self.on_done()
        self.app.confirm(self.t("msg_confirm_delete"), go)


class PatientDialog(Dialog):
    def __init__(self, app, patient=None, on_done=None):
        super().__init__(app, app.tr.t("edit_patient" if patient else "new_patient"))
        self.patient, self.on_done = patient, on_done
        if patient:
            self.vals.update(ic=fmt("ic", patient["ic"]), name=patient["name"], phone=fmt("phone", patient["phone"]),
                             dob=patient["dob"], gender=patient["gender"], emerg=fmt("phone", patient["emergency"] or ""))

    def build(self, box):
        self.field(box, "name", "name")
        self.dob_field = None
        self.field(box, "ic", "ic", on_change=self._ic_changed)
        self.field(box, "phone", "phone")
        self.field(box, "emerg", "emergency", kind="phone")
        self.dob_field = self.field(box, "dob", "dob")
        self.text(box, f"* {self.t('dob_auto')}", 13, False, MUTED, pady=10)
        self.pick(box, "gender", "gender", [(g, self.t(g)) for g in GENDERS], default="male")
        if self.patient:
            acc = self.app.system.auth.account_of(self.patient["id"])
            self.section(box, "account")
            self.text(box, acc["username"] if acc else self.t("no_account"), 16, False, MUTED)
            if acc:
                self.photo_block(box, acc["id"], self.patient["name"], 80)
                Space(box, 8).pack()
                self.btn(box, self.t("reset_pass"), self.reset, ACCENT, outline=True, icon="lock-reset", translate=False)
            self.section(box, "history_of")
            rows = self.app.system.db.query(
                "SELECT a.*, d.name AS doctor_name FROM appointments a JOIN doctors d ON d.id=a.doctor_id "
                "WHERE a.patient_id=? ORDER BY a.date DESC, a.time DESC LIMIT 8", (self.patient["id"],))
            if not rows:
                self.text(box, self.t("no_data"), 15, False, MUTED)
            for r in rows:
                self.text(box, f"{r['date']} {r['time']}  -  {r['doctor_name']}   [{self.t('st_' + r['status'])}]", 14, pady=3)
        specs = [("save", self.save, GREEN, False, None)]
        if self.patient:
            specs.append(("delete", self.delete, RED, False, None))
        self.btns(box, specs)
        self.btn(box, "close", self.close, GREY, outline=True)

    def _ic_changed(self, v):
        """Birthday is filled from the IC number: 01 = year, 02 = month, 03 = day."""
        if getattr(self, "dob_field", None) is None or len([c for c in v if c.isdigit()]) < 12:
            return
        dob = dob_from_ic(v)
        if dob:
            self.dob_field.set(dob)

    def save(self):
        v, p = self.vals, self.app.system.patients
        if self.patient:
            ok = self.guard(lambda: p.update(self.patient["id"], v.get("ic"), v.get("name"), v.get("phone"), v.get("dob"), v.get("gender", "male"), v.get("emerg", "")))
        else:
            ok = self.guard(lambda: p.add(v.get("ic"), v.get("name"), v.get("phone"), v.get("dob"), v.get("gender", "male"), v.get("emerg", "")))
        if ok:
            self.close()
            self.info("msg_saved")
            self.on_done()

    def reset(self):
        self.app.system.auth.reset_password(self.patient["id"])
        self.info("msg_pass_reset")

    def delete(self):
        def go():
            if self.guard(lambda: self.app.system.patients.delete(self.patient["id"])):
                self.close()
                self.info("msg_deleted")
                self.on_done()
        self.app.confirm(self.t("msg_confirm_delete"), go)


class DoctorDialog(Dialog):
    def __init__(self, app, doctor=None, on_done=None):
        super().__init__(app, app.tr.t("edit_doctor" if doctor else "new_doctor"), h=760)
        self.doctor, self.on_done = doctor, on_done
        self.on_photo = on_done                  # the doctor list behind updates when the picture changes
        if doctor:
            self.vals.update(name=doctor["name"], spec=doctor["specialty"], phone=fmt("phone", doctor["phone"]), active=doctor["active"],
                             qual=doctor["qualification"] or "", lic=doctor["license"] or "")
        self.new_img = None
        self.new_path = None

    def build(self, box):
        if self.doctor:
            self.photo_block(box, None, self.vals.get("name") or self.doctor["name"], 96, doctor_id=self.doctor["id"])
        else:
            row = tk.Frame(box, bg=box.cget("bg"))
            Avatar(row, initials(self.vals.get("name") or "?"), 96, photo=self.new_path).pack(side="left", padx=(0, S(14)))
            col = tk.Frame(row, bg=box.cget("bg"))
            col.pack(side="left", fill="x", expand=True)

            def got(img):
                self.new_img = img
                fd, self.new_path = tempfile.mkstemp(suffix=".png")        # temporary copy, only to show the preview
                os.close(fd)
                ImageOps.fit(img.convert("RGB"), (256, 256)).save(self.new_path)
                self.refresh(keep=True)
            Btn(col, self.t("doctor_pic"), lambda: self.pick_photo(got), color=PRIMARY, icon="camera", height=46, size=15).pack(fill="x")
            row.pack(fill="x", pady=(0, S(10)))
        self.field(box, "name", "name")
        specs = list(SPECIALTIES)
        if self.vals.get("spec") and self.vals["spec"] not in specs:
            specs.append(self.vals["spec"])
        self.pick(box, "spec", "specialty", [(s, self.app.tr.spec(s)) for s in specs], placeholder=self.t("specialty_hint"))
        self.field(box, "phone", "phone")
        self.field(box, "qual", "qualification")
        self.field(box, "lic", "license")
        self.pick(box, "active", "status", [(1, self.t("active")), (0, self.t("inactive"))], default=1)
        specs_ = [("save", self.save, GREEN, False, None)]
        if self.doctor:
            specs_.append(("delete", self.delete, RED, False, None))
        self.btns(box, specs_)
        self.btn(box, "close", self.close, GREY, outline=True)

    def save(self):
        v, d = self.vals, self.app.system.doctors
        act = v.get("active", 1)
        if self.doctor:
            ok = self.guard(lambda: d.update(self.doctor["id"], v.get("name"), v.get("spec"), v.get("phone"), act,
                                             v.get("qual", ""), v.get("lic", "")))
        else:
            new_id = []
            ok = self.guard(lambda: new_id.append(d.add(v.get("name"), v.get("spec"), v.get("phone"), act, v.get("qual", ""), v.get("lic", ""))))
            if ok and self.new_img is not None:
                self.guard(lambda: d.set_photo_image(new_id[0], self.new_img))
        if ok:
            self.close()
            self.info("msg_saved")
            self.on_done()

    def delete(self):
        def go():
            if self.guard(lambda: self.app.system.doctors.delete(self.doctor["id"])):
                self.close()
                self.info("msg_deleted")
                self.on_done()
        self.app.confirm(self.t("msg_confirm_delete"), go)


# ====================================================================== login / register
class WelcomePage(Page):
    def build(self, box):
        self.put(box, tk.Label(box, image=logo_image(S(300)), bg=BG), 14)
        self.text(box, self.t("who_are_you"), 22, True, DARK, pady=14, anchor="center")
        self.role_card(box, "account-heart", "i_patient", "i_patient_sub", "plogin", PRIMARY)
        self.role_card(box, "shield-account", "i_admin", "i_admin_sub", "alogin", BLUE)

    def role_card(self, box, icon, title, sub, target, color):
        card = Card(box, pad=18)
        self.put(box, card, 14)
        row = tk.Frame(card.body, bg=WHITE)
        row.pack(fill="x")
        Avatar(row, icon=icon, size=68, color=color).pack(side="left", padx=(0, S(16)))
        tk.Label(row, image=icon_image("chevron-right", S(34), color), bg=WHITE).pack(side="right")
        mid = tk.Frame(row, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True)
        Lbl(mid, self.t(title), 21, True, DARK, bg=WHITE).pack(fill="x")
        Lbl(mid, self.t(sub), 15, False, MUTED, bg=WHITE).pack(fill="x")
        bind_click(card, lambda: self.app.go(target))


class LoginBase(Page):
    role, title_key, sub_key, icon, color, hint_key = "patient", "patient_login", "i_patient_sub", "account-heart", PRIMARY, "sample_hint"

    def build(self, box):
        self.put(box, tk.Label(box, image=logo_image(S(170)), bg=BG), 6)
        self.put(box, Header(box, self.icon, self.t(self.title_key), self.t(self.sub_key), self.color, big=44), 18)
        self.field(box, "user", "username", hint="")
        self.field(box, "pw", "password", password=True, hint="", on_submit=self.go, pady=18)
        self.btn(box, self.t("login"), self.go, self.color, translate=False, pady=8)
        self.text(box, self.t(self.hint_key), 13, False, MUTED, pady=6, anchor="center")
        self.extra(box)

    def extra(self, box):
        pass

    def go(self):
        v = self.vals
        try:
            user = self.sys.auth.login(v.get("user"), v.get("pw"), self.role)
        except AppError as e:
            return self.info(e.key)
        self.vals.clear()
        fx.loading(self.app, lambda: self.app.login_as(user), 450)      # short spinner, then the home screen


class PatientLoginPage(LoginBase):
    def extra(self, box):
        Space(box, 10).pack()
        self.text(box, self.t("new_patient_q"), 16, False, MUTED, anchor="center")
        self.btn(box, "create_account", lambda: self.app.go("register"), PRIMARY, outline=True)


class AdminLoginPage(LoginBase):
    role, title_key, sub_key, icon, color, hint_key = "admin", "admin_login", "i_admin_sub", "shield-account", BLUE, "admin_hint"


class RegisterPage(Page):
    """Register in 4 steps: 1) name + IC   2) phone + emergency number + birthday + gender   3) username + password   4) picture (can be skipped)."""
    step, TOTAL = 1, 4
    photo_img = None
    photo_path = None

    def reset(self):
        self.step = 1
        self.photo_img = None
        self.photo_path = None
        self.vals.clear()

    def build(self, box):
        self.put(box, StepBar(box, self.step, self.TOTAL), 8)
        self.text(box, self.t("step_of", n=self.step, t=self.TOTAL), 15, False, MUTED)
        self.text(box, self.t("step%d_title" % self.step), 27, True, PRIMARY_TXT, pady=2)
        self.text(box, self.t("step%d_sub" % self.step), 16, False, MUTED, pady=18)
        v = self.vals
        if self.step == 1:
            self.field(box, "name", "name")
            self.field(box, "ic", "ic", on_change=self._ic_live, pady=6)
            self.bd_label = Lbl(box, "", 15, True, GREEN)
            self.put(box, self.bd_label, 12)
            self._ic_live(v.get("ic", ""))
        elif self.step == 2:
            self.field(box, "phone", "phone")
            self.field(box, "emerg", "emergency", kind="phone")
            dob = dob_from_ic(v.get("ic", ""))
            v["dob"] = dob or ""
            self.put(box, Lbl(box, self.t("dob"), 15, True, MUTED), 6)
            card = Card(box, pad=14, radius=14)
            self.put(box, card, 4)
            r = tk.Frame(card.body, bg=WHITE)
            r.pack(fill="x")
            tk.Label(r, image=icon_image("cake-variant", S(30), PRIMARY), bg=WHITE).pack(side="left", padx=(0, S(12)))
            Lbl(r, dob or "-", 21, True, DARK, bg=WHITE).pack(side="left")
            self.text(box, self.t("dob_auto"), 13, False, MUTED, pady=14)
            self.pick(box, "gender", "gender", [(g, self.t(g)) for g in GENDERS], default="male")
        elif self.step == 3:
            self.field(box, "user", "username")
            self.text(box, self.t("reg_hint"), 14, False, MUTED, pady=10)
            self.password_block(box, "pw", "new_password")
            self.field(box, "pw2", "password2", password=True)
        else:
            row = tk.Frame(box, bg=box.cget("bg"))
            Avatar(row, initials(v.get("name", "?")), 96, photo=self.photo_path).pack(side="left", padx=(0, S(14)))
            col = tk.Frame(row, bg=box.cget("bg"))
            col.pack(side="left", fill="x", expand=True)

            def got(img):
                self.photo_img = img
                fd, self.photo_path = tempfile.mkstemp(suffix=".png")      # temporary copy, only to show the preview
                os.close(fd)
                ImageOps.fit(img.convert("RGB"), (256, 256)).save(self.photo_path)
                self.refresh(keep=True)
            Btn(col, self.t("change_photo"), lambda: self.pick_photo(got), color=PRIMARY, icon="camera", height=46, size=15).pack(fill="x")
            row.pack(fill="x", pady=(0, S(10)))
        Space(box, 8).pack()
        nxt_text = self.t("finish") if self.step == self.TOTAL else self.t("next")
        nxt = (nxt_text, self.next, GREEN if self.step == self.TOTAL else PRIMARY, False, None if self.step == self.TOTAL else "arrow-right")
        if self.step > 1:
            self.btns(box, [("back", self.back, PRIMARY, True, "arrow-left"), nxt])
        else:
            self.put(box, Btn(box, nxt[0], nxt[1], color=nxt[2], icon=nxt[4]), 10)

    def _ic_live(self, text):
        """Show the birthday while the IC is typed (01 = year, 02 = month, 03 = day)."""
        lb = getattr(self, "bd_label", None)
        if lb is None or not lb.winfo_exists():
            return
        digits = [c for c in text if c.isdigit()]
        dob = dob_from_ic(text) if len(digits) >= 6 else None
        lb.configure(text=f"{self.t('dob_short')}: {dob}" if dob else "")

    def back(self):
        self.step -= 1
        self.refresh()
        self.sc.slide_in(-1)

    def next(self):
        v, s = self.vals, self.sys
        if self.step == 1:
            ok = self.guard(lambda: (s.patients.check_fields(name=v.get("name", ""), ic=v.get("ic", "")),
                                     s.auth.check_ic_available(v.get("ic", ""), v.get("name", ""))))
        elif self.step == 2:
            ok = self.guard(lambda: s.patients.check_fields(phone=v.get("phone", ""), dob=v.get("dob", ""), emergency=v.get("emerg", "")))
        elif self.step == 3:
            ok = self.guard(lambda: s.auth.check_account(v.get("user"), v.get("pw"), v.get("pw2")))
        else:
            return self.finish()
        if ok:
            self.step += 1
            self.refresh()
            self.sc.slide_in(1)

    def finish(self):
        v = self.vals
        try:
            user = self.sys.auth.register(v.get("ic"), v.get("name"), v.get("phone"), v.get("dob"), v.get("gender", "male"),
                                          v.get("user"), v.get("pw"), v.get("pw2"), v.get("emerg", ""))
        except AppError as e:
            return self.info(e.key, **e.kw)
        if self.photo_img is not None:
            try:
                self.sys.photos.set_photo_image(user["id"], self.photo_img)
            except AppError:
                pass
        self.reset()
        self.info("msg_registered")
        self.app.login_as(user)


# ====================================================================== patient pages
class PHomePage(Page):
    def build(self, box):
        p = self.sys.patients.get(self.app.user["patient_id"])
        hero = Card(box, bg=PRIMARY, pad=18)
        self.put(box, hero, 14)
        r = tk.Frame(hero.body, bg=PRIMARY)
        r.pack(fill="x")
        Avatar(r, initials(p["name"]), 64, color=PRIMARY_DARK, photo=self.sys.photos.for_user(self.app.user["id"])).pack(side="left", padx=(0, S(14)))
        c = tk.Frame(r, bg=PRIMARY)
        c.pack(side="left", fill="x", expand=True)
        Lbl(c, self.t("hello", name=p["name"].split()[0]), 24, True, ON, bg=PRIMARY).pack(fill="x")
        Lbl(c, self.t("app_sub"), 15, False, "#d5eef0", bg=PRIMARY).pack(fill="x")
        self.section(box, "next_appt")
        nxt = self.sys.booking.for_patient(p["id"])
        if nxt:
            self.put(box, self.appt_card(box, nxt[0], lambda a=nxt[0]: BookingDetailDialog(self.app, a["id"], self.resched, self.cancel, self.refresh).open()), 14)
        else:
            c = Card(box)
            self.put(box, c, 14)
            Lbl(c.body, self.t("none_next"), 16, False, MUTED, bg=WHITE).pack(fill="x", pady=(0, S(10)))
            Btn(c.body, self.t("nav_book"), lambda: self.app.go("pbook"), color=ACCENT, icon="calendar-plus").pack(fill="x")
        tiles = tk.Frame(box, bg=BG)
        self.put(box, tiles, 14)
        for i, (icon, key, scr, col) in enumerate((("calendar-plus", "nav_book", "pbook", ACCENT), ("calendar-check", "nav_appts", "pappts", PRIMARY))):
            tiles.columnconfigure(i, weight=1, uniform="t")
            t = Card(tiles, bg=col, pad=16)
            t.grid(row=0, column=i, sticky="ew", padx=S(5))
            tk.Label(t.body, image=icon_image(icon, S(44), ON), bg=col).pack()
            Lbl(t.body, self.t(key), 17, True, ON, bg=col, anchor="center").pack(fill="x", pady=(S(4), 0))
            bind_click(t, lambda s=scr: self.app.go(s))
        waits = self.sys.waiting.entries(p["id"])
        if waits:
            self.section(box, "waiting_for")
            for w in waits:
                self.wait_card(box, w)

    def wait_card(self, box, w):
        c = Card(box)
        self.put(box, c, 12)
        self.doctor_head(c.body, name=w["doctor_name"], photo=w["doctor_photo"], text=f"{w['doctor_name']}\n{w['date']}", bg=WHITE)
        slot = self.sys.waiting.slot_for_patient(w)
        if slot:
            Lbl(c.body, self.t("slot_ready"), 15, True, GREEN, bg=WHITE).pack(fill="x", pady=S(6))
            Btn(c.body, self.t("book_slot", time=slot), lambda: self.take(w, slot), color=GREEN).pack(fill="x")

    def take(self, w, slot):
        if self.guard(lambda: self.sys.waiting.accept(w["doctor_id"], w["date"], slot, w)):
            self.info("msg_booked", doctor=w["doctor_name"], date=w["date"], time=slot)
            self.refresh()


class PBookPage(Page):
    """The patient does NOT choose a doctor first.  Steps: 1) problem  2) date  3) pick a suitable doctor's time."""

    def reset(self):
        self.vals.clear()

    def build(self, box):
        sym = self.vals.get("sym")
        if not sym:
            return self.build_symptoms(box)
        g = self.sys.guide
        card = Card(box)
        self.put(box, card, 12)
        r = tk.Frame(card.body, bg=WHITE)
        r.pack(fill="x")
        Avatar(r, icon=SYM_ICON.get(sym, "stethoscope"), size=54).pack(side="left", padx=(0, S(12)))
        Btn(r, self.t("change"), lambda: self.set_sym(None), color=PRIMARY, outline=True, height=44, size=15, width=104).pack(side="right")
        mid = tk.Frame(r, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True)
        Lbl(mid, self.t("sym_" + sym), 18, True, DARK, bg=WHITE).pack(fill="x")
        Lbl(mid, ", ".join(self.app.tr.spec(x) for x in g.specialties(sym)), 14, False, MUTED, bg=WHITE).pack(fill="x")
        if g.is_urgent(sym):
            warn = Card(box, bg=TINT_RED)
            self.put(box, warn, 12)
            wr = tk.Frame(warn.body, bg=warn.cbg)
            wr.pack(fill="x")
            Avatar(wr, icon="alert", size=44, color=RED, bg=warn.cbg).pack(side="left", anchor="n", padx=(0, S(12)))
            Lbl(wr, self.t("urgent_warn"), 15, True, RED, bg=warn.cbg).pack(side="left", fill="x", expand=True)
        self.earliest_card(box, g, sym)
        self.section(box, "choose_date")
        cal = Calendar(box, self.app.tr, lambda iso: g.day_status(sym, iso), self.date_picked, selected=self.vals.get("date"),
                       view=self.vals.setdefault("_cal", {}))
        self.put(box, cal, 4)
        self.put(box, legend(box, self.app.tr), 12)
        day = self.vals.get("date")
        if not day:
            return self.text(box, self.t("pick_date_first"), 16, False, MUTED)
        self.section(box, "suitable_doctors")
        opts = g.options(sym, day)
        if not opts:
            return self.text(box, self.t("no_doctor_day"), 16, False, MUTED)
        for o in opts:
            self.doctor_card(box, o, day)
        if self.vals.get("time"):
            self.confirm_block(box, day)

    def earliest_card(self, box, g, sym):
        """Unique feature: shows the soonest free time of all suitable doctors in one tap."""
        e = g.earliest(sym)
        card = Card(box, bg=TINT)
        self.put(box, card, 12)
        Lbl(card.body, self.t("earliest_title"), 15, True, PRIMARY_TXT, bg=card.cbg).pack(fill="x")
        if not e:
            return Lbl(card.body, self.t("earliest_none"), 15, False, MUTED, bg=card.cbg).pack(fill="x", pady=(S(4), 0))
        Lbl(card.body, f"{e['doctor']['name']}\n{e['date']}    {e['time']}", 18, True, DARK, bg=card.cbg).pack(fill="x", pady=(S(4), S(8)))
        Btn(card.body, self.t("earliest_use"), lambda: self.use_earliest(e), color=PRIMARY, icon="flash", height=48, size=16).pack(fill="x")

    def use_earliest(self, e):
        self.vals["date"], self.vals["doctor_id"], self.vals["time"] = e["date"], e["doctor"]["id"], e["time"]
        d = date.fromisoformat(e["date"])
        self.vals.setdefault("_cal", {})["ym"] = (d.year, d.month)      # calendar shows the month of that date
        self.refresh(keep=True)

    # ---- step 1
    def build_symptoms(self, box):
        self.text(box, self.t("sym_title"), 26, True, PRIMARY_TXT, pady=2)
        self.text(box, self.t("sym_sub"), 16, False, MUTED, pady=14)
        grid = tk.Frame(box, bg=BG)
        self.put(box, grid, 10)
        for c in range(2):
            grid.columnconfigure(c, weight=1, uniform="sym")
        for i, key in enumerate(self.sys.guide.keys()):
            card = Card(grid, pad=12, radius=16)
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=S(5), pady=S(5))
            tk.Label(card.body, image=icon_image(SYM_ICON.get(key, "stethoscope"), S(44), PRIMARY), bg=WHITE).pack(pady=(S(4), S(6)))
            Lbl(card.body, self.t("sym_" + key), 15, True, DARK, bg=WHITE, anchor="center", justify="center").pack(fill="x")
            bind_click(card, lambda k=key: self.set_sym(k))

    def set_sym(self, key):
        self.vals.clear()
        if key:
            self.vals["sym"] = key
        self.refresh()

    def date_picked(self, iso):
        self.vals["date"] = iso
        for k in ("time", "doctor_id"):
            self.vals.pop(k, None)
        self.refresh(keep=True)

    # ---- step 3
    def doctor_card(self, box, o, day):
        d = o["doctor"]
        card = Card(box)
        self.put(box, card, 12)
        r = tk.Frame(card.body, bg=WHITE)
        r.pack(fill="x", pady=(0, S(8)))
        Avatar(r, initials(d["name"]), 52, photo=DoctorManager.photo_file(d["photo"])).pack(side="left", padx=(0, S(12)))
        Chip(r, self.t("free_n", n=o["free"]) if o["free"] else self.t("full_label"), GREEN if o["free"] else ACCENT, bg=WHITE).pack(side="right")
        mid = tk.Frame(r, bg=WHITE)
        mid.pack(side="left", fill="x", expand=True)
        Lbl(mid, d["name"], 18, True, DARK, bg=WHITE).pack(fill="x")
        Lbl(mid, self.app.tr.spec(d["specialty"]), 14, False, MUTED, bg=WHITE).pack(fill="x")
        if d["qualification"]:
            Lbl(mid, d["qualification"], 13, False, MUTED, bg=WHITE).pack(fill="x")
        if d["license"]:
            Lbl(mid, f"{self.t('license')}: {d['license']}", 13, False, MUTED, bg=WHITE).pack(fill="x")
        sel = self.vals.get("time") if self.vals.get("doctor_id") == d["id"] else None
        slot_grid(card.body, o["slots"], sel, lambda t, did=d["id"]: self.slot_picked(did, t)).pack(fill="x")
        if not o["free"]:
            Btn(card.body, self.t("join_wait"), lambda did=d["id"]: self.join_wait(did), color=ACCENT, icon="account-clock",
                height=48, size=16).pack(fill="x", pady=(S(8), 0))

    def slot_picked(self, did, t):
        self.vals["doctor_id"], self.vals["time"] = did, t
        self.refresh(keep=True)

    def confirm_block(self, box, day):
        v = self.vals
        d = self.sys.doctors.get(v["doctor_id"])
        self.section(box, "your_pick_is")
        card = Card(box, bg=TINT)
        self.put(box, card, 12)
        self.doctor_head(card.body, name=d["name"], photo=d["photo"], text=f"{d['name']}\n{self.app.tr.spec(d['specialty'])}",
                         size=60, bg=TINT, color=PRIMARY_TXT)
        Lbl(card.body, f"{day}    {v['time']}", 20, True, DARK, bg=TINT).pack(fill="x", pady=(S(10), 0))
        self.field(box, "reason", "reason")
        self.btn(box, self.t("book_now"), self.book, GREEN, icon="check", translate=False, height=60)

    def book(self):
        v = self.vals
        pid = self.app.user["patient_id"]
        if self.guard(lambda: self.sys.booking.book(pid, v.get("doctor_id"), v.get("date"), v.get("time"), v.get("reason"))):
            d = self.sys.doctors.get(v["doctor_id"])
            self.info("msg_booked", doctor=d["name"], date=v["date"], time=v["time"])
            self.reset()
            self.app.go("pappts")

    def join_wait(self, did):
        if self.guard(lambda: self.sys.waiting.add(self.app.user["patient_id"], did, self.vals.get("date"))):
            self.info("msg_wait_added")


class PApptsPage(Page):
    tab = "upcoming"

    def build(self, box):
        pid = self.app.user["patient_id"]
        self.tabs(box, ("upcoming", "history"), self.tab, self.set_tab)
        if self.tab == "upcoming":
            for w in self.sys.waiting.entries(pid):
                c = Card(box)
                self.put(box, c, 12)
                self.doctor_head(c.body, name=w["doctor_name"], photo=w["doctor_photo"],
                                 text=f"{self.t('waiting_for')}\n{w['doctor_name']}   {w['date']}", bg=WHITE)
                slot = self.sys.waiting.slot_for_patient(w)
                r = tk.Frame(c.body, bg=WHITE)
                r.pack(fill="x", pady=(S(8), 0))
                if slot:
                    Lbl(c.body, self.t("slot_ready"), 15, True, GREEN, bg=WHITE).pack(fill="x", before=r)
                    r.columnconfigure(0, weight=1)
                    Btn(r, self.t("book_slot", time=slot), lambda w=w, s=slot: self.take(w, s), color=GREEN, height=48, size=16).grid(row=0, column=0, sticky="ew", padx=S(3))
                r.columnconfigure(1, weight=1)
                Btn(r, self.t("leave_wait"), lambda w=w: self.leave(w), color=RED, outline=True, height=48, size=16).grid(row=0, column=1, sticky="ew", padx=S(3))
        rows = self.sys.booking.for_patient(pid, upcoming=self.tab == "upcoming")
        rows = self.sorting(box, [("date", "sort_date", "num"), ("doctor", "sort_doctor", "text")],
                            {"date": lambda r: r["date"] + r["time"], "doctor": lambda r: r["doctor_name"].lower()},
                            rows, "date", default_desc=self.tab == "history")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for a in rows:
            if self.tab == "history":
                self.put(box, self.appt_card(box, a, lambda a=a: self.show(a)), 12)
                continue
            self.put(box, self.appt_card(box, a, lambda a=a: self.show(a)), 12)

    def show(self, a):
        BookingDetailDialog(self.app, a["id"], self.resched, self.cancel, self.refresh).open()

    def tabs(self, box, keys, current, cb):
        r = tk.Frame(box, bg=BG)
        for i, k in enumerate(keys):
            r.columnconfigure(i, weight=1, uniform="tab")
            Btn(r, self.t(k), lambda k=k: cb(k), color=PRIMARY, outline=current != k, height=48, size=16).grid(row=0, column=i, sticky="ew", padx=S(4))
        self.put(box, r, 14)

    def set_tab(self, k):
        self.tab = k
        self.vals.pop("_sort", None)
        self.refresh()

    def leave(self, w):
        self.sys.waiting.remove(w["id"])
        self.refresh()

    def take(self, w, slot):
        if self.guard(lambda: self.sys.waiting.accept(w["doctor_id"], w["date"], slot, w)):
            self.info("msg_booked", doctor=w["doctor_name"], date=w["date"], time=slot)
            self.refresh()


class PProfilePage(Page):
    def build(self, box):
        p = self.sys.patients.get(self.app.user["patient_id"])
        card = Card(box)
        self.put(box, card, 14)
        self.photo_block(card.body, self.app.user["id"], p["name"])
        Lbl(card.body, p["name"], 21, True, DARK, bg=WHITE).pack(fill="x", pady=(S(12), 0))
        Lbl(card.body, "@" + self.app.user["username"], 15, False, MUTED, bg=WHITE).pack(fill="x", pady=(0, S(8)))
        for icon, val in (("card-account-details", fmt("ic", p["ic"])), ("cake-variant", p["dob"]), ("gender-male-female", self.t(p["gender"]))):
            r = tk.Frame(card.body, bg=WHITE)
            r.pack(fill="x", pady=S(4))
            tk.Label(r, image=icon_image(icon, S(24), PRIMARY), bg=WHITE).pack(side="left", padx=(0, S(12)))
            Lbl(r, val, 17, False, DARK, bg=WHITE).pack(side="left")
        self.vals.setdefault("pname", p["name"])
        self.vals.setdefault("pphone", fmt("phone", p["phone"]))
        self.vals.setdefault("pemerg", fmt("phone", p["emergency"] or ""))
        self.section(box, "edit_profile")
        self.field(box, "pname", "name")
        self.field(box, "pphone", "phone")
        self.field(box, "pemerg", "emergency", kind="phone")

        def save():
            v = self.vals
            if self.guard(lambda: self.sys.patients.update(p["id"], p["ic"], v.get("pname"), v.get("pphone"), p["dob"], p["gender"], v.get("pemerg", ""))):
                self.info("msg_saved")
                self.refresh(keep=True)
        self.btn(box, "save", save, GREEN)
        Space(box, 8).pack()
        self.account_section(box)
        Space(box, 8).pack()
        self.btn(box, self.t("m_logout"), self.app.ask_logout, RED, outline=True, icon="logout", translate=False)


# ====================================================================== admin pages
class ADashPage(Page):
    def build(self, box):
        st = self.sys.booking.stats()
        hero = Card(box, bg=PRIMARY, pad=18)
        self.put(box, hero, 14)
        r = tk.Frame(hero.body, bg=PRIMARY)
        r.pack(fill="x")
        Avatar(r, "A", 60, color=PRIMARY_DARK, photo=self.sys.photos.for_user(self.app.user["id"]), icon="shield-account").pack(side="left", padx=(0, S(14)))
        c = tk.Frame(r, bg=PRIMARY)
        c.pack(side="left", fill="x", expand=True)
        Lbl(c, self.t("admin_name"), 24, True, ON, bg=PRIMARY).pack(fill="x")
        today = date.today()
        lang = self.app.tr.lang
        Lbl(c, f"{today.isoformat()}   {WEEKDAYS[lang][today.weekday()]}", 15, False, "#d5eef0", bg=PRIMARY).pack(fill="x")
        tiles = [("account-group", "st_patients", st["patients"], BLUE, "apatients"), ("doctor", "st_doctors", st["doctors"], GREEN, "adoctors"),
                 ("calendar-check", "st_today", st["today"], PRIMARY, "aappts"), ("account-clock", "st_wait", st["waiting"], ACCENT, "await")]
        grid = tk.Frame(box, bg=BG)
        self.put(box, grid, 8)
        for c_ in range(2):
            grid.columnconfigure(c_, weight=1, uniform="t")
        for i, (icon, key, n, col, scr) in enumerate(tiles):
            t = Card(grid, bg=col, pad=14)
            t.grid(row=i // 2, column=i % 2, sticky="ew", padx=S(5), pady=S(5))
            row = tk.Frame(t.body, bg=col)
            row.pack(fill="x")
            tk.Label(row, image=icon_image(icon, S(38), ON), bg=col).pack(side="left", padx=(0, S(10)))
            cc = tk.Frame(row, bg=col)
            cc.pack(side="left", fill="x", expand=True)
            Lbl(cc, str(n), 30, True, ON, bg=col).pack(fill="x")
            Lbl(cc, self.t(key), 14, False, ON, bg=col).pack(fill="x")
            bind_click(t, lambda s=scr: self.app.go(s))
        Space(box, 8).pack()
        self.btn(box, self.t("new_appt"), lambda: AppointmentDialog(self.app, on_done=self.refresh).open(), ACCENT, icon="plus", translate=False, height=58)
        self.section(box, "today_list")
        rows = self.sys.booking.search("today")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for a in rows:
            self.put(box, self.appt_card(box, a, lambda a=a: AppointmentDetailDialog(self.app, a["id"], self.refresh).open()), 12)


class AApptsPage(PApptsPage):
    scope = "upcoming"

    def build(self, box):
        self.tabs(box, ("today", "upcoming", "all"), self.scope, self.set_scope)
        self.field(box, "q", "search_appt", on_submit=self.refresh)
        self.btns(box, [("search", self.refresh, PRIMARY, True, "magnify"), ("add", lambda: AppointmentDialog(self.app, on_done=self.refresh).open(), ACCENT, False, "plus")])
        rows = self.sys.booking.search(self.scope, self.vals.get("q", ""))
        rows = self.sorting(box, [("date", "sort_date", "num"), ("patient", "sort_patient", "text"), ("doctor", "sort_doctor", "text"),
                                  ("no", "sort_no", "num")],
                            {"date": lambda r: r["date"] + r["time"], "patient": lambda r: r["patient_name"].lower(),
                             "doctor": lambda r: r["doctor_name"].lower(), "no": lambda r: r["id"]}, rows, "date")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for a in rows[:80]:
            self.put(box, self.appt_card(box, a, lambda a=a: AppointmentDetailDialog(self.app, a["id"], self.refresh).open()), 12)

    def set_scope(self, k):
        self.scope = k
        self.vals.pop("_sort", None)
        self.refresh()


class APatientsPage(Page):
    def build(self, box):
        self.field(box, "q", "search_hint", on_submit=self.refresh)
        self.btns(box, [("search", self.refresh, PRIMARY, True, "magnify"), ("add", lambda: PatientDialog(self.app, on_done=self.refresh).open(), ACCENT, False, "account-plus")])
        rows = self.sys.patients.search(self.vals.get("q", ""))
        rows = self.sorting(box, [("name", "sort_name", "text"), ("ic", "sort_ic", "num"), ("dob", "sort_dob", "num"), ("no", "sort_no", "num")],
                            {"name": lambda r: r["name"].lower(), "ic": lambda r: r["ic"], "dob": lambda r: r["dob"],
                             "no": lambda r: r["id"]}, rows, "name")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for p in rows[:100]:
            c = self.person_card(box, p["name"], p["name"], f"{fmt('ic', p['ic'])}   {fmt('phone', p['phone'])}",
                                 lambda p=p: PatientDialog(self.app, p, self.refresh).open(), photo=self.sys.photos.for_patient(p["id"]))
            self.put(box, c, 12)


class ADoctorsPage(Page):
    def build(self, box):
        self.field(box, "q", "search_doc", on_submit=self.refresh)
        r = tk.Frame(box, bg=BG)
        r.columnconfigure((0, 1), weight=1, uniform="b")
        Btn(r, self.t("search"), self.refresh, color=PRIMARY, outline=True, icon="magnify", height=56).grid(row=0, column=0, sticky="ew", padx=S(4))
        Btn(r, self.t("add"), lambda: DoctorDialog(self.app, on_done=self.refresh).open(), color=ACCENT, icon="plus", height=56).grid(row=0, column=1, sticky="ew", padx=S(4))
        on = bool(self.vals.get("f_spec") or self.vals.get("f_active") is not None)
        Btn(r, "", self.open_filter, color=PRIMARY if on else GREY, outline=not on, icon="dots-vertical", height=56, width=64).grid(row=0, column=2, padx=S(4))
        self.put(box, r, 10)
        spec, act = self.vals.get("f_spec"), self.vals.get("f_active")
        if on:
            parts = ([self.app.tr.spec(spec)] if spec else []) + ([self.t("active" if act else "inactive")] if act is not None else [])
            self.put(box, Btn(box, self.t("filter_on", x=" + ".join(parts)) + "   ✕", self.clear_filter, color=PRIMARY, height=46, size=15), 10)
        rows = self.sys.doctors.all(text=self.vals.get("q", ""))
        rows = [d for d in rows if (not spec or d["specialty"] == spec) and (act is None or d["active"] == act)]
        rows = self.sorting(box, [("name", "sort_name", "text"), ("spec", "sort_spec", "text"), ("no", "sort_no", "num")],
                            {"name": lambda r: r["name"].lower(), "spec": lambda r: r["specialty"].lower() + r["name"].lower(),
                             "no": lambda r: r["id"]}, rows, "name")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for d in rows:
            c = self.person_card(box, d["name"], d["name"], f"{self.app.tr.spec(d['specialty'])}   {fmt('phone', d['phone'] or '')}",
                                 lambda d=d: DoctorDialog(self.app, d, self.refresh).open(), color=PRIMARY if d["active"] else GREY,
                                 photo=DoctorManager.photo_file(d["photo"]))
            self.put(box, c, 12)

    def open_filter(self):
        DoctorFilterDialog(self.app, self.vals, lambda: self.refresh()).open()

    def clear_filter(self):
        self.vals.pop("f_spec", None)
        self.vals.pop("f_active", None)
        self.refresh()


class ASchedPage(Page):
    def build(self, box):
        docs = [(d["id"], f"{d['name']} - {self.app.tr.spec(d['specialty'])}") for d in self.sys.doctors.all(active_only=True)]
        self.section(box, "sched_for")
        self.pick(box, "doctor", None, docs, placeholder=self.t("choose_doctor"), on_pick=lambda v: self.refresh(keep=False))
        did = self.vals.get("doctor")
        if not did:
            return
        self.doctor_head(box, did, pady=12)
        self.section(box, "choose_date")
        cal = Calendar(box, self.app.tr, lambda iso: "free" if self.sys.schedules.has_schedule(did, iso) else None,
                       lambda iso: self.vals.__setitem__("date", iso), selected=self.vals.get("date"), any_future=True,
                       view=self.vals.setdefault("_cal", {}))
        self.put(box, cal, 12)
        for k, dflt in (("start", "09:00"), ("end", "12:00"), ("slot", "30"), ("weeks", "1")):
            self.vals.setdefault(k, dflt)
        self.pick(box, "start", "start", [(x, x) for x in TIMES])
        self.pick(box, "end", "end", [(x, x) for x in TIMES])
        self.pick(box, "slot", "slot_min", [(x, x) for x in ("10", "15", "20", "30", "45", "60")])
        self.pick(box, "weeks", "repeat", [(x, x) for x in ("1", "2", "4", "8")])
        self.btn(box, self.t("add_sched"), self.add, GREEN, icon="plus", translate=False)
        self.section(box, "sched_list")
        rows = self.sys.schedules.for_doctor(did)
        rows = self.sorting(box, [("date", "sort_date", "num"), ("time", "sort_time", "num")],
                            {"date": lambda r: r["date"] + r["start"], "time": lambda r: r["start"] + r["date"]}, rows, "date")
        if not rows:
            self.text(box, self.t("no_schedule"), 16, False, MUTED)
        for s in list(rows)[:40]:
            booked = self.sys.db.one("SELECT COUNT(*) FROM appointments WHERE doctor_id=? AND date=? AND status='booked' AND time>=? AND time<?",
                                     (did, s["date"], s["start"], s["end"]))[0]
            c = Card(box, pad=14)
            self.put(box, c, 10)
            r = tk.Frame(c.body, bg=WHITE)
            r.pack(fill="x")
            dl = tk.Label(r, image=icon_image("delete", S(30), RED), bg=WHITE, cursor="hand2")
            dl.pack(side="right", padx=S(6))
            dl.bind("<ButtonRelease-1>", lambda e, s=s: self.delete(s))
            Lbl(r, f"{s['date']}\n{s['start']} - {s['end']}   ({s['slot_min']} {self.t('min')})   {self.t('booked_count', n=booked)}", 16, False, DARK,
                bg=WHITE).pack(side="left", fill="x", expand=True)

    def add(self):
        v = self.vals
        res = {}

        def go():
            res["n"] = self.sys.schedules.add_weekly(v.get("doctor"), v.get("date"), v["start"], v["end"], v["slot"], v["weeks"])
        if self.guard(go):
            self.info("sched_added", n=res["n"])
            self.refresh(keep=True)

    def delete(self, s):
        if self.guard(lambda: self.sys.schedules.delete(s["id"])):
            self.refresh(keep=True)


class AWaitPage(Page):
    def build(self, box):
        self.section(box, "m_wait")
        rows = self.sys.waiting.entries()
        rows = self.sorting(box, [("no", "sort_no", "num"), ("date", "sort_date", "num"), ("patient", "sort_patient", "text"),
                                  ("doctor", "sort_doctor", "text")],
                            {"no": lambda r: r["id"], "date": lambda r: r["date"], "patient": lambda r: r["patient_name"].lower(),
                             "doctor": lambda r: r["doctor_name"].lower()}, rows, "no")
        if not rows:
            self.text(box, self.t("no_data"), 16, False, MUTED)
        for w in rows:
            c = Card(box)
            self.put(box, c, 12)
            self.doctor_head(c.body, name=w["doctor_name"], photo=w["doctor_photo"],
                             text=f"{w['patient_name']}   {fmt('phone', w['phone'])}\n{w['doctor_name']}   {w['date']}", bg=WHITE)
            r = tk.Frame(c.body, bg=WHITE)
            r.pack(fill="x", pady=(S(10), 0))
            r.columnconfigure((0, 1), weight=1, uniform="b")
            Btn(r, self.t("offer_slot"), lambda w=w: self.offer(w), color=GREEN, height=48, size=16).grid(row=0, column=0, sticky="ew", padx=S(3))
            Btn(r, self.t("remove"), lambda w=w: self.remove(w), color=RED, outline=True, height=48, size=16).grid(row=0, column=1, sticky="ew", padx=S(3))

    def offer(self, w):
        sug = self.sys.waiting.suggestion(w["doctor_id"], w["date"])
        if not sug:
            return self.info("msg_no_slot")
        time, nxt = sug
        text = self.t("msg_slot_free", date=w["date"], time=time, patient=nxt["patient_name"], phone=fmt("phone", nxt["phone"]))

        def yes():
            if self.guard(lambda: self.sys.waiting.accept(w["doctor_id"], w["date"], time, nxt)):
                self.info("msg_saved")
                self.refresh()
        self.app.confirm(text, yes)

    def remove(self, w):
        self.sys.waiting.remove(w["id"])
        self.refresh()


class ASettingsPage(Page):
    def build(self, box):
        self.text(box, self.t("m_settings"), 24, True, PRIMARY_TXT, pady=12)
        self.photo_block(box, self.app.user["id"], "A", 80)
        Space(box, 14).pack()
        self.account_section(box)
        Space(box, 8).pack()
        self.btn(box, self.t("m_logout"), self.app.ask_logout, RED, outline=True, icon="logout", translate=False)


# ====================================================================== filter, camera, picture editor, notifications
class DoctorFilterDialog(Dialog):
    """Three-dot menu of the Doctors tab: pick the type of doctor (and status) instead of typing it."""

    def __init__(self, app, vals, on_done):
        super().__init__(app, app.tr.t("filter_title"), h=820)
        self.target, self.on_done = vals, on_done

    def radio(self, box, label, selected, cmd):
        row = tk.Frame(box, bg=WHITE, cursor="hand2")
        row.pack(fill="x", pady=S(3))
        tk.Label(row, image=icon_image("radiobox-marked" if selected else "circle-outline", S(28), PRIMARY if selected else FAINT),
                 bg=WHITE).pack(side="left", padx=(S(14), S(12)), pady=S(11))
        Lbl(row, label, 17, selected, PRIMARY_TXT if selected else DARK, bg=WHITE, wrap=False).pack(side="left")
        bind_click(row, cmd)

    def build(self, box):
        v = self.target
        counts = {}
        for d in self.app.system.doctors.all():
            counts[d["specialty"]] = counts.get(d["specialty"], 0) + 1
        specs = sorted(set(SPECIALTIES) | set(counts), key=lambda x: self.app.tr.spec(x).lower())
        self.section(box, "filter_type")
        self.radio(box, f"{self.t('filter_all')} ({sum(counts.values())})", not v.get("f_spec"), lambda: self.set("f_spec", None))
        for sp in specs:
            self.radio(box, f"{self.app.tr.spec(sp)} ({counts.get(sp, 0)})", v.get("f_spec") == sp, lambda sp=sp: self.set("f_spec", sp))
        Space(box, 8).pack()
        self.section(box, "filter_status")
        for val, key in ((None, "filter_any"), (1, "active"), (0, "inactive")):
            self.radio(box, self.t(key), v.get("f_active") == val, lambda val=val: self.set("f_active", val))
        Space(box, 10).pack()
        self.btn(box, "filter_show", self.apply, GREEN, icon="check")
        self.btn(box, "filter_clear", self.clear, GREY, outline=True, icon="filter-off")

    def set(self, key, val):
        self.target[key] = val
        self.refresh()

    def apply(self):
        self.close()
        self.on_done()

    def clear(self):
        self.target.pop("f_spec", None)
        self.target.pop("f_active", None)
        self.apply()


class CameraDialog(Dialog):
    """Live camera. Press the button to take the picture; it then opens the picture editor."""

    def __init__(self, app, on_confirm):
        super().__init__(app, app.tr.t("camera_title"), h=720)
        self.on_confirm, self.cam, self.last, self.job, self.running = on_confirm, None, None, None, False

    def start(self):
        cam = self.app.camera_factory()
        try:
            cam.open()
        except AppError as e:
            self.top.destroy()
            return self.app.popup(self.app.tr.t(e.key))
        self.cam = cam
        self.open()
        self.running = True
        self.tick()

    def build(self, box):
        self.video = tk.Label(box, bg="#111", width=1, height=1)
        self.video.pack(fill="x", pady=(0, S(10)))
        self.text(box, self.t("camera_hint"), 16, False, MUTED, anchor="center")
        self.btn(box, self.t("camera_take"), self.take, GREEN, icon="camera", translate=False, height=62)
        self.btn(box, "cancel", self.close, GREY, outline=True)

    def tick(self):
        if not self.running:
            return
        img = self.cam.read()
        if img is not None:
            self.last = img
            self.photo = pil_fit(img, S(470))
            try:
                self.video.configure(image=self.photo, width=self.photo.width(), height=self.photo.height())
            except tk.TclError:
                return
        self.job = self.top.after(40, self.tick)

    def stop(self):
        self.running = False
        if self.job:
            try:
                self.top.after_cancel(self.job)
            except tk.TclError:
                pass
        if self.cam:
            self.cam.release()
            self.cam = None

    def close(self):
        self.stop()
        super().close()

    def take(self):
        img = self.last
        if img is None:
            return
        self.close()
        PhotoEditor(self.app, img, self.on_confirm, retake=lambda: CameraDialog(self.app, self.on_confirm).start()).open()


class PhotoEditor(Dialog):
    """Turn the picture 90° left or right, then confirm."""

    def __init__(self, app, img, on_confirm, retake=None):
        super().__init__(app, app.tr.t("edit_photo"), h=760)
        self.img, self.on_confirm, self.retake = img, on_confirm, retake

    def build(self, box):
        self.text(box, self.t("photo_hint"), 16, False, MUTED, anchor="center", pady=10)
        self.preview = pil_circle(ImageOps.fit(self.img, (512, 512)), S(250))
        lb = tk.Label(box, image=self.preview, bg=BG)
        lb.pack(pady=S(8))
        self.btns(box, [("rotate_left", lambda: self.turn(90), PRIMARY, True, "rotate-left"),
                        ("rotate_right", lambda: self.turn(-90), PRIMARY, True, "rotate-right")], pady=14)
        self.btn(box, "confirm", self.confirm, GREEN, icon="check", height=62)
        if self.retake:
            self.btn(box, "retake", self.again, ACCENT, outline=True, icon="camera")
        self.btn(box, "cancel", self.close, GREY, outline=True)

    def turn(self, deg):
        self.img = self.img.rotate(deg, expand=True)       # +90 = left, -90 = right
        self.refresh(keep=False)

    def confirm(self):
        if self.on_confirm(self.img) is not False:
            self.close()

    def again(self):
        self.close()
        self.retake()


NOTE_ICON = {"n_booked": ("calendar-check", GREEN), "n_changed": ("calendar-edit", ACCENT), "n_cancelled": ("calendar-remove", RED),
             "n_deleted": ("delete", RED), "n_done": ("check-circle", GREEN), "n_wait_added": ("account-clock", BLUE),
             "n_wait_removed": ("account-remove", RED), "n_slot_free": ("bell-ring", GREEN), "n_pass_changed": ("key-change", BLUE),
             "n_pass_reset": ("lock-reset", ACCENT), "n_reminder": ("alarm", ACCENT)}


class NotificationDialog(Dialog):
    """The bell: what changed in the patient's appointments, waiting list and password."""

    def __init__(self, app, on_done=None):
        super().__init__(app, app.tr.t("notif_title"), h=860)
        self.pid, self.on_done = app.user["patient_id"], on_done
        self.new_ids = {n["id"] for n in app.system.notes.for_patient(self.pid) if not n["seen"]}

    def open(self):
        super().open()
        self.app.system.notes.mark_read(self.pid)          # opened = read
        if self.on_done:
            self.on_done()

    def close(self):
        super().close()
        if self.on_done:
            self.on_done()

    def build(self, box):
        notes = self.app.system.notes.for_patient(self.pid)
        if not notes:
            self.text(box, self.t("notif_empty"), 17, False, MUTED, pady=20, anchor="center")
        for n in notes:
            icon, col = NOTE_ICON.get(n["key"], ("bell", PRIMARY))
            new = n["id"] in self.new_ids
            card = Card(box, bg=TINT if new else WHITE, pad=14)
            self.put(box, card, 10)
            row = tk.Frame(card.body, bg=card.cbg)
            row.pack(fill="x")
            Avatar(row, icon=icon, size=46, color=col, bg=card.cbg).pack(side="left", anchor="n", padx=(0, S(12)))
            mid = tk.Frame(row, bg=card.cbg)
            mid.pack(side="left", fill="x", expand=True)
            Lbl(mid, self.t(n["key"], **n["params"]), 16, new, DARK, bg=card.cbg).pack(fill="x")
            stamp = n["created"][:16]
            Lbl(mid, stamp + (f"   ● {self.t('notif_new')}" if new else ""), 13, False, MUTED, bg=card.cbg).pack(fill="x", pady=(S(4), 0))
        if notes:
            self.btn(box, "notif_clear", self.clear, RED, outline=True, icon="delete-sweep")
        self.btn(box, "close", self.close, GREY, outline=True)

    def clear(self):
        self.app.system.notes.clear(self.pid)
        self.new_ids = set()
        self.refresh(keep=False)
        if self.on_done:
            self.on_done()
