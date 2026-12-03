"""Small screen effects for the Tkinter app: slide between pages, fade-in popups, loading spinner.
Only looks change. No data or rules change. Set HOSPITAL_NO_FX=1 to turn all effects off (the tests do this)."""
import math
import os
import time
import tkinter as tk

ON = os.environ.get("HOSPITAL_NO_FX") != "1"
FRAME_MS = 16                                    # about 60 frames per second (12 was too heavy on some PCs)


def ease_out(t):
    """Fast at first, slow at the end (feels smooth)."""
    return 1 - (1 - t) ** 3


def animate(widget, ms, step, done=None):
    """Call step(0..1) many times for `ms` milliseconds, then done(). Returns a function that stops it."""
    if not ON or ms <= 0:
        step(1.0)
        if done:
            done()
        return lambda: None
    start = time.perf_counter()
    state = {"stop": False}

    def tick():
        if state["stop"]:
            return
        try:
            t = min(1.0, (time.perf_counter() - start) * 1000 / ms)
            step(ease_out(t))
            if t < 1.0:
                widget.after(FRAME_MS, tick)
            elif done:
                done()
        except tk.TclError:                      # window closed while animating
            pass
    tick()

    def stop():
        state["stop"] = True
    return stop


class Slider:
    """Slides one page in (and the old page out) inside the body frame."""

    def __init__(self, body):
        self.body, self.stop, self.finish = body, None, None

    def run(self, old, new, direction, ms=170):
        """direction +1: new page comes from the right. -1: from the left."""
        self.snap()
        if not ON or old is None or old is new:
            if old is not None and old is not new:
                old.pack_forget()
            new.pack(fill="both", expand=True)
            return
        self.body.update_idletasks()
        w = max(1, self.body.winfo_width())
        # only the NEW page moves (the old one stays still underneath): half the drawing work, much less lag
        new.place(x=direction * w, y=0, relwidth=1, relheight=1)
        new.lift()

        def step(t):
            new.place_configure(x=int(direction * w * (1 - t)))

        def done():
            old.pack_forget()
            new.place_forget()
            new.pack(fill="both", expand=True)
            self.stop = self.finish = None
        self.finish = lambda: (old.pack_forget(), new.place_forget(), new.pack(fill="both", expand=True))
        self.stop = animate(self.body, ms, step, done)

    def snap(self):
        """A new click while sliding: jump to the end at once."""
        if self.stop:
            self.stop()
            self.finish()
            self.stop = self.finish = None


def fade_in(top, ms=160):
    """Popup window fades in. (Needs a window system that supports transparency; otherwise it just appears.)"""
    if not ON:
        return
    try:
        top.attributes("-alpha", 0.0)
    except tk.TclError:
        return

    def step(t):
        try:
            top.attributes("-alpha", t)
        except tk.TclError:
            pass
    animate(top, ms, step, lambda: top.attributes("-alpha", 1.0))


class Spinner(tk.Canvas):
    """Turning ring shown on top of a page while something is 'loading'."""

    def __init__(self, parent, size=54, color="#0e7c86", bg="#ffffff"):
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size, self.color, self.angle, self.running = size, color, 0, True
        self._spin()

    def _spin(self):
        if not self.running:
            return
        try:
            self.delete("all")
            p = 6
            self.create_oval(p, p, self.size - p, self.size - p, outline="#d9e0e8", width=5)
            self.create_arc(p, p, self.size - p, self.size - p, start=self.angle, extent=95, style="arc",
                            outline=self.color, width=5)
            self.angle = (self.angle - 14) % 360
            self.after(FRAME_MS * 2, self._spin)
        except tk.TclError:
            self.running = False


def loading(app, then, ms=300, text=""):
    """Show a dim cover with a spinner for `ms`, then run then(). With effects off, run then() at once."""
    if not ON:
        then()
        return
    import tkui
    cover = tk.Frame(app.shell, bg=tkui.BG)
    cover.place(x=0, y=0, relwidth=1, relheight=1)
    box = tk.Frame(cover, bg=tkui.WHITE, highlightthickness=1, highlightbackground=tkui.BORDER)
    box.place(relx=0.5, rely=0.42, anchor="center")
    sp = Spinner(box, 56, tkui.PRIMARY, tkui.WHITE)
    sp.pack(padx=34, pady=(26, 8 if text else 26))
    if text:
        tk.Label(box, text=text, font=tkui.F(16), fg=tkui.MUTED, bg=tkui.WHITE).pack(padx=30, pady=(0, 22))
    cover.lift()

    def end():
        sp.running = False
        cover.destroy()
        then()
    cover.after(ms, end)


def toast(app, text, ms=1800):
    """Small message that slides up from the bottom and goes away by itself."""
    import tkui
    lb = tk.Label(app.shell, text=text, font=tkui.F(16, True), fg=tkui.ON, bg=tkui.GREEN, padx=22, pady=12)
    lb.place(relx=0.5, rely=1.0, anchor="s", y=40)
    lb.lift()

    def up(t):
        lb.place_configure(y=int(40 - 120 * t))

    def hide():
        animate(lb, 200, lambda t: lb.place_configure(y=int(-80 + 120 * t)), lb.destroy)
    animate(lb, 220, up, lambda: lb.after(ms, hide))
