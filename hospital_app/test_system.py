"""Run: python test_system.py   (tests the logic, no GUI needed)"""
import os
import tempfile
import unittest
from datetime import date, timedelta
from database import Database
from services import HospitalSystem, AppError, dob_from_ic, password_rules, SAMPLE_PASSWORD, SAMPLE_PATIENTS


class TestSystem(unittest.TestCase):
    def setUp(self):
        self.s = HospitalSystem(Database(":memory:"))
        self.s.load_demo_data()
        self.p1 = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male")
        self.p2 = self.s.patients.add("950202081111", "Siti", "0123456780", "1995-02-02", "female")
        self.d = self.s.doctors.all()[0]["id"]
        self.day = [x for x in self.s.schedules.dates(self.d) if x > date.today().isoformat()][0]
        self.t = self.s.booking.free_times(self.d, self.day)

    def tearDown(self):
        self.s.db.close()

    def test_admin_login_and_change_password(self):
        u = self.s.auth.login("admin", "admin123")
        self.assertEqual(u["role"], "admin")
        self.s.auth.change_password(u["id"], "admin123", "NewPass@1", "NewPass@1")
        with self.assertRaises(AppError):
            self.s.auth.login("admin", "admin123")
        self.assertEqual(self.s.auth.login("admin", "NewPass@1")["role"], "admin")

    def test_register_and_login(self):
        self.s.auth.register("990303091234", "Bob", "0123456711", "1999-03-03", "male", "bob_99", "Secret@1", "Secret@1")
        self.assertEqual(self.s.auth.login("BOB_99", "Secret@1")["role"], "patient")
        with self.assertRaises(AppError):      # same username
            self.s.auth.register("990404091234", "Bobby", "0123456712", "1999-04-04", "male", "bob_99", "Secret@1", "Secret@1")
        with self.assertRaises(AppError):      # same IC
            self.s.auth.register("990303091234", "Bob", "0123456711", "1999-03-03", "male", "bob_98", "Secret@1", "Secret@1")
        with self.assertRaises(AppError):      # weak password
            self.s.auth.register("990505091234", "Cat", "0123456713", "1999-05-05", "female", "cat_99", "123", "123")

    def test_day_status_and_grey_slots(self):
        self.assertEqual(self.s.booking.day_status(self.d, self.day), "free")
        self.s.booking.book(self.p1, self.d, self.day, self.t[0])
        states = dict(self.s.booking.slot_states(self.d, self.day))
        self.assertFalse(states[self.t[0]])       # booked slot is not free (grey in the app)
        for t in self.t[1:]:
            self.s.booking.book(self.p2, self.d, self.day, t)
        self.assertEqual(self.s.booking.day_status(self.d, self.day), "full")

    def test_admin_edit_and_stats(self):
        a = self.s.booking.book(self.p1, self.d, self.day, self.t[0], "cough")
        self.s.booking.update(a, self.d, self.day, self.t[1], "checkup", "booked")
        self.assertEqual(self.s.booking.get(a)["time"], self.t[1])
        self.assertEqual(self.s.booking.full(a)["patient_name"], "Ali")
        self.assertGreaterEqual(self.s.booking.stats()["upcoming"], 1)
        self.s.booking.delete(a)
        self.assertIsNone(self.s.booking.get(a))

    def test_step_checks_and_role_login(self):
        with self.assertRaises(AppError):
            self.s.patients.check_fields(name="", ic="")          # empty box is not allowed to go Next
        with self.assertRaises(AppError):
            self.s.patients.check_fields(phone="", dob="")
        self.s.patients.check_fields(name="A", ic="010203-04-0123", phone="012-34567890", dob="2000-01-31")
        with self.assertRaises(AppError):
            self.s.auth.login("admin", "admin123", "patient")     # admin cannot use the patient page
        self.s.auth.register("990303091234", "Bob", "012-3456789", "1999-03-03", "male", "bob_99", "Secret@1", "Secret@1")
        with self.assertRaises(AppError):
            self.s.auth.login("bob_99", "Secret@1", "admin")       # patient cannot use the admin page
        self.assertEqual(self.s.auth.login("bob_99", "Secret@1", "patient")["role"], "patient")

    def test_duplicate_ic(self):
        with self.assertRaises(AppError):
            self.s.patients.add("900101-07-1234", "Other", "0123456789", "1990-01-01", "male")

    def test_validation(self):
        for args in [("123", "A", "0123456789", "1990-01-01"), ("111111111111", "", "0123456789", "1990-01-01"),
                     ("111111111111", "A", "12", "1990-01-01"), ("111111111111", "A", "0123456789", "2999-01-01")]:
            with self.assertRaises(AppError):
                self.s.patients.add(*args, "male")

    def test_double_booking(self):
        self.s.booking.book(self.p1, self.d, self.day, self.t[0])
        with self.assertRaises(AppError):
            self.s.booking.book(self.p2, self.d, self.day, self.t[0])

    def test_cancel_and_waiting_list(self):
        # fill the whole day, so Siti must wait
        ids = [self.s.booking.book(self.p1, self.d, self.day, t) for t in self.t]
        self.s.waiting.add(self.p2, self.d, self.day)
        entry = self.s.waiting.entries(self.p2)[0]
        self.assertIsNone(self.s.waiting.slot_for_patient(entry))     # nothing free yet
        appt = self.s.changes.cancel(ids[0])                          # a slot is freed
        slot = self.s.waiting.slot_for_patient(entry)
        self.assertEqual(slot, appt["time"])                          # first in line is offered the freed slot
        self.s.waiting.accept(self.d, self.day, slot, entry)
        self.assertEqual(len(self.s.booking.for_patient(self.p2)), 1)
        self.assertEqual(len(self.s.waiting.entries(self.p2)), 0)

    def test_erd_links(self):
        """ERD: waiting list is offered an appointment, notification is about an appointment."""
        ids = [self.s.booking.book(self.p1, self.d, self.day, t) for t in self.t]
        self.s.waiting.add(self.p2, self.d, self.day)
        entry = self.s.waiting.entries(self.p2)[0]
        self.assertEqual(entry["patient_id"], self.p2)
        self.assertEqual(entry["doctor_id"], self.d)
        self.assertIsNone(entry["appointment_id"])
        self.s.changes.cancel(ids[0])
        aid = self.s.waiting.accept(self.d, self.day, self.s.waiting.slot_for_patient(entry), entry)
        row = self.s.db.one("SELECT * FROM waiting_list WHERE id=?", (entry["id"],))
        self.assertEqual((row["status"], row["appointment_id"]), ("booked", aid))
        n = self.s.db.one("SELECT appointment_id FROM notifications WHERE patient_id=? AND key='n_booked'", (self.p2,))
        self.assertEqual(n["appointment_id"], aid)
        self.s.booking.delete(aid)                      # deleting keeps the rows, link is cleared
        row = self.s.db.one("SELECT * FROM waiting_list WHERE id=?", (entry["id"],))
        self.assertIsNone(row["appointment_id"])
        for i in ids[1:]:
            self.s.changes.cancel(i)
        self.s.db.run("UPDATE appointments SET status='completed' WHERE doctor_id=?", (self.d,))
        self.s.doctors.delete(self.d)                   # doctor delete must not break on the links

    def test_reschedule(self):
        a = self.s.booking.book(self.p1, self.d, self.day, self.t[0])
        self.s.changes.reschedule(a, self.day, self.t[1])
        self.assertEqual(self.s.booking.get(a)["time"], self.t[1])
        self.assertIn(self.t[0], self.s.booking.free_times(self.d, self.day))

    def test_schedule_overlap(self):
        with self.assertRaises(AppError):
            self.s.schedules.add(self.d, self.day, "10:00", "11:00", 30)

    def test_cannot_delete_with_appointment(self):
        self.s.booking.book(self.p1, self.d, self.day, self.t[0])
        with self.assertRaises(AppError):
            self.s.patients.delete(self.p1)

    # ---------------------------------------------------------------- new features
    def test_birthday_from_ic(self):
        self.assertEqual(dob_from_ic("010203-04-0123"), "2001-02-03")      # 01 = year -> 2001
        self.assertEqual(dob_from_ic("550615-07-5031"), "1955-06-15")      # 55 -> 1955
        self.assertEqual(dob_from_ic("600101-01-1111"), "1960-01-01")      # 60 -> 1960
        self.assertEqual(dob_from_ic("990231-07-0344"), None)               # 31 Feb does not exist
        self.assertEqual(dob_from_ic("991301-07-0344"), None)               # month 13
        self.assertIsNone(dob_from_ic("12"))
        with self.assertRaises(AppError):
            self.s.patients.check_fields(ic="990231-07-0344")

    def test_dob_filled_when_missing(self):
        pid = self.s.patients.add("040505-07-0123", "Zed", "0123456700", "", "male")
        self.assertEqual(self.s.patients.get(pid)["dob"], "2004-05-05")

    def test_password_rules(self):
        self.assertEqual(password_rules("abc"), (False, False, False))
        self.assertEqual(password_rules("abcdefgh"), (True, False, False))
        self.assertEqual(password_rules("Abcdefgh"), (True, True, False))
        self.assertEqual(password_rules("Abcdef@h"), (True, True, True))
        for bad in ("abcdefg@", "Abcdefgh", "Ab@1", "abcdefgh1"):
            with self.assertRaises(AppError):
                self.s.auth.register("990606091234", "Dan", "0123456714", "1999-06-06", "male", "dan_99", bad, bad)
        self.s.auth.register("990606091234", "Dan", "0123456714", "1999-06-06", "male", "dan_99", "Dan@12345", "Dan@12345")

    def test_sample_accounts(self):
        for user, name, ic, phone, gender in SAMPLE_PATIENTS:
            self.assertEqual(self.s.auth.login(user, SAMPLE_PASSWORD, "patient")["role"], "patient")
        with self.assertRaises(AppError):           # sample patient already has an account
            self.s.auth.check_ic_available("900101-07-1235", "Ali Hassan")
        self.s.auth.check_ic_available("850505-01-5001", "Walk In Patient")   # admin-made record, can register
        with self.assertRaises(AppError):
            self.s.auth.check_ic_available("850505-01-5001", "Someone Else")

    def test_many_doctor_types(self):
        specs = {d["specialty"] for d in self.s.doctors.all()}
        self.assertGreaterEqual(len(specs), 12)
        self.assertGreaterEqual(len(self.s.doctors.all()), 20)

    def test_symptom_guide(self):
        g = self.s.guide
        names = {d["specialty"] for d in g.doctors_for("chest")}
        self.assertEqual(names, {"Cardiology", "General Practice"})
        self.assertEqual(g.doctors_for("chest")[0]["specialty"], "Cardiology")      # best match first
        self.assertEqual({d["specialty"] for d in g.doctors_for("tooth")}, {"Dentistry"})
        day = [x for x in self.s.schedules.dates(g.doctors_for("skin")[0]["id"]) if x > date.today().isoformat()][0]
        opts = g.options("skin", day)
        self.assertTrue(opts and all(o["doctor"]["specialty"] == "Dermatology" for o in opts))
        self.assertIn(g.day_status("skin", day), ("free", "full"))
        for key in g.keys():                                   # every symptom has at least one doctor
            self.assertTrue(g.doctors_for(key), key)

    def test_profile_photo(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            s = HospitalSystem(Database(":memory:"), tmp)
            s.load_demo_data()
            uid = s.auth.login("ali_hassan", SAMPLE_PASSWORD, "patient")["id"]
            src = os.path.join(tmp, "me.jpg")
            Image.new("RGB", (400, 200), (200, 50, 50)).save(src)
            path = s.photos.set_photo(uid, src)
            self.assertEqual(Image.open(path).size, (256, 256))       # cropped to a square
            self.assertEqual(s.photos.for_user(uid), path)
            bad = os.path.join(tmp, "bad.jpg")
            with open(bad, "w") as f:
                f.write("not a picture")
            with self.assertRaises(AppError):
                s.photos.set_photo(uid, bad)
            s.photos.remove_photo(uid)
            self.assertIsNone(s.photos.for_user(uid))

    def test_admin_reset_password(self):
        pid = self.s.auth.account_of(self.s.patients.by_ic("900101-07-1235")["id"])["patient_id"]
        self.s.auth.reset_password(pid)
        self.assertEqual(self.s.auth.login("ali_hassan", "Reset@123")["role"], "patient")

    def test_notifications(self):
        n = self.s.notes
        ali = self.s.patients.by_ic("900101-07-1235")["id"]
        self.s.db.run("DELETE FROM appointments WHERE patient_id=?", (ali,))
        n.clear(ali)
        a = self.s.booking.book(ali, self.d, self.day, self.t[0])
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_booked")
        self.assertEqual(n.unread(ali), 1)
        n.mark_read(ali)
        self.assertEqual(n.unread(ali), 0)
        # admin changes the time, then the doctor
        self.s.booking.update(a, self.d, self.day, self.t[1], "", "booked")
        last = n.for_patient(ali)[0]
        self.assertEqual((last["key"], last["params"]["time"], last["params"]["old_time"]), ("n_changed", self.t[1], self.t[0]))
        other = [d["id"] for d in self.s.doctors.all() if d["id"] != self.d and self.s.booking.free_times(d["id"], self.day)][0]
        free = self.s.booking.free_times(other, self.day)[0]
        self.s.booking.update(a, other, self.day, free, "", "booked")
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_changed")
        # waiting list removal, cancel, delete
        self.s.waiting.add(ali, self.d, self.day)
        self.s.waiting.remove(self.s.waiting.entries(ali)[0]["id"])
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_wait_removed")
        self.s.changes.cancel(a)
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_cancelled")
        # password changed by admin and by the patient
        self.s.auth.reset_password(ali)
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_pass_reset")
        uid = self.s.auth.login("ali_hassan", "Reset@123")["id"]
        self.s.auth.change_password(uid, "Reset@123", "Newer@123", "Newer@123")
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_pass_changed")
        n.clear(ali)
        self.assertEqual(n.for_patient(ali), [])

    def test_waiting_patient_told_when_time_free(self):
        ids = [self.s.booking.book(self.p1, self.d, self.day, t) for t in self.t]
        self.s.waiting.add(self.p2, self.d, self.day)
        self.s.notes.clear(self.p2)
        self.s.changes.cancel(ids[0])
        msg = self.s.notes.for_patient(self.p2)[0]
        self.assertEqual((msg["key"], msg["params"]["time"]), ("n_slot_free", self.t[0]))

    def test_urgent_symptom_and_earliest_slot(self):
        g = self.s.guide
        self.assertTrue(g.is_urgent("chest") and g.is_urgent("breath"))
        self.assertFalse(g.is_urgent("skin"))
        e = g.earliest("fever")
        self.assertIsNotNone(e)
        self.assertEqual(e["doctor"]["specialty"], "General Practice")
        self.assertIn(e["time"], self.s.booking.free_times(e["doctor"]["id"], e["date"]))
        # nobody earlier: every suitable doctor has no earlier free time
        for d in g.doctors_for("fever"):
            for day in self.s.schedules.dates(d["id"]):
                if day < e["date"]:
                    self.assertEqual(self.s.booking.free_times(d["id"], day), [])

    def test_reminder_within_24_hours_only_once(self):
        from datetime import datetime, timedelta
        n = self.s.notes
        ali = self.s.patients.by_ic("900101-07-1235")["id"]
        self.s.db.run("DELETE FROM appointments WHERE patient_id=?", (ali,))     # ignore the sample bookings
        n.clear(ali)
        soon = datetime.now() + timedelta(hours=3)
        later = datetime.now() + timedelta(days=3)
        for when in (soon, later):
            self.s.db.run("INSERT INTO appointments(patient_id,doctor_id,date,time,status) VALUES(?,?,?,?,'booked')",
                          (ali, self.d, when.strftime("%Y-%m-%d"), when.strftime("%H:%M")))
        self.assertEqual(n.remind_upcoming(ali), 1)
        self.assertEqual(n.remind_upcoming(ali), 0)          # not repeated
        self.assertEqual([x["key"] for x in n.for_patient(ali)], ["n_reminder"])
        n.clear(ali)
        self.s.auth.login("ali_hassan", SAMPLE_PASSWORD, "patient")   # login also reminds
        self.assertEqual(n.for_patient(ali)[0]["key"], "n_reminder")

    def test_doctor_pictures(self):
        d = [x for x in self.s.doctors.all() if x["name"] == "Dr. Aisyah Rahman"][0]
        from services import DoctorManager
        self.assertTrue(DoctorManager.photo_file(d["photo"]))
        self.assertTrue(all(DoctorManager.photo_file(x["photo"]) for x in self.s.doctors.all() if x["name"] in
                            [n for n, *_ in __import__("services").DEMO_DOCTORS]))

    def test_change_and_remove_doctor_picture(self):
        from PIL import Image
        from services import DoctorManager
        dm = self.s.doctors
        did = self.d
        dm.set_photo_image(did, Image.new("RGB", (300, 200), (200, 50, 50)))
        path = DoctorManager.photo_file(dm.get(did)["photo"])
        self.assertTrue(path and Image.open(path).size == (256, 256))
        dm.remove_photo(did)
        self.assertIsNone(DoctorManager.photo_file(dm.get(did)["photo"]))
        self.assertFalse(os.path.exists(path))
        dm.set_demo_photos()                                   # a removed picture is not put back
        self.assertIsNone(DoctorManager.photo_file(dm.get(did)["photo"]))

    def test_photo_from_camera_image(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            s = HospitalSystem(Database(":memory:"), tmp)
            s.load_demo_data()
            uid = s.auth.login("ali_hassan", SAMPLE_PASSWORD, "patient")["id"]
            frame = Image.new("RGB", (640, 480), (10, 120, 200)).rotate(90, expand=True)     # rotated picture
            path = s.photos.set_photo_image(uid, frame)
            self.assertEqual(Image.open(path).size, (256, 256))


class TestNewRules(unittest.TestCase):
    """Emergency number, doctor qualification and licence, admin cannot change a patient's password."""
    def setUp(self):
        self.s = HospitalSystem(Database(":memory:"))
        self.s.load_demo_data()

    def tearDown(self):
        self.s.db.close()

    def test_register_needs_emergency_number(self):
        a = self.s.auth
        with self.assertRaises(AppError) as e:
            a.register("990303091234", "Bob", "0123456711", "1999-03-03", "male", "bob_99", "Secret@1", "Secret@1", emergency="123")
        self.assertEqual(e.exception.key, "msg_emergency_bad")
        u = a.register("990303091234", "Bob", "0123456711", "1999-03-03", "male", "bob_99", "Secret@1", "Secret@1", emergency="012-2223333")
        self.assertEqual(self.s.patients.get(u["patient_id"])["emergency"], "012-2223333")

    def test_error_messages_for_ic_password_date(self):
        keys = {}
        for label, ic in (("short", "9001011"), ("date", "991399-07-1234")):
            with self.assertRaises(AppError) as e:
                self.s.patients.check_fields(ic=ic)
            keys[label] = e.exception.key
        self.assertEqual(keys, {"short": "msg_ic_bad", "date": "msg_ic_date"})
        with self.assertRaises(AppError) as e:
            self.s.patients.check_fields(dob="2999-01-01")
        self.assertEqual(e.exception.key, "msg_dob_bad")
        with self.assertRaises(AppError) as e:
            self.s.auth.check_new_password("abc")
        self.assertEqual(e.exception.key, "msg_pass_bad")

    def test_admin_edit_keeps_password_and_reset_is_temporary(self):
        u = self.s.auth.login("ali_hassan", SAMPLE_PASSWORD, "patient")
        pid = u["patient_id"]
        p = self.s.patients.get(pid)
        self.s.patients.update(pid, p["ic"], "Ali Hassan B", p["phone"], p["dob"], p["gender"], "0192225555")
        self.assertEqual(self.s.patients.get(pid)["emergency"], "019-2225555")
        self.s.auth.login("ali_hassan", SAMPLE_PASSWORD, "patient")        # password is not changed by an edit
        self.s.auth.reset_password(pid)
        self.s.auth.login("ali_hassan", "Reset@123", "patient")

    def test_doctor_needs_qualification_and_licence(self):
        d = self.s.doctors
        with self.assertRaises(AppError):
            d.add("Dr. Test", "ENT", "0123456789", 1, "", "MMC 1")
        with self.assertRaises(AppError):
            d.add("Dr. Test", "ENT", "0123456789", 1, "MBBS", "")
        did = d.add("Dr. Test", "ENT", "0123456789", 1, "MBBS (UM)", "MMC 99999")
        d.update(did, "Dr. Test", "ENT", "0123456789", 1, "MBBS, MMed (ENT)", "MMC 99999")
        row = d.get(did)
        self.assertEqual((row["qualification"], row["license"]), ("MBBS, MMed (ENT)", "MMC 99999"))
        self.assertTrue(all(x["qualification"] and x["license"] for x in d.all() if x["name"].startswith("Dr.") and x["id"] != did))


class TestBugFixes(unittest.TestCase):
    """Bugs found while testing the app."""
    def setUp(self):
        self.s = HospitalSystem(Database(":memory:"))
        self.s.load_demo_data()
        self.d = self.s.doctors.all()[0]["id"]

    def tearDown(self):
        self.s.db.close()

    def test_schedule_without_date_or_bad_slot_is_refused(self):
        sc = self.s.schedules
        later = (date.today() + timedelta(days=60)).isoformat()
        for args in ((None, "09:00", "12:00", "30"), ("", "09:00", "12:00", "30")):
            with self.assertRaises(AppError):
                sc.add_weekly(self.d, *args)
        for slot in (0, -15, "x"):                     # 0 used to make all_times() loop forever
            with self.assertRaises(AppError):
                sc.add(self.d, later, "09:00", "12:00", slot)
        with self.assertRaises(AppError):
            sc.add(self.d, later, "9am", "12:00", 30)

    def test_reminder_not_skipped_by_similar_id(self):
        """A reminder for visit 51 must not count as a reminder for visit 5."""
        from datetime import datetime
        pid = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male", "0123456789")
        soon = datetime.now() + timedelta(hours=2)
        day, t = soon.strftime("%Y-%m-%d"), soon.strftime("%H:%M")
        cur = self.s.db.conn.execute("INSERT INTO appointments(patient_id,doctor_id,date,time) VALUES(?,?,?,?)",
                                     (pid, self.d, day, t))
        self.s.db.conn.commit()
        aid = cur.lastrowid
        self.s.notes.add(pid, "n_reminder", doctor="x", date=day, time=t, appt=int(f"{aid}1"))
        self.assertEqual(self.s.notes.remind_upcoming(pid), 1)
        self.assertEqual(self.s.notes.remind_upcoming(pid), 0)

    def test_delete_patient_removes_messages(self):
        pid = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male", "0123456789")
        self.s.notes.add(pid, "n_pass_reset")
        self.s.patients.delete(pid)
        self.assertEqual(self.s.notes.unread(pid), 0)

    def test_picture_paths_work_on_any_computer(self):
        from services import picture_path, stored_path, APP_DIR
        self.assertTrue(picture_path("assets\\patients\\ali_hassan.png"))      # saved on Windows
        self.assertTrue(picture_path("assets/patients/ali_hassan.png"))
        self.assertIsNone(picture_path("none"))
        self.assertEqual(stored_path(os.path.join(APP_DIR, "photos", "user_1.png")), "photos/user_1.png")

    def test_restoring_cancelled_visit_tells_patient(self):
        b = self.s.booking
        pid = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male", "0123456789")
        day = [x for x in self.s.schedules.dates(self.d) if x > date.today().isoformat()][0]
        t = b.free_times(self.d, day)[0]
        aid = b.book(pid, self.d, day, t)
        self.s.changes.cancel(aid)
        self.s.notes.mark_read(pid)
        b.update(aid, self.d, day, t, "", "booked")
        self.assertEqual(self.s.notes.for_patient(pid)[0]["key"], "n_booked")

    def test_dashboard_waiting_count_ignores_past_days(self):
        pid = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male", "0123456789")
        before = self.s.booking.stats()["waiting"]
        self.s.db.run("INSERT INTO waiting_list(patient_id,doctor_id,date) VALUES(?,?,?)",
                      (pid, self.d, (date.today() - timedelta(days=3)).isoformat()))
        self.assertEqual(self.s.booking.stats()["waiting"], before)
        self.assertEqual(len(self.s.waiting.entries()), before)


class TestDataDictionary(unittest.TestCase):
    """Rules from the data dictionary: code IDs, gender list, phone format, picture and qualification limits."""

    def setUp(self):
        self.s = HospitalSystem(Database(":memory:"), tempfile.mkdtemp())

    def test_ids_are_codes(self):
        p = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male")
        d = self.s.doctors.add("Dr. A", "ENT", "0123456789", 1, "MBBS", "MMC 61000")
        self.assertEqual((p, d), ("P0001", "D0001"))
        self.assertEqual(self.s.patients.add("950202081111", "Siti", "0123456780", "1995-02-02", "female"), "P0002")
        self.assertEqual(self.s.db.run("INSERT INTO schedules(doctor_id,date,start,end,slot_min) VALUES(?,?,?,?,?)",
                                       (d, "2030-01-01", "09:00", "10:00", 30)), "S0001")

    def test_phone_is_saved_with_a_dash(self):
        p = self.s.patients.add("900101071234", "Ali", "0123456789", "1990-01-01", "male", "01122334455")
        row = self.s.patients.get(p)
        self.assertEqual((row["phone"], row["emergency"]), ("012-3456789", "011-22334455"))

    def test_gender_choices(self):
        for n, g in enumerate(("female", "other", "not_say")):
            self.s.patients.add(f"90010107{n}234", f"P{n}", "0123456789", "1990-01-01", g)
        with self.assertRaises(AppError):
            self.s.patients.add("900101079999", "X", "0123456789", "1990-01-01", "robot")

    def test_qualification_is_required_and_has_200_words(self):
        d = self.s.doctors
        d.add("Dr. A", "ENT", "", 1, " ".join(["word"] * 200), "MMC 1")
        with self.assertRaises(AppError) as e:
            d.add("Dr. B", "ENT", "", 1, " ".join(["word"] * 201), "MMC 2")
        self.assertEqual(e.exception.key, "msg_qual_long")
        with self.assertRaises(AppError):
            d.add("Dr. C", "ENT", "", 1, None, "MMC 3")

    def test_picture_max_2mb_and_type(self):
        from PIL import Image
        folder = tempfile.mkdtemp()
        ok = os.path.join(folder, "a.png")
        Image.new("RGB", (20, 20)).save(ok)
        self.s.photos.load(ok)
        bad_type = os.path.join(folder, "a.gif")
        Image.new("RGB", (20, 20)).save(bad_type)
        with self.assertRaises(AppError):
            self.s.photos.load(bad_type)
        big = os.path.join(folder, "big.png")
        with open(big, "wb") as f:
            f.write(b"0" * (2 * 1024 * 1024 + 1))
        with self.assertRaises(AppError):
            self.s.photos.load(big)

    def test_old_database_with_number_ids_is_upgraded(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        import sqlite3
        c = sqlite3.connect(path)
        c.executescript("""
        CREATE TABLE patients(id INTEGER PRIMARY KEY AUTOINCREMENT, ic TEXT, name TEXT, phone TEXT, dob TEXT, gender TEXT);
        CREATE TABLE doctors(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, specialty TEXT, phone TEXT, active INTEGER);
        CREATE TABLE schedules(id INTEGER PRIMARY KEY AUTOINCREMENT, doctor_id INTEGER, date TEXT, start TEXT, end TEXT, slot_min INTEGER);
        CREATE TABLE appointments(id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, doctor_id INTEGER, date TEXT, time TEXT, status TEXT, reason TEXT);
        CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT, role TEXT, patient_id INTEGER);
        CREATE TABLE waiting_list(id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, doctor_id INTEGER, date TEXT, status TEXT, created TEXT);
        CREATE TABLE notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id INTEGER, key TEXT, params TEXT, created TEXT, seen INTEGER);
        INSERT INTO patients VALUES(7,'900101071234','Ali','0123456789','1990-01-01','male');
        INSERT INTO doctors VALUES(3,'Dr. A','ENT','0123456789',1);
        INSERT INTO appointments VALUES(5,7,3,'2030-01-01','09:00','booked','');
        INSERT INTO users VALUES(1,'ali','x','patient',7);
        INSERT INTO waiting_list VALUES(2,7,3,'2030-01-01','waiting','2030-01-01');
        """)
        c.commit()
        c.close()
        db = Database(path)
        self.assertEqual(db.one("SELECT id FROM patients")["id"], "P0007")
        a = db.one("SELECT * FROM appointments")
        self.assertEqual((a["id"], a["patient_id"], a["doctor_id"]), ("A0005", "P0007", "D0003"))
        self.assertEqual(db.one("SELECT patient_id FROM users")["patient_id"], "P0007")
        self.assertEqual(db.one("SELECT doctor_id,appointment_id FROM waiting_list")["doctor_id"], "D0003")
        self.assertEqual(db.run("INSERT INTO patients(ic,name,phone,dob,gender) VALUES(?,?,?,?,?)",
                                ("1", "B", "0", "x", "male")), "P0008")


if __name__ == "__main__":
    unittest.main()
