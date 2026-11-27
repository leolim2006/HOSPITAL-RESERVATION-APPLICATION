"""Run: python test_web.py   (tests the phone web app with Flask's test client, no browser needed)"""
import os
import re
import tempfile
import unittest
from datetime import date, timedelta

from web import create_app


def csrf_of(client, path=None):
    """The token the page forms would carry (kept in the session cookie)."""
    with client.session_transaction() as s:
        return s.setdefault("csrf", "testtoken" + os.urandom(4).hex())


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.app = create_app(os.path.join(cls.dir, "t.db"))

    def client(self):
        return self.app.test_client()

    def post(self, c, path, data=None, token_page="/login/patient", **kw):
        d = dict(data or {})
        d["csrf"] = csrf_of(c, token_page)
        return c.post(path, data=d, follow_redirects=kw.pop("follow", True), **kw)

    def login(self, user="ali_hassan", pw="Patient@123", role="patient"):
        c = self.client()
        r = self.post(c, f"/login/{role}", {"username": user, "password": pw}, token_page=f"/login/{role}")
        return c, r

    # ---------- public pages
    def test_public_pages(self):
        c = self.client()
        for path in ("/", "/login/patient", "/login/admin", "/register", "/offline", "/sw.js", "/manifest.webmanifest",
                     "/static/style.css", "/static/icon-192.png"):
            self.assertEqual(c.get(path).status_code, 200, path)
        self.assertIn("serviceWorker", c.get("/static/app.js").get_data(as_text=True))
        self.assertEqual(c.get("/home").status_code, 302)           # needs login
        self.assertEqual(c.get("/admin").status_code, 302)

    def test_post_without_token_is_refused(self):
        c = self.client()
        self.assertEqual(c.post("/login/patient", data={"username": "ali_hassan", "password": "Patient@123"}).status_code, 400)

    def test_language_switch(self):
        c = self.client()
        c.get("/lang/zh")
        self.assertIn("医院预约", c.get("/").get_data(as_text=True))
        c.get("/lang/ms")
        self.assertIn("Temujanji Hospital", c.get("/").get_data(as_text=True))
        r = c.get("/lang/en?next=//evil.com")
        self.assertEqual(r.headers["Location"], "/")                # never leaves the app

    # ---------- login
    def test_login_rules(self):
        c, r = self.login("ali_hassan", "wrong")
        self.assertIn("flash err", r.get_data(as_text=True))
        c, r = self.login("admin", "admin123", "patient")            # admin cannot use the patient page
        self.assertIn("flash err", r.get_data(as_text=True))
        c, r = self.login()
        self.assertIn("Ali", r.get_data(as_text=True))
        self.assertEqual(c.get("/admin").status_code, 302)           # patient cannot open admin pages

    # ---------- register
    def test_register_four_steps(self):
        c = self.client()
        tp = "/register"
        r = self.post(c, "/register", {"step": 1, "name": "Test Person", "ic": "000101-07-1234"}, token_page=tp)
        self.assertIn("Step 2 of 4", r.get_data(as_text=True))
        self.assertIn("2000-01-01", r.get_data(as_text=True))          # birthday comes from the IC
        r = self.post(c, "/register", {"step": 2, "phone": "012-3456789", "emerg": "0192223333", "gender": "male"}, token_page=tp)
        self.assertIn("Step 3 of 4", r.get_data(as_text=True))
        r = self.post(c, "/register", {"step": 3, "user": "test_person", "pw": "weak", "pw2": "weak"}, token_page=tp)
        self.assertIn("flash err", r.get_data(as_text=True))          # weak password
        r = self.post(c, "/register", {"step": 3, "user": "test_person", "pw": "Strong@123", "pw2": "Strong@123"}, token_page=tp)
        r = self.post(c, "/register", {"step": 4}, token_page=tp)
        self.assertIn("Test", r.get_data(as_text=True))
        self.assertEqual(c.get("/home").status_code, 200)            # logged in after registering

    def test_register_bad_ic(self):
        c = self.client()
        r = self.post(c, "/register", {"step": 1, "name": "X", "ic": "123"}, token_page="/register")
        self.assertIn("flash err", r.get_data(as_text=True))

    # ---------- patient pages
    def test_patient_pages_open(self):
        c, _ = self.login()
        for path in ("/home", "/book", "/appts", "/appts?tab=history", "/profile", "/notifications"):
            self.assertEqual(c.get(path).status_code, 200, path)
        for k in ("fever", "chest", "tooth"):
            self.assertEqual(c.get(f"/book?sym={k}").status_code, 200, k)
        self.assertIn("⚠️", c.get("/book?sym=chest").get_data(as_text=True))        # urgent warning
        self.assertNotIn("⚠️", c.get("/book?sym=fever").get_data(as_text=True))

    def free_slot(self, c, sym="skin"):
        """Find a day and a doctor with a free time through the booking page."""
        html = c.get(f"/book?sym={sym}").get_data(as_text=True)
        m = re.search(r'href="(/book\?[^"]*date=[^"]*did=[A-Z]\d+[^"]*time=[^"]+)"', html)
        self.assertTrue(m, "earliest link missing")
        return m.group(1).replace("&amp;", "&")

    def test_book_reschedule_cancel(self):
        c, _ = self.login("siti_nur")
        url = self.free_slot(c)
        page = c.get(url).get_data(as_text=True)
        self.assertIn("/book/confirm", page)
        q = dict(re.findall(r"(\w+)=([^&]+)", url.split("?")[1]))
        r = self.post(c, "/book/confirm", {"sym": "skin", "did": q["did"], "date": q["date"], "time": q["time"], "reason": "rash"}, token_page="/book")
        self.assertIn("flash ok", r.get_data(as_text=True))
        # same time again -> refused (double booking)
        r = self.post(c, "/book/confirm", {"sym": "skin", "did": q["did"], "date": q["date"], "time": q["time"]}, token_page="/book")
        self.assertIn("flash err", r.get_data(as_text=True))
        aid = re.search(r'/appts/([A-Z]\d+)', c.get("/appts").get_data(as_text=True)).group(1)
        det = c.get(f"/appts/{aid}").get_data(as_text=True)
        self.assertIn("rash", det)
        self.assertEqual(c.get(f"/appts/{aid}/change?date={q['date']}").status_code, 200)
        # another patient cannot see it
        c2, _ = self.login("ali_hassan")
        self.assertEqual(c2.get(f"/appts/{aid}").status_code, 404)
        r = self.post(c, f"/appts/{aid}/cancel", token_page="/book")
        self.assertIn("flash ok", r.get_data(as_text=True))
        self.assertIn("Cancelled", c.get("/appts?tab=history").get_data(as_text=True))

    def test_past_and_bad_values(self):
        c, _ = self.login("kumar_s")
        r = self.post(c, "/book/confirm", {"sym": "skin", "did": "1", "date": "2020-01-01", "time": "09:00"}, token_page="/book")
        self.assertIn("flash err", r.get_data(as_text=True))
        self.assertEqual(c.get("/book?sym=nonsense").status_code, 200)       # falls back to the first step
        self.assertEqual(c.get("/book?sym=skin&date=notadate&m=zzz").status_code, 200)
        self.assertEqual(c.get("/appts/99999").status_code, 404)

    def test_waiting_list(self):
        c, _ = self.login("jason_lee")
        # day 2 of Dr. Aisyah is full in the sample data -> join waiting list twice
        html = None
        for k in range(1, 6):
            day = (date.today() + timedelta(days=k)).isoformat()
            html = c.get(f"/book?sym=fever&date={day}").get_data(as_text=True)
            if "/book/wait" in html:
                break
        self.assertIn("/book/wait", html)
        did = re.search(r'name="did" value="([A-Z]\d+)"', html.split("/book/wait")[1]).group(1)
        r = self.post(c, "/book/wait", {"sym": "fever", "did": did, "date": day}, token_page="/book")
        self.assertIn("flash ok", r.get_data(as_text=True))
        r = self.post(c, "/book/wait", {"sym": "fever", "did": did, "date": day}, token_page="/book")
        self.assertIn("flash err", r.get_data(as_text=True))                  # not twice
        self.assertIn(day, c.get("/appts").get_data(as_text=True))

    def test_profile_and_password(self):
        c, _ = self.login("nurul_a")
        r = self.post(c, "/profile", {"name": "Nurul Ain", "phone": "014-5566778", "emerg": "0123"}, token_page="/profile")
        self.assertIn("flash err", r.get_data(as_text=True))                  # emergency number too short
        r = self.post(c, "/profile", {"name": "Nurul Ain", "phone": "014-5566778", "emerg": "012-3334444"}, token_page="/profile")
        self.assertIn("flash ok", r.get_data(as_text=True))
        r = self.post(c, "/account/password", {"op": "Patient@123", "np": "short", "np2": "short"}, token_page="/profile")
        self.assertIn("flash err", r.get_data(as_text=True))
        r = self.post(c, "/account/password", {"op": "Patient@123", "np": "Newpass@9", "np2": "Newpass@9"}, token_page="/profile")
        self.assertIn("flash ok", r.get_data(as_text=True))
        self.assertIn("Your password was changed", c.get("/notifications").get_data(as_text=True))
        self.post(c, "/notifications", token_page="/profile")
        self.assertNotIn("Your password was changed", c.get("/notifications").get_data(as_text=True))

    def test_profile_photo(self):
        from PIL import Image
        import io
        c, _ = self.login("grandma_lim")
        buf = io.BytesIO()
        Image.new("RGB", (300, 200), "red").save(buf, "PNG")
        buf.seek(0)
        r = self.post(c, "/account/photo", {"photo": (buf, "me.png")}, token_page="/profile", content_type="multipart/form-data")
        self.assertIn("flash ok", r.get_data(as_text=True))
        r = self.post(c, "/account/photo", {"photo": (io.BytesIO(b"not a picture"), "x.png")}, token_page="/profile", content_type="multipart/form-data")
        self.assertIn("flash err", r.get_data(as_text=True))

    # ---------- admin
    def admin(self):
        return self.login("admin", "admin123", "admin")[0]

    def test_admin_pages_open(self):
        c = self.admin()
        for path in ("/admin", "/admin/appts", "/admin/appts?scope=all&q=ali", "/admin/appts/new", "/admin/patients", "/admin/patients/new",
                     "/admin/doctors", "/admin/doctors?spec=Cardiology&active=1", "/admin/doctors/new", "/admin/schedule",
                     "/admin/waiting", "/admin/settings", "/admin/more"):
            self.assertEqual(c.get(path).status_code, 200, path)
        self.assertEqual(c.get("/home").status_code, 302)                      # admin has no patient home
        for lang in ("zh", "ms"):
            c.get(f"/lang/{lang}")
            self.assertEqual(c.get("/admin").status_code, 200)

    def test_admin_patient_crud(self):
        c = self.admin()
        base = {"name": "New Walkin", "ic": "880808-10-1234", "phone": "012-9990000", "emerg": "019-8887777", "dob": "", "gender": "female"}
        r = self.post(c, "/admin/patients/new", dict(base, ic="12"), token_page="/admin/patients/new")
        self.assertIn("flash err", r.get_data(as_text=True))
        r = self.post(c, "/admin/patients/new", base, token_page="/admin/patients/new")
        self.assertIn("New Walkin", r.get_data(as_text=True))
        r = self.post(c, "/admin/patients/new", base, token_page="/admin/patients/new")      # same IC
        self.assertIn("flash err", r.get_data(as_text=True))
        pid = re.search(r'href="/admin/patients/([A-Z]\d+)"[^>]*>(?:(?!</a>).)*New Walkin', c.get("/admin/patients").get_data(as_text=True), re.S).group(1)
        self.assertEqual(c.get(f"/admin/patients/{pid}").status_code, 200)
        r = self.post(c, f"/admin/patients/{pid}/delete", token_page="/admin/patients")
        self.assertIn("flash ok", r.get_data(as_text=True))

    def test_admin_doctor_and_schedule(self):
        c = self.admin()
        d = {"name": "Dr. Test Case", "spec": "Cardiology", "phone": "0123334444", "qual": "MBBS", "lic": "MMC 1", "active": "1"}
        r = self.post(c, "/admin/doctors/new", dict(d, qual=""), token_page="/admin/doctors/new")
        self.assertIn("flash err", r.get_data(as_text=True))
        r = self.post(c, "/admin/doctors/new", d, token_page="/admin/doctors/new")
        self.assertIn("Dr. Test Case", r.get_data(as_text=True))
        did = re.search(r'/admin/doctors/([A-Z]\d+)"[^>]*>.{0,300}?Dr\. Test Case', c.get("/admin/doctors").get_data(as_text=True), re.S).group(1)
        day = (date.today() + timedelta(days=3)).isoformat()
        form = {"doctor": did, "date": day, "start": "09:00", "end": "11:00", "slot": "30", "weeks": "2"}
        r = self.post(c, "/admin/schedule", form, token_page="/admin/schedule")
        self.assertIn("2 schedule", r.get_data(as_text=True))
        r = self.post(c, "/admin/schedule", dict(form, weeks="1"), token_page="/admin/schedule")
        self.assertIn("flash err", r.get_data(as_text=True))                   # overlap
        self.assertEqual(c.get(f"/admin/schedule?doctor={did}&date={day}").status_code, 200)
        # a patient can now find the new doctor
        pc, _ = self.login("tan_ah_kow")
        self.assertIn("Dr. Test Case", pc.get(f"/book?sym=chest&date={day}").get_data(as_text=True))
        # admin books for a patient, then the doctor cannot be deleted
        r = self.post(c, "/admin/appts/new", {"patient": "P0001", "doctor": did, "date": day, "time": "09:30", "reason": "check", "do": "save"}, token_page="/admin/appts/new")
        self.assertIn("flash ok", r.get_data(as_text=True))
        r = self.post(c, f"/admin/doctors/{did}/delete", token_page="/admin/doctors")
        self.assertIn("flash err", r.get_data(as_text=True))
        # step "show times" lists free times
        r = self.post(c, "/admin/appts/new", {"patient": "P0002", "doctor": did, "date": day, "show": 1}, token_page="/admin/appts/new")
        self.assertIn('value="09:00"', r.get_data(as_text=True))
        self.assertNotIn('value="09:30"', r.get_data(as_text=True))           # already taken

    def test_admin_appointment_actions_and_waiting(self):
        c = self.admin()
        html = c.get("/admin/appts?scope=all").get_data(as_text=True)
        ids = re.findall(r'/admin/appts/([A-Z]\d+)"', html)
        self.assertTrue(ids)
        self.assertEqual(c.get(f"/admin/appts/{ids[0]}").status_code, 200)
        w = c.get("/admin/waiting").get_data(as_text=True)
        self.assertIn("Offer free slot", w)

    def test_admin_settings(self):
        c = self.admin()
        r = self.post(c, "/account/username", {"nu": "ab", "nup": "admin123"}, token_page="/admin/settings")
        self.assertIn("flash err", r.get_data(as_text=True))
        r = self.post(c, "/account/password", {"op": "bad", "np": "Newadmin@1", "np2": "Newadmin@1"}, token_page="/admin/settings")
        self.assertIn("flash err", r.get_data(as_text=True))

    def test_logout(self):
        c, _ = self.login("ali_hassan")
        r = self.post(c, "/logout", token_page="/profile")
        self.assertEqual(c.get("/home").status_code, 302)


if __name__ == "__main__":
    unittest.main()
