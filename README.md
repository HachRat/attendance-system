# Attendance System

A web-based class attendance system built with Django. Lecturers show a QR code that changes every two minutes, students scan it with their phone camera, and attendance is recorded instantly. Administrators manage lecturers, courses, classes, timetables and students from a dedicated admin area.

## Features

**Lecturers**
- Start a class session and show a rotating QR code on a projector
- Watch the live count and names of students who have checked in
- Mark a student without a phone present by typing their admission number
- View attendance records grouped by week and day
- Delete the records for a day, a week or a whole semester

**Students**
- Create an account once with an admission number and a registration code
- Scan the lecturer's QR code with the normal camera app, with no extra app needed
- See each unit's weekly timetable and the classes they have attended
- Choose their own units when the institution allows it

**Administrators**
- A custom admin area at `/manage/` for lecturers, courses, classes, students and timetables
- Import students and timetables from CSV files, with ready-made templates
- Set semester dates so class counts are based on the real timetable
- Choose between fixed classes and students choosing their own units

**Anti-cheating measures**
- The QR code expires and changes every two minutes
- One phone can check in only one student per session
- Registration codes stop people creating accounts for other students

## Tech stack

- Python 3.12 or newer
- Django
- SQLite (default database)
- Plain HTML, CSS and JavaScript, with no front-end build step
- [qrcodejs](https://github.com/davidshimjs/qrcodejs) for drawing the QR code

## Getting started

```bash
git clone https://github.com/<your-username>/attendance-system.git
cd attendance-system

python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # Linux / macOS

pip install -r requirements.txt
```

Create a file named `.env` next to `manage.py`:

```
SECRET_KEY='your-secret-key-here'
```

Generate a key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Set up the database and create your admin account:

```bash
python manage.py migrate
python manage.py createsuperuser
```

Run the server:

```bash
python manage.py runserver 0.0.0.0:8000
```

To let phones on the same Wi-Fi reach it, open the site using your computer's IP address (for example `http://192.168.1.20:8000`), not `localhost`. The QR code uses the address you opened.

## How to use it

1. **Admin:** log in at `/login/` and open **Manage**.
2. Add **lecturers**, then **courses** (each course has one lecturer).
3. Optionally add **classes** and choose whether units are fixed per class or chosen by students.
4. Import **students** from a CSV (see below). Each student gets a one-time registration code.
5. Set the **semester dates** and add the **timetable**.
6. Give students their registration codes. Each student registers once at `/register/`.
7. **Lecturer:** log in, press **Start session** and show the QR code. Students scan it.

### CSV formats

Students (`admission_number`, `full_name`, plus a `course_code` or a `class`):

```csv
admission_number,full_name,class,course_code
SD/001/2025,Jane Wanjiku,Year 2 A,
SD/002/2025,Brian Otieno,,SD101
```

Timetable:

```csv
course_code,weekday,start,end,room
SD101,Monday,08:00,10:00,Lab 2
SD101,Thursday,14:00,16:00,Lab 2
```

Both templates can be downloaded from the admin pages.

## Project structure

```
config/                  Django project settings and URLs
attendance/
├── models.py            Students, courses, classes, sessions, attendance, timetable
├── views.py             Lecturer and student pages, QR check-in
├── views_manage.py      Administrator pages
├── importer.py          Student CSV import
├── timetable.py         Class counting and timetable CSV import
├── static/attendance/   style.css, app.js, session.js
└── templates/attendance/
```

Colours and sizes are defined at the top of `attendance/static/attendance/style.css`, so the look of the site can be changed in one place.

## Running the tests

```bash
python manage.py test
```

## Security notes

- Never commit `.env` or `db.sqlite3`. Both are listed in `.gitignore`.
- Use made-up student data when testing or demonstrating.
- Before deploying, set `DEBUG = False`, replace `ALLOWED_HOSTS = ["*"]` with your real domain, serve the site over HTTPS and configure `STATIC_ROOT`.

## Known limitations and roadmap

- A student in the room could send a photo of the QR code to an absent friend. The short expiry and one-phone limit reduce this, but a quick headcount is still a good check.
- Public holidays are not excluded from class counts yet.
- Each student belongs to one class at a time.
- The setting for fixed classes or chosen units applies to the whole installation, so each institution runs its own copy.
- Planned: offline check-in that syncs later, reading a timetable from an uploaded image, and exporting attendance reports.

## Licence

No licence has been chosen yet.
