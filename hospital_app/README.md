# Hospital Appointment Scheduling and Management System
Python + Tkinter desktop app (OOP). Languages: English / 中文 / Bahasa Malaysia (buttons at the top).

## Run
    pip install pillow opencv-python      (opencv is only for the camera button)
    py -3.13 main.py          (or: python main.py)
Tkinter comes with the normal Python installer from python.org (Windows/macOS).
On Linux: `sudo apt install python3-tk`.

## Logins for testing
| Who | Username | Password |
|---|---|---|
| Administrator | `admin` | `admin123` (change it in the top-right menu > Settings) |
| Sample patients | `ali_hassan`, `siti_nur`, `tan_ah_kow`, `mei_ling`, `kumar_s`, `nurul_a`, `jason_lee`, `grandma_lim` | `Patient@123` |

`Walk In Patient` (IC 850505-01-5001) is a record made by the admin with no login yet.
Register with the same IC and the same name to test the "link to existing record" rule.

## What is new in this version
* IC gives the birthday automatically: `YY MM DD` (01 = year, 02 = month, 03 = day). 50-99 = 1950-1999, small numbers = 2000s. A wrong date (e.g. 31 Feb) is refused.
* Password rule: 8+ characters, 1 capital letter, 1 special character. Three tick marks turn green while you type.
* Patients do **not** choose a doctor. They choose a problem (symptom), then a date, and the app shows the suitable doctors and their free times.
  Grey times are taken and cannot be picked. A full day lets the patient join the waiting list.
* 20 sample doctors in 13 specialties, with working hours for the next 45 days.
* The 8 sample patients have profile pictures (assets/patients). Profile picture: Profile > Change picture (admin: Settings). The picture is shown in lists and the top bar.
* Admin can add / edit / delete doctors, patients, appointments and working hours, and can reset a patient password to `Reset@123`.

## Added in this update
* **Doctors tab:** the three-dot button opens a filter. Pick the type of doctor (and available / not available) instead of typing.
* **Sort:** every list has a sort bar. `A-Z ↥` / `Z-A ↧` for names, `1-9 ↥` / `9-1 ↧` for dates and numbers.
* **Profile picture:** Change picture > choose from files or take a photo with the camera. Then turn it 90° left or right and press Confirm.
* **Bell (patient):** the bell at the top shows a red number for new messages. It tells the patient when the admin or the patient changes
  an appointment (time, date, doctor, cancelled, removed, done), the waiting list (joined, removed, a free time), or the password (changed / reset).

## Test the logic (no window needed)
    python test_system.py

## Files
| File | Content |
|---|---|
| `main.py` | Window, top bar, bottom menu, pop-ups |
| `screens.py` | All pages and dialogs |
| `camera.py` | Camera (OpenCV) |
| `tkui.py` | Buttons, cards, text boxes, calendar, drop-down (drawn with Pillow) |
| `services.py` | OOP business logic: AuthManager, PatientManager, DoctorManager, ScheduleManager, AppointmentBooking, WaitingListManager, AppointmentChangeManager, SymptomGuide, ProfilePhotoManager, HospitalSystem |
| `database.py` | SQLite tables |
| `i18n.py` | English / Chinese / Malay text |
| `icons.py`, `fonts/` | Icon font |

The database file `hospital.db` and the `photos/` folder are created next to `main.py`. Delete `hospital.db` to start fresh.

## Unique features (new)
1. **Urgent-symptom safety warning** – choosing "Chest pain" or "Breathing problem" shows a red card telling the patient to call 999 or go to the Emergency Department if it is severe (`SymptomGuide.is_urgent`).
2. **Earliest free time finder** – one card shows the soonest free time among all suitable doctors for the symptom; "Use this time" fills the booking (`SymptomGuide.earliest`).
3. **Appointment reminder** – at login, a visit within the next 24 hours adds one reminder to the bell, once only (`NotificationManager.remind_upcoming`).

## Light / dark mode, logo, doctor pictures
- **Light / dark mode:** tap the moon / sun icon in the top bar. The choice is saved in `settings.json` and used the next time the app starts.
- **Logo:** HospitalBook logo on the welcome and login pages and as the window icon (`assets/logo_light.png`, `assets/logo_dark.png`).
- **Doctor pictures:** the 20 sample doctors have pictures in `assets/doctors/` (named after the doctor). They show in the Doctors list, the booking page and the appointment details.
- **Appointment details:** patients tap a booking to see a neat card (doctor picture, date, time, reason) and the Change time / Cancel buttons.
- **Change a doctor picture:** Admin > Doctors > tap a doctor. Use Change picture (file or camera, then rotate and confirm) or Remove picture.
- Doctor pictures show everywhere a doctor appears: appointment lists, details, waiting list, booking steps, reschedule and schedule pages.


## Phone web app version (Flask)

The same hospital system as a phone-size web app. It reuses `services.py`, `database.py` and `i18n.py`. Only the screens are new (`web.py`, `templates/`, `static/`).

Run on the PC:

    pip install -r requirements.txt
    python web.py

Open the address it prints (for example `http://192.168.1.5:5000`) in the phone browser. The phone must be on the same Wi-Fi.
Then use **Add to Home Screen** (iPhone: Safari Share button; Android: Chrome menu). It opens full screen like an app.

Logins are the same: `admin / admin123`, and `ali_hassan / Patient@123`.
Tests: `python test_web.py` (web pages) and `python test_system.py` (logic).
