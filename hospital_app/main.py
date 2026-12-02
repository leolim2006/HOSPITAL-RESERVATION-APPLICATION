"""Hospital Appointment Scheduling and Management System  (Python + Tkinter, desktop)

Run:    py -3.13 main.py        (needs:  pip install pillow)
Admin login:    admin / admin123            (change it in Settings)
Test patients:  ali_hassan, siti_nur, ...   password  Patient@123
"""
import json
import os
import sys
import tkinter as tk

import screens as P
import fx
import tkui
from database import Database
from i18n import LANGS, Translator
from services import HospitalSystem
from camera import OpenCVCamera
from tkui import (ACCENT, BG, GREEN, GREY, PRIMARY, PRIMARY_DARK, PRIMARY_TXT, RED, WHITE, ON, BellButton, Btn, F, Lbl, S, icon_image)

HERE = os.path.dirname(os.path.abspath(__file__))

TITLES = {"welcome": "app_title", "plogin": "patient_login", "alogin": "admin_login", "register": "register", "phome": "nav_home",
          "pbook": "nav_book", "pappts": "nav_appts", "pprofile": "nav_profile", "adash": "nav_dash", "aappts": "nav_appts",
          "apatients": "nav_patients", "adoctors": "nav_doctors", "asched": "nav_sched", "await": "m_wait", "asettings": "m_settings"}
BACK_TO = {"plogin": "welcome", "alogin": "welcome", "register": "plogin"}
PATIENT_NAV = [("phome", "home", "nav_home"), ("pbook", "calendar-plus", "nav_book"),
               ("pappts", "calendar-check", "nav_appts"), ("pprofile", "account-circle", "nav_profile")]
ADMIN_NAV = [("adash", "view-dashboard", "nav_dash"), ("aappts", "calendar-check", "nav_appts"),
             ("apatients", "account-group", "nav_patients"), ("adoctors", "doctor", "nav_doctors"),
             ("asched", "calendar-clock", "nav_sched")]
CLASSES = {"welcome": P.WelcomePage, "plogin": P.PatientLoginPage, "alogin": P.AdminLoginPage, "register": P.RegisterPage,
           "phome": P.PHomePage, "pbook": P.PBookPage, "pappts": P.PApptsPage, "pprofile": P.PProfilePage,
           "adash": P.ADashPage, "aappts": P.AApptsPage, "apatients": P.APatientsPage, "adoctors": P.ADoctorsPage,
           "asched": P.ASchedPage, "await": P.AWaitPage, "asettings": P.ASettingsPage}


class HospitalApp(tk.Tk):
    user = None

    def __init__(self, db_path=None):
        super().__init__()
        tkui.init_look(self)
        self.settings_file = os.path.join(os.path.dirname(os.path.abspath(db_path)) if db_path else HERE, "settings.json")
        tkui.set_theme(self._load_setting("theme", "light"))      # saved light / dark choice
        self.title("Hospital Appointment System")
        self.configure(bg=tkui.WINBG)
        self.tr = Translator("en")
        self.system = HospitalSystem(Database(db_path or os.path.join(HERE, "hospital.db")), HERE)
        self.system.load_demo_data()
        self.camera_factory = OpenCVCamera          # tests can replace this
        self.bell_count = 0
        self.W = S(500)
        H = min(S(900), self.winfo_screenheight() - S(90))
        self.geometry(f"{self.W}x{H}+{max(0, (self.winfo_screenwidth() - self.W) // 2)}+10")
        self.minsize(S(400), S(560))
        try:
            self._icon = tkui.app_icon()
            self.iconphoto(True, self._icon)
        except Exception:
            pass
        self.bind("<Configure>", self._resize)
        self.bind("<Escape>", self._esc)
        self.current = None
        self.pages = {}
        self.slider = None
        self._build_shell()
        self.go("welcome")
        self.after(3000, self._poll)

    def _build_shell(self):
        """Create the window parts (top bar, pages, bottom menu). Called again when light/dark mode changes."""
        # the whole app sits in one column (phone-like) that is centred when the window is wide
        self.shell = tk.Frame(self, bg=BG)
        self.shell.place(relx=0.5, rely=0, relheight=1, anchor="n", width=min(self.winfo_width(), S(640)) if self.winfo_width() > 1 else self.W)
        self.bar = tk.Frame(self.shell, bg=PRIMARY, height=S(64))
        self.bar.pack(side="top", fill="x")
        self.bar.pack_propagate(False)
        self.nav = tk.Frame(self.shell, bg=WHITE, height=S(72))
        self.body = tk.Frame(self.shell, bg=BG)
        self.body.pack(side="top", fill="both", expand=True)
        tkui.install_wheel(self)
        self.slider = fx.Slider(self.body)
        old = self.pages
        self.pages = {n: c(self) for n, c in CLASSES.items()}
        for n, p in old.items():                       # keep everything the user already typed / chose
            new = self.pages[n]
            for k, v in p.__dict__.items():
                if k not in new.__dict__ and isinstance(v, (str, int, float, bool, type(None), dict, list, tuple)):
                    new.__dict__[k] = v
            new.vals.update(p.vals)

    # ------------------------------------------------ light / dark mode
    def _load_setting(self, key, default):
        try:
            with open(self.settings_file, encoding="utf-8") as f:
                return json.load(f).get(key, default)
        except Exception:
            return default

    def _save_setting(self, key, value):
        try:
            data = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, encoding="utf-8") as f:
                    data = json.load(f)
            data[key] = value
            with open(self.settings_file, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass                                       # the choice just will not be remembered

    def toggle_theme(self):
        self.set_theme("light" if tkui.THEME == "dark" else "dark")

    def set_theme(self, name):
        """Change the colours without losing anything: same screen, same typed text, same scroll position."""
        cur = self.current
        pos = self.pages[cur].sc.pos() if cur else 0
        tkui.set_theme(name)
        self._save_setting("theme", tkui.THEME)
        self.configure(bg=tkui.WINBG)
        self.shell.destroy()
        self._build_shell()
        self.current = cur
        page = self.pages[cur]
        page.pack(fill="both", expand=True)
        page.refresh(keep=True)
        self.build_bar()
        self.build_nav()
        self.update_idletasks()
        page.sc.restore(pos)

    def _resize(self, e):
        if e.widget is self:
            self.shell.place_configure(width=min(e.width, S(640)))

    def _esc(self, e):
        if self.current in BACK_TO and not self.user:
            self.go(BACK_TO[self.current])

    @property
    def is_admin(self):
        return bool(self.user and self.user["role"] == "admin")

    # ------------------------------------------------ navigation
    def _direction(self, old, new):
        """+1 = new page slides in from the right (going forward), -1 = from the left (going back)."""
        if old is None:
            return 1
        if BACK_TO.get(old) == new:
            return -1
        order = [n for n, _, _ in (ADMIN_NAV if self.is_admin else PATIENT_NAV)]
        if old in order and new in order:
            return 1 if order.index(new) > order.index(old) else -1
        return -1 if new == "welcome" else 1

    def go(self, name):
        self.slider.snap()
        old = self.current
        self.current = name
        page = self.pages[name]
        page.refresh()                                  # build first, so the slide shows the finished page
        self.build_bar()
        self.build_nav()
        if old is None or old == name:
            if old:
                self.pages[old].pack_forget()
            page.pack(fill="both", expand=True)
        else:
            self.slider.run(self.pages[old], page, self._direction(old, name))

    def refresh_all(self):
        self.build_bar()
        self.build_nav()
        self.pages[self.current].refresh(keep=True)       # same place on the page, new language

    def set_lang(self, code):
        self.tr.set_language(code)
        self.refresh_all()

    def build_bar(self):
        for c in self.bar.winfo_children():
            c.destroy()
        name = self.current
        if name in BACK_TO:
            b = tk.Label(self.bar, image=icon_image("arrow-left", S(30), ON), bg=PRIMARY, cursor="hand2")
            b.pack(side="left", padx=(S(14), 0))
            b.bind("<ButtonRelease-1>", lambda e: self.go(BACK_TO[name]))
        elif self.user:
            ph = self.system.photos.for_user(self.user["id"])
            av = P.Avatar(self.bar, self.user["username"][:1].upper(), 40, color=PRIMARY_DARK, photo=ph,
                          icon="shield-account" if self.is_admin and not ph else None, bg=PRIMARY)
            av.pack(side="left", padx=(S(14), 0))
        right = tk.Frame(self.bar, bg=PRIMARY)
        right.pack(side="right", padx=(0, S(10)))
        if self.is_admin:
            m = tk.Label(right, image=icon_image("dots-vertical", S(30), ON), bg=PRIMARY, cursor="hand2")
            m.pack(side="right", padx=S(4))
            m.bind("<ButtonRelease-1>", lambda e: self.admin_menu())
        if self.user and not self.is_admin:
            self.bell_count = self.system.notes.unread(self.user["patient_id"])
            BellButton(right, self.bell_count, self.open_bell, PRIMARY).pack(side="right", padx=(S(2), S(8)))
        for code in reversed(list(LANGS)):
            Btn(right, LANGS[code], lambda c=code: self.set_lang(c), color=ACCENT if code == self.tr.lang else "#ffe08a",
                height=40, size=14, width=48 if code == "zh" else 42, bg=PRIMARY, radius=12).pack(side="right", padx=S(3), pady=S(12))
        tg = tk.Label(right, image=icon_image("white-balance-sunny" if tkui.THEME == "dark" else "weather-night", S(28), ON),
                      bg=PRIMARY, cursor="hand2")
        tg.pack(side="right", padx=(S(2), S(8)))
        tg.bind("<ButtonRelease-1>", lambda e: self.toggle_theme())
        Lbl(self.bar, self.tr.t(TITLES.get(name, "app_title")), 21, True, ON, bg=PRIMARY, wrap=False).pack(side="left", padx=S(12), fill="x", expand=True)

    def build_nav(self):
        for c in self.nav.winfo_children():
            c.destroy()
        if not self.user:
            self.nav.pack_forget()
            return
        self.nav.pack(side="bottom", fill="x", before=self.body)
        self.nav.pack_propagate(False)
        tk.Frame(self.nav, bg=tkui.BORDER, height=1).pack(side="top", fill="x")
        items = ADMIN_NAV if self.is_admin else PATIENT_NAV
        row = tk.Frame(self.nav, bg=WHITE)
        row.pack(fill="both", expand=True)
        for i, (scr, icon, key) in enumerate(items):
            row.columnconfigure(i, weight=1, uniform="nav")
            on = scr == self.current
            col = PRIMARY if on else tkui.INACTIVE
            it = tk.Frame(row, bg=WHITE, cursor="hand2")
            it.grid(row=0, column=i, sticky="nsew")
            tk.Label(it, image=icon_image(icon, S(30), col), bg=WHITE).pack(pady=(S(8), 0))
            Lbl(it, self.tr.t(key), 12, on, col, bg=WHITE, anchor="center", wrap=False).pack()
            tkui.bind_click(it, lambda s=scr: self.go(s))

    # ------------------------------------------------ notifications (bell)
    def open_bell(self):
        P.NotificationDialog(self, on_done=self.build_bar).open()

    def _poll(self):
        """Update the red number when something changed in the background."""
        try:
            if self.user and not self.is_admin and self.system.notes.unread(self.user["patient_id"]) != self.bell_count:
                self.build_bar()
        finally:
            self.after(3000, self._poll)

    # ------------------------------------------------ session
    def login_as(self, user):
        self.user = user
        for p in self.pages.values():
            p.vals.clear()
        self.go("adash" if self.is_admin else "phome")

    def ask_logout(self):
        self.confirm(self.tr.t("msg_confirm_logout"), self.logout)

    def logout(self):
        self.user = None
        for p in self.pages.values():
            p.vals.clear()
            if hasattr(p, "reset"):
                p.reset()
        self.go("welcome")

    # ------------------------------------------------ popups
    def _modal(self, build, w=380):
        parent = self.grab_current() or self
        top = tk.Toplevel(parent)
        top.withdraw()
        top.overrideredirect(False)
        top.configure(bg=tkui.SCROLL)
        top.transient(self)
        top.title("")
        top.resizable(False, False)
        holder = tk.Frame(top, bg=WHITE)
        holder.pack(padx=1, pady=1, fill="both", expand=True)
        inner = tk.Frame(holder, bg=WHITE)
        inner.pack(padx=S(22), pady=S(22))
        prev = self.grab_current()

        def close():
            try:
                top.grab_release()
            except tk.TclError:
                pass
            top.destroy()
            if prev is not None:
                try:
                    prev.grab_set()
                except tk.TclError:
                    pass
        build(inner, close)
        top.update_idletasks()
        W = S(w)
        H = top.winfo_reqheight()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - W) // 2)
        y = self.winfo_rooty() + max(20, (self.winfo_height() - H) // 3)
        top.geometry(f"{W}x{H}+{x}+{y}")
        top.deiconify()
        try:
            top.wait_visibility()
            top.grab_set()
        except tk.TclError:
            pass
        top.lift()
        fx.fade_in(top)
        top.protocol("WM_DELETE_WINDOW", close)

    def _msg(self, text, buttons):
        def build(inner, close):
            lb = Lbl(inner, text, 18, False, tkui.DARK, bg=WHITE, anchor="center", justify="center", wrap=False)
            lb.configure(wraplength=S(330))
            lb.pack(fill="x", pady=(0, S(18)))
            row = tk.Frame(inner, bg=WHITE)
            row.pack(fill="x")
            for i, (label, color, cb) in enumerate(buttons):
                row.columnconfigure(i, weight=1, uniform="b")

                def press(cb=cb):
                    close()
                    if cb:
                        cb()
                Btn(row, label, press, color=color, height=50, size=17).grid(row=0, column=i, sticky="ew", padx=S(4))
        self._modal(build)

    def popup(self, text):
        self._msg(text, [(self.tr.t("ok"), PRIMARY, None)])

    def confirm(self, text, on_yes):
        self._msg(text, [(self.tr.t("yes"), GREEN, on_yes), (self.tr.t("no"), GREY, None)])

    def photo_source_menu(self, on_file, on_camera):
        def build(inner, close):
            Lbl(inner, self.tr.t("photo_source"), 20, True, PRIMARY_TXT, bg=WHITE, anchor="center").pack(fill="x", pady=(0, S(14)))
            for icon, key, cb in (("image", "from_files", on_file), ("camera", "take_photo", on_camera)):
                def press(cb=cb):
                    close()
                    cb()
                Btn(inner, self.tr.t(key), press, color=PRIMARY, outline=True, icon=icon, height=56, size=17).pack(fill="x", pady=S(5))
            Btn(inner, self.tr.t("cancel"), close, color=GREY, height=50).pack(fill="x", pady=(S(8), 0))
        self._modal(build, w=420)

    def admin_menu(self):
        def build(inner, close):
            Lbl(inner, self.tr.t("menu"), 20, True, PRIMARY_TXT, bg=WHITE, anchor="center").pack(fill="x", pady=(0, S(14)))
            for icon, key, cb, col in (("account-clock", "m_wait", lambda: self.go("await"), PRIMARY),
                                       ("cog", "m_settings", lambda: self.go("asettings"), PRIMARY),
                                       ("logout", "m_logout", self.ask_logout, RED)):
                def press(cb=cb):
                    close()
                    cb()
                Btn(inner, self.tr.t(key), press, color=col, outline=True, icon=icon, height=54).pack(fill="x", pady=S(5))
            Btn(inner, self.tr.t("close"), close, color=GREY, height=50).pack(fill="x", pady=(S(8), 0))
        self._modal(build)


def main():
    try:
        from ctypes import windll          # sharp text on Windows
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    HospitalApp().mainloop()


if __name__ == "__main__":
    main()
