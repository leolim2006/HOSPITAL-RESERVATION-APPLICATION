"""Look-and-feel widgets for the Tkinter app: rounded buttons, cards, labelled text boxes,
drop-down, calendar, time-slot chips, avatar. Rounded shapes are drawn with Pillow (smooth edges)."""
import calendar as pycal
import os
import time
import tkinter as tk
from datetime import date
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

import fx
from i18n import MONTHS, WEEKDAYS
from icons import ICONS

HERE = os.path.dirname(os.path.abspath(__file__))
MDI = os.path.join(HERE, "fonts", "materialdesignicons.ttf")

ON = "#ffffff"                      # text and icons on coloured buttons / bars (never changes)
THEMES = {
    "light": dict(PRIMARY="#0e7c86", PRIMARY_DARK="#085761", PRIMARY_TXT="#085761", ACCENT="#f59e1c", GREEN="#299e5c",
                  RED="#d14040", BLUE="#3873c7", GREY="#9ea8b3", DARK="#1a2633", MUTED="#6b7885", BG="#f4f6f9",
                  WHITE="#ffffff", BORDER="#cdd6e0", LIGHT_GREEN="#dcf2e3", LIGHT_ORANGE="#ffe8cc", SLOT_GREY="#dcdfe3",
                  TINT="#e6f4f5", TINT_RED="#fdecea", WARN_TXT="#a65a00", GREEN_TXT="#1a6b3a", WINBG="#dfe5ec",
                  SCROLL="#c3ccd6", INACTIVE="#8a96a3", HINT="#9aa4af", FAINT="#b3bcc6", HOVER="#eef6f7",
                  SELECT="#bfe3e6", STEP_OFF="#d9e0e8", PAST="#b9c1ca"),
    "dark": dict(PRIMARY="#0e7c86", PRIMARY_DARK="#085761", PRIMARY_TXT="#7fd3da", ACCENT="#f59e1c", GREEN="#299e5c",
                 RED="#d14040", BLUE="#3873c7", GREY="#9ea8b3", DARK="#e6edf3", MUTED="#97a5b3", BG="#10171e",
                 WHITE="#1b2530", BORDER="#33414f", LIGHT_GREEN="#1c3a2b", LIGHT_ORANGE="#46351a", SLOT_GREY="#2a3541",
                 TINT="#173a40", TINT_RED="#3d2224", WARN_TXT="#f2b866", GREEN_TXT="#6fd39a", WINBG="#0b1117",
                 SCROLL="#3a4856", INACTIVE="#7b8896", HINT="#6f7c8a", FAINT="#4a5866", HOVER="#26323f",
                 SELECT="#245a61", STEP_OFF="#34414f", PAST="#4a5866"),
}
THEME = "light"
globals().update(THEMES["light"])
STATUS_COLOR = {}


def set_theme(name):
    """Switch the colour set. Other modules that did `from tkui import ...` are updated too."""
    global THEME
    import sys
    THEME = name if name in THEMES else "light"
    pal = THEMES[THEME]
    globals().update(pal)
    STATUS_COLOR.clear()
    STATUS_COLOR.update({"booked": BLUE, "completed": GREEN, "cancelled": GREY})
    for mod in ("screens", "main", "__main__"):
        m = sys.modules.get(mod)
        if m:
            for k, v in list(pal.items()) + [("STATUS_COLOR", STATUS_COLOR)]:
                if k in m.__dict__:
                    m.__dict__[k] = v


set_theme("light")

SCALE = 1.0
FAMILY = "Helvetica"
_fonts, _imgs = {}, {}


def S(x):
    """Scale a design size (pixels) for the screen DPI."""
    return int(round(x * SCALE))


def init_look(root):
    global SCALE, FAMILY
    SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    fams = set(tkfont.families(root))
    for f in ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Noto Sans SC", "Segoe UI", "DejaVu Sans"):
        if f in fams:
            FAMILY = f
            break


def F(size, bold=False):
    key = (size, bold, SCALE, FAMILY)
    if key not in _fonts:
        _fonts[key] = tkfont.Font(family=FAMILY, size=-S(size), weight="bold" if bold else "normal")
    return _fonts[key]


def bgof(w):
    try:
        return w.cget("bg")
    except Exception:
        return BG


def shade(hexcol, f):
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * f))) for c in (r, g, b))


# ------------------------------------------------------------------ images
K = 3   # supersampling for smooth edges


def rr_image(w, h, r, fill, outline=None, ow=1, shadow=False):
    w, h = max(2, int(w)), max(2, int(h))
    key = ("rr", w, h, r, fill, outline, ow, shadow)
    if key not in _imgs:
        im = Image.new("RGBA", (w * K, h * K), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        bottom = h * K - 1
        if shadow:
            d.rounded_rectangle((0, 2 * K, w * K - 1, bottom), radius=r * K, fill=(0, 0, 0, 20))
            bottom -= 3 * K
        d.rounded_rectangle((0, 0, w * K - 1, bottom), radius=r * K, fill=fill, outline=outline, width=ow * K if outline else 0)
        _imgs[key] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
    return _imgs[key]


def icon_image(name, size, color):
    size = max(8, int(size))
    key = ("ic", name, size, color)
    if key not in _imgs:
        big = size * 4
        im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((big // 2, big // 2), ICONS.get(name, "?"), font=ImageFont.truetype(MDI, int(big * 0.92)),
                                fill=color, anchor="mm")
        _imgs[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
    return _imgs[key]


def circle_image(size, fill):
    key = ("ci", size, fill)
    if key not in _imgs:
        im = Image.new("RGBA", (size * K, size * K), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((0, 0, size * K - 1, size * K - 1), fill=fill)
        _imgs[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
    return _imgs[key]


def photo_circle(path, size):
    try:
        key = ("ph", path, os.path.getmtime(path), size)
        if key not in _imgs:
            im = ImageOps.fit(Image.open(path).convert("RGBA"), (size * K, size * K))
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).ellipse((0, 0, im.size[0] - 1, im.size[1] - 1), fill=255)
            im.putalpha(mask)
            _imgs[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
        return _imgs[key]
    except Exception:
        return None


# ------------------------------------------------------------------ basic widgets
def Lbl(parent, text="", size=17, bold=False, color=None, bg=None, anchor="w", justify="left", wrap=True, **kw):
    color = color or DARK
    lb = tk.Label(parent, text=text, font=F(size, bold), fg=color, bg=bg or bgof(parent), anchor=anchor, justify=justify,
                  wraplength=S(380), **kw)
    if wrap:
        def fit(e):
            if e.width < S(60):                                    # window not shown yet
                return
            w = e.width
            if abs(w - int(lb.cget("wraplength"))) > 3:          # ignore tiny changes (stops resize loops)
                lb.configure(wraplength=w)
        lb.bind("<Configure>", fit)
    return lb


def Space(parent, h=8):
    return tk.Frame(parent, height=S(h), bg=bgof(parent))


def bind_click(widget, cmd):
    """Make a whole widget (and everything inside it) clickable."""
    def go(e):
        cmd()
    widget.bind("<ButtonRelease-1>", go)
    try:
        widget.configure(cursor="hand2")
    except tk.TclError:
        pass
    for c in widget.winfo_children():
        bind_click(c, cmd)


class Btn(tk.Canvas):
    """Rounded button. outline=True gives a white button with a coloured border."""

    def __init__(self, parent, text="", command=None, color=None, outline=False, icon=None, height=56, size=18,
                 width=None, bg=None, radius=14):
        super().__init__(parent, height=S(height), bg=bg or bgof(parent), highlightthickness=0, bd=0, cursor="hand2")
        color = color or PRIMARY
        if width:
            self.configure(width=S(width))
        self.text, self.command, self.color, self.outline, self.icon = text, command, color, outline, icon
        self.size, self.radius, self.down, self.disabled = size, radius, False, False
        self.glow = 0.0                                   # 0 = normal, 1 = mouse over (fades in and out)
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._fade(1.0))
        self.bind("<Leave>", lambda e: self._fade(0.0))

    def set(self, text=None, color=None):
        if text is not None:
            self.text = text
        if color:
            self.color = color
        self.draw()

    def _fade(self, target):
        """Smoothly move the hover glow to `target` in a few small steps."""
        if self.disabled or not fx.ON:
            return
        self._glow_to = target
        if getattr(self, "_fading", False):
            return
        self._fading = True

        def tick():
            if not self.winfo_exists():
                return
            d = self._glow_to - self.glow
            if abs(d) < 0.01:
                self.glow, self._fading = self._glow_to, False
                self.draw()
                return
            self.glow += 0.5 * (1 if d > 0 else -1) if abs(d) > 0.5 else d
            self.draw()
            self.after(30, tick)
        tick()

    def _press(self, e):
        if not self.disabled:
            self.down = True
            self.draw()

    def _release(self, e):
        was = self.down
        self.down = False
        self.draw()
        if was and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.command:
            self.command()

    def draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8:
            return
        self.delete("all")
        col = GREY if self.disabled else self.color
        g = 0.0 if self.glow < 0.25 else (1.0 if self.glow > 0.75 else 0.5)      # only 3 looks, so few cached pictures
        if self.outline:
            img = rr_image(w, h, S(self.radius), HOVER if (self.down or g >= 0.5) else WHITE, col, 2)
            fg = col
        else:
            img = rr_image(w, h, S(self.radius), shade(col, 0.78) if self.down else shade(col, 1 - 0.12 * g))
            fg = ON
        self.create_image(0, 0, anchor="nw", image=img)
        font = F(self.size, True)
        tw = font.measure(self.text)
        iw = S(self.size + 6) if self.icon else 0
        gap = S(8) if (self.icon and self.text) else 0
        x = (w - (iw + gap + tw)) / 2
        if self.icon:
            self.create_image(x, h / 2, anchor="w", image=icon_image(self.icon, iw, fg))
        if self.text:
            self.create_text(x + iw + gap, h / 2, anchor="w", text=self.text, font=font, fill=fg)


class Card(tk.Frame):
    """White rounded card. Put widgets in card.body."""

    def __init__(self, parent, bg=None, pad=16, radius=18, shadow=True):
        super().__init__(parent, bg=bgof(parent))
        bg = bg or WHITE
        self.cbg, self.radius, self.shadow = bg, radius, shadow
        self.bgc = tk.Canvas(self, bg=bgof(parent), highlightthickness=0, bd=0)
        self.bgc.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, bg=bg)
        self.body.pack(fill="x", padx=S(pad), pady=(S(pad), S(pad) + (S(3) if shadow else 0)))
        self.bind("<Configure>", self._draw)

    def _draw(self, e):
        self.bgc.delete("all")
        self.bgc.create_image(0, 0, anchor="nw", image=rr_image(e.width, e.height, S(self.radius), self.cbg, shadow=self.shadow))

    def clickable(self, cmd):
        bind_click(self, cmd)
        return self


class Avatar(tk.Canvas):
    def __init__(self, parent, text="?", size=52, color=None, photo=None, icon=None, bg=None):
        super().__init__(parent, width=S(size), height=S(size), bg=bg or bgof(parent), highlightthickness=0, bd=0)
        color = color or PRIMARY
        s = S(size)
        pimg = photo_circle(photo, s) if photo else None
        if pimg:
            self.create_image(0, 0, anchor="nw", image=pimg)
        else:
            self.create_image(0, 0, anchor="nw", image=circle_image(s, color))
            if icon:
                self.create_image(s / 2, s / 2, image=icon_image(icon, int(s * 0.58), ON))
            else:
                self.create_text(s / 2, s / 2, text=text, font=F(int(size * 0.42), True), fill=ON)


class Chip(tk.Canvas):
    def __init__(self, parent, text, color=None, bg=None):
        color = color or GREEN
        f = F(13, True)
        w, h = f.measure(text) + S(22), S(26)
        super().__init__(parent, width=w, height=h, bg=bg or bgof(parent), highlightthickness=0, bd=0)
        self.create_image(0, 0, anchor="nw", image=rr_image(w, h, h // 2, color))
        self.create_text(w / 2, h / 2, text=text, font=f, fill=ON)


def Header(parent, icon_name, title, sub="", color=None, big=64):
    color = color or PRIMARY
    box = tk.Frame(parent, bg=bgof(parent))
    tk.Label(box, image=icon_image(icon_name, S(big), color), bg=bgof(parent)).pack()
    Lbl(box, title, 26, True, PRIMARY_TXT, anchor="center", justify="center").pack(fill="x", pady=(S(4), 0))
    if sub:
        Lbl(box, sub, 15, False, MUTED, anchor="center", justify="center").pack(fill="x")
    return box


# ------------------------------------------------------------------ scrolling page
class Scroll(tk.Frame):
    def __init__(self, parent, bg=None):
        bg = bg or BG
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.bar = tk.Canvas(self, width=S(6), bg=bg, highlightthickness=0, bd=0)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.inner.bind("<Configure>", self._on_inner)

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self.win, width=e.width)
        self._on_inner()

    def _on_inner(self, e=None):
        h = max(self.inner.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), h))
        self._bar()

    def _bar(self):
        ch, ih = self.canvas.winfo_height(), self.inner.winfo_reqheight()
        self.bar.delete("all")
        if ih > ch + 2:
            top, bot = self.canvas.yview()
            self.bar.place(relx=1.0, x=-S(7), y=0, relheight=1.0, anchor="ne")
            self.bar.create_image(0, 0, anchor="nw", image=rr_image(S(4), 2, S(2), SCROLL)) if False else None
            H = self.bar.winfo_height()
            self.bar.create_rectangle(S(1), H * top + S(2), S(5), max(H * top + S(24), H * bot - S(2)), fill=SCROLL, outline="")
        else:
            self.bar.place_forget()

    def scroll(self, units):
        if self.inner.winfo_reqheight() > self.canvas.winfo_height():
            if not fx.ON:
                self.canvas.yview_scroll(units, "units")
                self._bar()
                return
            total = max(1, self.inner.winfo_reqheight())
            cur = getattr(self, "_goal", None)
            cur = self.canvas.yview()[0] if cur is None else cur
            span = max(0.0, 1 - self.canvas.winfo_height() / total)
            self._goal = min(span, max(0.0, cur + units * S(34) / total))
            if not getattr(self, "_gliding", False):
                self._gliding = True
                self._glide()

    def _glide(self):
        """Move 28% of the way to the wanted position every few ms (eases out, feels smooth)."""
        try:
            now = self.canvas.yview()[0]
            d = self._goal - now
            if abs(d) * self.inner.winfo_reqheight() < 1:
                self.canvas.yview_moveto(self._goal)
                self._gliding, self._goal = False, None
                self._bar()
                return
            self.canvas.yview_moveto(now + d * 0.4)
            self._bar()
            self.after(fx.FRAME_MS, self._glide)
        except tk.TclError:
            self._gliding = False

    def slide_in(self, direction=1, ms=240):
        """Whole page content slides in from the right (+1) or left (-1)."""
        w = max(1, self.canvas.winfo_width())
        self.update_idletasks()
        fx.animate(self, ms, lambda t: self.canvas.coords(self.win, int(direction * w * (1 - t)), 0),
                   lambda: self.canvas.coords(self.win, 0, 0))

    def to_top(self):
        self._goal = None
        self.canvas.yview_moveto(0)

    def pos(self):
        return self.canvas.yview()[0]

    def restore(self, frac):
        self._goal = None
        self.update_idletasks()
        self.canvas.yview_moveto(frac)
        self._bar()


def install_wheel(root):
    """Mouse wheel scrolls the page that is under the mouse."""
    def find(w):
        while w is not None:
            if isinstance(w, Scroll):
                return w
            w = getattr(w, "master", None)

    def on_wheel(e):
        w = root.winfo_containing(e.x_root, e.y_root)
        sc = find(w)
        if sc:
            step = -1 if (getattr(e, "num", 0) == 4 or e.delta > 0) else 1
            sc.scroll(step * 3)
    root.bind_all("<MouseWheel>", on_wheel)
    root.bind_all("<Button-4>", on_wheel)
    root.bind_all("<Button-5>", on_wheel)
    root.bind_all("<ButtonPress-1>", _global_press, add="+")


# ------------------------------------------------------------------ drop-down
_open_drop = None
_closed_at = 0.0


def _global_press(e):
    global _open_drop, _closed_at
    if _open_drop is not None:
        w = _open_drop.winfo_containing(e.x_root, e.y_root)
        if w is None or not str(w).startswith(str(_open_drop)):
            _open_drop.destroy()
            _open_drop = None
            _closed_at = time.time()


class Dropdown(tk.Toplevel):
    def __init__(self, anchor, values, current, on_pick):
        global _open_drop
        super().__init__(anchor)
        _open_drop = self
        self.overrideredirect(True)
        self.configure(bg=BORDER)
        w, row = anchor.winfo_width(), S(48)
        h = min(len(values) * row, S(300)) + 2
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height() + 2
        if y + h > self.winfo_screenheight() - S(20):
            y = anchor.winfo_rooty() - h - 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        sc = Scroll(self, bg=WHITE)
        sc.pack(fill="both", expand=True, padx=1, pady=1)
        for v in values:
            lb = tk.Label(sc.inner, text=v, font=F(18), fg=PRIMARY if v == current else DARK, bg=WHITE, anchor="w",
                          padx=S(16), pady=S(11), cursor="hand2")
            lb.pack(fill="x")
            lb.bind("<Enter>", lambda e, l=lb: l.configure(bg=HOVER))
            lb.bind("<Leave>", lambda e, l=lb: l.configure(bg=WHITE))
            lb.bind("<ButtonRelease-1>", lambda e, val=v: self._pick(val, on_pick))

    def _pick(self, v, on_pick):
        global _open_drop
        _open_drop = None
        self.destroy()
        on_pick(v)


class Choice(tk.Frame):
    """Drop-down box (with an optional label on top)."""

    def __init__(self, parent, values, value="", label=None, on_pick=None, height=58):
        super().__init__(parent, bg=bgof(parent))
        if label:
            Lbl(self, label, 15, True, MUTED).pack(fill="x", pady=(0, S(6)))
        self.values, self.value, self.on_pick = list(values), value, on_pick
        self.box = tk.Canvas(self, height=S(height), bg=bgof(parent), highlightthickness=0, bd=0, cursor="hand2")
        self.box.pack(fill="x")
        self.box.bind("<Configure>", lambda e: self.draw())
        self.box.bind("<ButtonRelease-1>", self.open)

    def draw(self):
        w, h = self.box.winfo_width(), self.box.winfo_height()
        if w < 8:
            return
        self.box.delete("all")
        self.box.create_image(0, 0, anchor="nw", image=rr_image(w, h, S(14), WHITE, BORDER, 1))
        shown = self.value
        f = F(19)
        while f.measure(shown) > w - S(70) and len(shown) > 4:
            shown = shown[:-2]
        if shown != self.value:
            shown += "…"
        self.box.create_text(S(16), h / 2, anchor="w", text=shown, font=f, fill=DARK if self.value in self.values else HINT)
        cx, cy = w - S(26), h / 2
        self.box.create_polygon(cx - S(7), cy - S(3), cx + S(7), cy - S(3), cx, cy + S(5), fill=PRIMARY, outline="")

    def open(self, e=None):
        if time.time() - _closed_at < 0.25 or not self.values:
            return
        Dropdown(self.box, self.values, self.value, self._picked)

    def _picked(self, v):
        self.value = v
        self.draw()
        if self.on_pick:
            self.on_pick(v)

    def get(self):
        return self.value

    def set(self, v):
        self.value = v
        self.draw()


# ------------------------------------------------------------------ text box with label, mask, eye
def apply_mask(kind, text):
    """Auto dashes.  ic: 010203-04-0123   phone: 012-34567890   dob: 2000-01-31"""
    d = "".join(ch for ch in (text or "") if ch.isdigit())
    cuts = {"ic": (6, 8, 12), "phone": (3, 11), "dob": (4, 6, 8)}.get(kind)
    if not cuts:
        return text or ""
    d, parts, start = d[:cuts[-1]], [], 0
    for end in cuts:
        if d[start:end]:
            parts.append(d[start:end])
        start = end
    return "-".join(parts)


def index_after_digits(formatted, n):
    if n <= 0:
        return 0
    seen = 0
    for i, ch in enumerate(formatted):
        if ch.isdigit():
            seen += 1
            if seen == n:
                return i + 1
    return len(formatted)


class Field(tk.Frame):
    """Label on top + rounded text box. kind = ic / phone / dob adds dashes by itself and stops at the end."""

    def __init__(self, parent, label, kind="", password=False, hint="", text="", on_change=None, on_submit=None, height=58):
        super().__init__(parent, bg=bgof(parent))
        self.kind, self.password, self.on_change, self.h = kind, password, on_change, S(height)
        self.focused, self._busy, self.shown, self._pending = False, False, False, False
        Lbl(self, label, 15, True, MUTED).pack(fill="x", pady=(0, S(6)))
        self.box = tk.Canvas(self, height=self.h, bg=bgof(parent), highlightthickness=0, bd=0)
        self.box.pack(fill="x")
        self.var = tk.StringVar()
        self.entry = tk.Entry(self.box, textvariable=self.var, bd=0, highlightthickness=0, font=F(19), fg=DARK, bg=WHITE,
                              insertbackground=PRIMARY, relief="flat", show="•" if password else "",
                              selectbackground=SELECT, selectforeground=DARK)
        self.hint = tk.Label(self.box, text=hint, font=F(19), fg=HINT, bg=WHITE, anchor="w", cursor="xterm")
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.win = self.box.create_window(S(16), self.h // 2, window=self.entry, anchor="w")
        self.hwin = self.box.create_window(S(18), self.h // 2, window=self.hint, anchor="w")
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))
        if on_submit:
            self.entry.bind("<Return>", lambda e: on_submit())
        self.box.bind("<Configure>", lambda e: self.draw())
        self.box.bind("<Button-1>", self._click)
        self.var.trace_add("write", self._write)
        self.set(text)

    def _click(self, e):
        w = self.box.winfo_width()
        if self.password and e.x > w - S(56):
            self.shown = not self.shown
            self.entry.configure(show="" if self.shown else "•")
            self.draw()
        else:
            self.entry.focus_set()

    def _focus(self, on):
        self.focused = on
        self.draw()

    def draw(self):
        w, h = self.box.winfo_width(), self.box.winfo_height()
        if w < 8:
            return
        self.box.delete("bg")
        self.box.delete("eye")
        img = rr_image(w, h, S(14), WHITE, PRIMARY if self.focused else BORDER, 2 if self.focused else 1)
        self.box.create_image(0, 0, anchor="nw", image=img, tags="bg")
        self.box.tag_lower("bg")
        right = S(16)
        if self.password:
            right = S(60)
            self.box.create_image(w - S(30), h / 2, image=icon_image("eye-off" if self.shown else "eye", S(26), PRIMARY), tags="eye")
        self.box.itemconfigure(self.win, width=max(S(40), w - S(16) - right))
        self.box.itemconfigure(self.hwin, width=max(S(40), w - S(18) - right))

    def _hint(self):
        self.box.itemconfigure(self.hwin, state="hidden" if self.var.get() else "normal")

    def _write(self, *a):
        if self._busy:
            return
        if self.kind:                       # wait until Tk has moved the cursor, then add the dashes
            if not self._pending:
                self._pending = True
                self.after_idle(self._fix)
            return
        self._hint()
        if self.on_change:
            self.on_change(self.var.get())

    def _fix(self):
        self._pending = False
        t = self.var.get()
        f = apply_mask(self.kind, t)
        if f != t:
            idx = self.entry.index("insert")
            before = sum(ch.isdigit() for ch in t[:idx])
            self._busy = True
            self.var.set(f)
            self._busy = False
            self.entry.icursor(index_after_digits(f, before))
        self._hint()
        if self.on_change:
            self.on_change(f)

    def get(self):
        return apply_mask(self.kind, self.var.get()) if self.kind else self.var.get()

    def set(self, v):
        self._busy = True
        self.var.set(apply_mask(self.kind, v) if self.kind else (v or ""))
        self._busy = False
        self._hint()
        if self.on_change:
            self.on_change(self.var.get())

    def focus(self):
        self.entry.focus_set()


class PasswordRules(tk.Frame):
    """Shows a tick for each password rule that is fulfilled."""
    ICONS = ("check-circle", "circle-outline")

    def __init__(self, parent, tr, rules_fn):
        super().__init__(parent, bg=bgof(parent))
        self.rules_fn = rules_fn
        self.rows = []
        for key in ("rule_len", "rule_cap", "rule_special"):
            row = tk.Frame(self, bg=bgof(parent))
            row.pack(fill="x", pady=S(2))
            img = tk.Label(row, bg=bgof(parent))
            img.pack(side="left")
            txt = Lbl(row, tr.t(key), 15, False, MUTED)
            txt.pack(side="left", padx=S(8))
            self.rows.append((img, txt))
        self.update_pw("")

    def update_pw(self, pw):
        for ok, (img, txt) in zip(self.rules_fn(pw), self.rows):
            img.configure(image=icon_image("check-circle" if ok else "circle-outline", S(22), GREEN if ok else FAINT))
            txt.configure(fg=GREEN if ok else MUTED)


# ------------------------------------------------------------------ calendar + slots
class SlotChip(tk.Canvas):
    def __init__(self, parent, text, kind, command=None):
        super().__init__(parent, height=S(48), bg=bgof(parent), highlightthickness=0, bd=0)
        self.text, self.kind, self.command = text, kind, command
        self.bind("<Configure>", lambda e: self.draw())
        self.over = False
        if kind != "taken":
            self.configure(cursor="hand2")
            self.bind("<ButtonRelease-1>", lambda e: command() if command else None)
            self.bind("<Enter>", lambda e: self._hover(True))
            self.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        self.over = on
        self.draw()

    def draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8:
            return
        self.delete("all")
        fill, edge, fg = {"free": (LIGHT_GREEN if self.over else WHITE, GREEN, GREEN), "sel": (shade(PRIMARY, 0.9) if self.over else PRIMARY, PRIMARY, ON),
                          "taken": (SLOT_GREY, SLOT_GREY, HINT)}[self.kind]
        self.create_image(0, 0, anchor="nw", image=rr_image(w, h, S(12), fill, edge, 2 if self.kind != "taken" else 1))
        self.create_text(w / 2, h / 2, text=self.text, font=F(17, True), fill=fg)


def slot_grid(parent, states, selected, on_pick, cols=4):
    """states = [(time, is_free)].  Booked / past times are grey and cannot be picked."""
    g = tk.Frame(parent, bg=bgof(parent))
    for c in range(cols):
        g.columnconfigure(c, weight=1, uniform="slot")
    for i, (t, free) in enumerate(states):
        kind = "sel" if (free and t == selected) else ("free" if free else "taken")
        chip = SlotChip(g, t, kind, (lambda tt=t: on_pick(tt)) if free else None)
        chip.grid(row=i // cols, column=i % cols, padx=S(3), pady=S(4), sticky="ew")
    return g


class DayCell(tk.Canvas):
    def __init__(self, parent, text, fill, fg, command=None, bold=False):
        super().__init__(parent, height=S(46), bg=bgof(parent), highlightthickness=0, bd=0)
        self.text, self.fill, self.fg, self.bold = text, fill, fg, bold
        self.bind("<Configure>", lambda e: self.draw())
        self.over = False
        if command:
            self.configure(cursor="hand2")
            self.bind("<ButtonRelease-1>", lambda e: command())
            self.bind("<Enter>", lambda e: self._hover(True))
            self.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        self.over = on
        self.draw()

    def draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8 or not self.text:
            return
        self.delete("all")
        fill = self.fill or (TINT if self.over else None)
        if fill:
            self.create_image(w / 2, h / 2, image=rr_image(w - S(6), h - S(6), S(12), fill))
        self.create_text(w / 2, h / 2, text=self.text, font=F(17, self.bold), fill=self.fg)


class Calendar(tk.Frame):
    """Month calendar. status_fn(iso) -> None / 'free' / 'full'.
    green = free times, orange = full (can still join the waiting list), grey = not available."""

    def __init__(self, parent, tr, status_fn, on_select, selected=None, any_future=False, view=None):
        super().__init__(parent, bg=bgof(parent))
        self.view = view if view is not None else {}      # remembers the month shown (kept when the screen is rebuilt)
        self.tr, self.status_fn, self.on_select, self.any_future, self.selected = tr, status_fn, on_select, any_future, selected
        base = date.fromisoformat(selected) if selected else date.today()
        self.year, self.month = self.view.get("ym", (base.year, base.month))
        self.draw()

    def shift(self, delta):
        m = self.month + delta
        y, m = self.year + (m - 1) // 12, (m - 1) % 12 + 1
        t = date.today()
        if (y, m) < (t.year, t.month):
            return
        self.year, self.month = y, m
        self.view["ym"] = (y, m)
        self.draw()

    def draw(self):
        for c in self.winfo_children():
            c.destroy()
        bg, lang = bgof(self), self.tr.lang
        head = tk.Frame(self, bg=bg)
        head.pack(fill="x")
        for side, name, d in (("left", "chevron-left", -1), ("right", "chevron-right", 1)):
            b = tk.Label(head, image=icon_image(name, S(30), PRIMARY), bg=bg, cursor="hand2")
            b.pack(side=side, padx=S(10), pady=S(6))
            b.bind("<ButtonRelease-1>", lambda e, dd=d: self.shift(dd))
        title = f"{self.year}年 {MONTHS[lang][self.month - 1]}" if lang == "zh" else f"{MONTHS[lang][self.month - 1]} {self.year}"
        Lbl(head, title, 19, True, DARK, anchor="center", wrap=False).pack(expand=True, fill="x")
        grid = tk.Frame(self, bg=bg)
        grid.pack(fill="x")
        for c in range(7):
            grid.columnconfigure(c, weight=1, uniform="day")
            Lbl(grid, WEEKDAYS[lang][c], 13, True, MUTED, anchor="center", wrap=False).grid(row=0, column=c, pady=(0, S(4)), sticky="ew")
        weeks = pycal.Calendar(0).monthdayscalendar(self.year, self.month)
        today = date.today()
        for r, week in enumerate(weeks):
            for c, d in enumerate(week):
                if not d:
                    continue
                day = date(self.year, self.month, d)
                iso, past = day.isoformat(), day < today
                st = None if past else self.status_fn(iso)
                ok = (not past) and (st is not None or self.any_future)
                if iso == self.selected:
                    fill, fg = PRIMARY, ON
                elif st == "free":
                    fill, fg = LIGHT_GREEN, GREEN_TXT
                elif st == "full":
                    fill, fg = LIGHT_ORANGE, WARN_TXT
                else:
                    fill, fg = None, DARK if ok else PAST
                cell = DayCell(grid, str(d), fill, fg, (lambda i=iso: self.pick(i)) if ok else None, bold=(day == today))
                cell.grid(row=r + 1, column=c, sticky="ew")

    def pick(self, iso):
        self.selected = iso
        self.draw()
        self.on_select(iso)


def legend(parent, tr):
    row = tk.Frame(parent, bg=bgof(parent))
    for col, key in ((GREEN, "legend_free"), (ACCENT, "legend_full"), (GREY, "legend_taken"), (PRIMARY, "legend_sel")):
        tk.Label(row, image=circle_image(S(10), col), bg=bgof(parent)).pack(side="left", padx=(S(8), S(3)))
        Lbl(row, tr.t(key), 12, False, MUTED, wrap=False).pack(side="left")
    return row


class StepBar(tk.Frame):
    def __init__(self, parent, step, total):
        super().__init__(parent, bg=bgof(parent))
        for i in range(1, total + 1):
            self.columnconfigure(i - 1, weight=1, uniform="step")
            c = tk.Canvas(self, height=S(6), width=1, bg=bgof(parent), highlightthickness=0, bd=0)
            c.grid(row=0, column=i - 1, sticky="ew", padx=S(3))
            col = PRIMARY if i <= step else STEP_OFF
            c.bind("<Configure>", lambda e, cv=c, co=col: (cv.delete("all"), cv.create_image(0, 0, anchor="nw", image=rr_image(e.width, e.height, S(3), co))))


# ------------------------------------------------------------------ sort bar, bell, picture preview
def logo_image(width):
    """The HospitalBook logo (a light-mode and a dark-mode picture with a see-through background)."""
    key = ("logo", THEME, width)
    if key not in _imgs:
        im = Image.open(os.path.join(HERE, "assets", f"logo_{THEME}.png")).convert("RGBA")
        _imgs[key] = ImageTk.PhotoImage(im.resize((width, max(1, int(im.height * width / im.width))), Image.LANCZOS))
    return _imgs[key]


def app_icon():
    """Small square window icon made from the logo."""
    im = Image.open(os.path.join(HERE, "assets", "logo_light.png")).convert("RGBA")
    box = Image.new("RGBA", (256, 256), (255, 255, 255, 0))
    top = im.crop((0, 0, im.width, int(im.height * 0.66)))
    top.thumbnail((256, 256), Image.LANCZOS)
    box.paste(top, ((256 - top.width) // 2, (256 - top.height) // 2), top)
    return ImageTk.PhotoImage(box)


def pil_circle(img, size):
    """A PIL picture as a round Tk image (for the picture editor)."""
    im = ImageOps.fit(img.convert("RGBA"), (size * K, size * K))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, im.size[0] - 1, im.size[1] - 1), fill=255)
    im.putalpha(mask)
    return ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))


def pil_fit(img, width):
    """A PIL picture scaled to a width (for the live camera)."""
    w, h = img.size
    return ImageTk.PhotoImage(img.convert("RGB").resize((width, max(1, int(h * width / w))), Image.BILINEAR))


class SortBar(tk.Frame):
    """Sort drop-down + a button that switches  A-Z ↥ / Z-A ↧  (text)  or  1-9 ↥ / 9-1 ↧  (numbers, dates).
    fields = [(key, label, kind)] with kind 'text' or 'num'.   state = dict that keeps 'field' and 'desc'."""

    def __init__(self, parent, label, fields, state, default, default_desc, on_change):
        super().__init__(parent, bg=bgof(parent))
        self.fields, self.state, self.on_change = {k: (l, kind) for k, l, kind in fields}, state, on_change
        state.setdefault("field", default)
        state.setdefault("desc", default_desc)
        if state["field"] not in self.fields:
            state["field"] = default
        self.columnconfigure(0, weight=1)
        self.choice = None
        if len(fields) > 1:
            by_label = {l: k for k, l, _ in fields}
            self.choice = Choice(self, [l for _, l, _ in fields], self.fields[state["field"]][0], label=label,
                                 on_pick=lambda lab: self._field(by_label[lab]), height=52)
            self.choice.grid(row=0, column=0, sticky="ew", padx=(0, S(8)))
        else:
            Lbl(self, f"{label}: {fields[0][1]}", 15, True, MUTED).grid(row=0, column=0, sticky="w")
        self.btn = Btn(self, "", self._toggle, color=PRIMARY, outline=True, height=52, size=17, width=120)
        self.btn.grid(row=0, column=1, sticky="s")
        self._label()

    def _label(self):
        kind = self.fields[self.state["field"]][1]
        a, b = ("A-Z", "Z-A") if kind == "text" else ("1-9", "9-1")
        self.btn.set(f"{b}  ↧" if self.state["desc"] else f"{a}  ↥")

    def _field(self, key):
        self.state["field"] = key
        self._label()
        self.on_change()

    def _toggle(self):
        self.state["desc"] = not self.state["desc"]
        self._label()
        self.on_change()


class BellButton(tk.Canvas):
    """Bell icon with a red number when there are new notifications."""

    def __init__(self, parent, count, command, bg, size=44):
        s = S(size)
        super().__init__(parent, width=s, height=s, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.create_image(s / 2, s / 2, image=icon_image("bell-ring" if count else "bell-outline", int(s * 0.7), ON))
        if count:
            r = S(10)
            self.create_image(s - r - 1, r + 1, image=circle_image(2 * r, RED))
            self.create_text(s - r - 1, r + 1, text=str(count) if count < 10 else "9+", font=F(12, True), fill=ON)
        self.bind("<ButtonRelease-1>", lambda e: command())
