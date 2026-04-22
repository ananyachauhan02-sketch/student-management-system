import os
import sqlite3
import csv
import io
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    g,
    redirect,
    Response,
    jsonify,
    render_template,
    request,
    session,
    url_for,
)
from flask_mail import Mail, Message
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-in-production")
app.config["DATABASE"] = os.getenv("DATABASE_PATH", "messages.db")
app.config["ADMIN_USERNAME"] = os.getenv("ADMIN_USERNAME", "admin")
app.config["ADMIN_PASSWORD"] = os.getenv("ADMIN_PASSWORD", "admin123")
app.config["TEACHER_USERNAME"] = os.getenv("TEACHER_USERNAME", "teacher")
app.config["TEACHER_PASSWORD"] = os.getenv("TEACHER_PASSWORD", "teacher123")
app.config["STUDENT_USERNAME"] = os.getenv("STUDENT_USERNAME", "student")
app.config["STUDENT_PASSWORD"] = os.getenv("STUDENT_PASSWORD", "student123")

app.config["MAIL_SERVER"] = os.getenv("MAIL_SERVER", "smtp.gmail.com")
app.config["MAIL_PORT"] = int(os.getenv("MAIL_PORT", "587"))
app.config["MAIL_USE_TLS"] = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
app.config["MAIL_USE_SSL"] = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_DEFAULT_SENDER")
app.config["CONTACT_RECEIVER_EMAIL"] = os.getenv(
    "CONTACT_RECEIVER_EMAIL", app.config["MAIL_USERNAME"] or ""
)

mail = Mail(app)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def init_db():
    db = sqlite3.connect(app.config["DATABASE"])
    db.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','teacher','student')),
            student_id INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            section TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(name, section)
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_uid TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','inactive')),
            enrollment_date TEXT NOT NULL,
            class_id INTEGER,
            photo_path TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            class_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('present','absent')),
            marked_by_user_id INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE(student_id, date),
            FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY(marked_by_user_id) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            class_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS marks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            marks REAL NOT NULL,
            max_marks REAL NOT NULL DEFAULT 100,
            created_at TEXT NOT NULL,
            UNIQUE(exam_id, student_id, subject),
            FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS fee_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            class_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            amount REAL NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS fee_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            fee_plan_id INTEGER NOT NULL,
            amount_paid REAL NOT NULL,
            paid_on TEXT NOT NULL,
            receipt_no TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY(fee_plan_id) REFERENCES fee_plans(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            audience TEXT NOT NULL CHECK(audience IN ('all','teachers','students')),
            created_by_user_id INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY(created_by_user_id) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS teacher_class_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            teacher_user_id INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(teacher_user_id, class_id),
            FOREIGN KEY(teacher_user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(class_id) REFERENCES classes(id) ON DELETE CASCADE
        );

        -- Keep existing contact feature
        CREATE TABLE IF NOT EXISTS contact_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )

    # Lightweight migration: add new student profile fields if missing.
    existing_cols = {
        r[1] for r in db.execute("PRAGMA table_info(students)").fetchall()
    }  # {name}
    new_cols = [
        ("roll_no", "TEXT"),
        ("gender", "TEXT"),
        ("dob", "TEXT"),
        ("address", "TEXT"),
        ("guardian_name", "TEXT"),
        ("guardian_phone", "TEXT"),
        ("blood_group", "TEXT"),
        ("result_status", "TEXT"),
        ("overall_grade", "TEXT"),
    ]
    for col, col_type in new_cols:
        if col not in existing_cols:
            db.execute(f"ALTER TABLE students ADD COLUMN {col} {col_type}")

    # Seed: classes + one student + default role accounts (idempotent)
    now = datetime.utcnow().isoformat(timespec="seconds")
    db.execute(
        "INSERT OR IGNORE INTO classes (name, section, created_at) VALUES (?, ?, ?)",
        ("10", "A", now),
    )
    class_row = db.execute("SELECT id FROM classes WHERE name=? AND section=?", ("10", "A")).fetchone()
    class_id = class_row[0] if class_row else None

    # Seed dataset classes
    db.execute(
        "INSERT OR IGNORE INTO classes (name, section, created_at) VALUES (?, ?, ?)",
        ("8", "A", now),
    )
    db.execute(
        "INSERT OR IGNORE INTO classes (name, section, created_at) VALUES (?, ?, ?)",
        ("9", "A", now),
    )
    class8 = db.execute("SELECT id FROM classes WHERE name=? AND section=?", ("8", "A")).fetchone()
    class9 = db.execute("SELECT id FROM classes WHERE name=? AND section=?", ("9", "A")).fetchone()
    class8_id = class8[0] if class8 else None
    class9_id = class9[0] if class9 else None

    db.execute(
        """
        INSERT OR IGNORE INTO students
          (student_uid, roll_no, full_name, gender, dob, blood_group, email, phone, address,
           guardian_name, guardian_phone, result_status, overall_grade, status, enrollment_date, class_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "S-1001",
            "10A-01",
            "Demo Student",
            "Male",
            "2010-01-01",
            "O+",
            "student@example.com",
            "9999999999",
            "Demo Address, City",
            "Demo Guardian",
            "8888888888",
            None,
            None,
            "active",
            now[:10],
            class_id,
            now,
        ),
    )

    # Provided dataset (idempotent insert by student_uid)
    dataset = [
        ("Aarav Sharma", "101", "A+", "25/7 MG Road, Bangalore", "2008-03-15", "Rajesh Sharma", "9876543210", class8_id, "Pass", "A"),
        ("Priya Patel", "102", "B-", "45 Park Street, Mumbai", "2007-07-22", "Sunita Patel", "8765432109", class8_id, "Pass", "A"),
        ("Rahul Kumar", "103", "O+", "12 Civil Lines, Delhi", "2006-11-10", "Amit Kumar", "7654321098", class9_id, "Pass", "B+"),
        ("Sneha Gupta", "104", "AB-", "78 Green Park, Chennai", "2007-05-05", "Anita Gupta", "6543210987", class8_id, "Pass", "A-"),
        ("Vikram Singh", "105", "A-", "34 Lake View, Hyderabad", "2006-09-18", "Rajveer Singh", "5432109876", class9_id, "Fail", "C"),
        ("Anjali Reddy", "106", "B+", "56 Hill Road, Pune", "2008-01-30", "Suresh Reddy", "4321098765", class8_id, "Pass", "A"),
        ("Karthik Menon", "107", "O-", "90 Beach Road, Kochi", "2007-04-12", "Lakshmi Menon", "3210987654", class9_id, "Pass", "B"),
        ("Divya Joshi", "108", "A+", "23 Valley View, Ahmedabad", "2006-08-08", "Ramesh Joshi", "2109876543", class9_id, "Pass", "A"),
        ("Arjun Das", "109", "AB+", "67 River Side, Kolkata", "2007-12-25", "Sarala Das", "1098765432", class8_id, "Pass", "B+"),
        ("Meera Nair", "110", "B-", "11 Mountain View, Shimla", "2008-02-03", "Vijay Nair", "0987654321", class8_id, "Pass", "A"),
    ]
    for full_name, roll_no, blood_group, address, dob, gname, gphone, cid, res, grade in dataset:
        if not cid:
            continue
        student_uid = f"S-{cid}-{roll_no}"
        db.execute(
            """
            INSERT OR IGNORE INTO students
              (student_uid, roll_no, full_name, dob, blood_group, address,
               guardian_name, guardian_phone, result_status, overall_grade,
               status, enrollment_date, class_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_uid,
                roll_no,
                full_name,
                dob,
                blood_group,
                address,
                gname,
                gphone,
                res,
                grade,
                "active",
                now[:10],
                cid,
                now,
            ),
        )
    student_row = db.execute("SELECT id FROM students WHERE student_uid=?", ("S-1001",)).fetchone()
    student_id = student_row[0] if student_row else None

    def upsert_user(username: str, password: str, role: str, linked_student_id=None):
        existing = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
        if existing:
            return existing[0]
        db.execute(
            """
            INSERT INTO users (username, password_hash, role, student_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (username, generate_password_hash(password), role, linked_student_id, now),
        )
        return db.execute("SELECT last_insert_rowid() AS id").fetchone()[0]

    upsert_user(app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"], "admin")
    teacher_user_id = upsert_user(app.config["TEACHER_USERNAME"], app.config["TEACHER_PASSWORD"], "teacher")
    if student_id:
        upsert_user(app.config["STUDENT_USERNAME"], app.config["STUDENT_PASSWORD"], "student", student_id)

    # Demo assignment: teacher -> class 10-A
    if teacher_user_id and class_id:
        db.execute(
            """
            INSERT OR IGNORE INTO teacher_class_assignments (teacher_user_id, class_id, created_at)
            VALUES (?, ?, ?)
            """,
            (teacher_user_id, class_id, now),
        )

    db.commit()
    db.close()


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def login_required(view_func):
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please login to continue.", "error")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped_view


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            if not session.get("user_id"):
                flash("Please login to continue.", "error")
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("You don't have permission to access this page.", "error")
                return redirect(url_for("dashboard"))
            return view_func(*args, **kwargs)

        return wrapped_view

    return decorator


def get_teacher_class_ids():
    if session.get("role") != "teacher":
        return []
    db = get_db()
    rows = db.execute(
        "SELECT class_id FROM teacher_class_assignments WHERE teacher_user_id=?",
        (session.get("user_id"),),
    ).fetchall()
    return [r["class_id"] for r in rows]


def grade_from_percent(pct: float) -> str:
    if pct >= 90:
        return "A+"
    if pct >= 80:
        return "A"
    if pct >= 70:
        return "B"
    if pct >= 60:
        return "C"
    if pct >= 50:
        return "D"
    return "F"


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        db = get_db()
        user = db.execute(
            "SELECT id, username, password_hash, role, student_id FROM users WHERE username=?",
            (username,),
        ).fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.", "error")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        session["student_id"] = user["student_id"]
        flash("Logged in successfully.", "success")
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    role = session.get("role")
    if role == "admin":
        return redirect(url_for("admin_dashboard"))
    if role == "teacher":
        return redirect(url_for("teacher_dashboard"))
    return redirect(url_for("student_dashboard"))


@app.route("/dashboard/admin")
@role_required("admin")
def admin_dashboard():
    db = get_db()
    stats = {
        "students": db.execute("SELECT COUNT(*) AS c FROM students").fetchone()["c"],
        "classes": db.execute("SELECT COUNT(*) AS c FROM classes").fetchone()["c"],
        "announcements": db.execute("SELECT COUNT(*) AS c FROM announcements").fetchone()["c"],
    }
    announcements = db.execute(
        "SELECT id, title, body, audience, created_at FROM announcements ORDER BY id DESC LIMIT 5"
    ).fetchall()
    return render_template("dash_admin.html", stats=stats, announcements=announcements)


@app.route("/dashboard/teacher")
@role_required("teacher")
def teacher_dashboard():
    db = get_db()
    class_ids = get_teacher_class_ids()
    assigned_classes = []
    if class_ids:
        q_marks = ",".join(["?"] * len(class_ids))
        assigned_classes = db.execute(
            f"SELECT id, name, section FROM classes WHERE id IN ({q_marks}) ORDER BY name, section",
            class_ids,
        ).fetchall()
    announcements = db.execute(
        """
        SELECT id, title, body, audience, created_at
        FROM announcements
        WHERE audience IN ('all','teachers')
        ORDER BY id DESC
        LIMIT 5
        """
    ).fetchall()
    return render_template(
        "dash_teacher.html", announcements=announcements, assigned_classes=assigned_classes
    )


@app.route("/dashboard/student")
@role_required("student")
def student_dashboard():
    db = get_db()
    student_id = session.get("student_id")
    student = db.execute(
        """
        SELECT s.*, c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        WHERE s.id=?
        """,
        (student_id,),
    ).fetchone()
    announcements = db.execute(
        """
        SELECT id, title, body, audience, created_at
        FROM announcements
        WHERE audience IN ('all','students')
        ORDER BY id DESC
        LIMIT 5
        """
    ).fetchall()
    return render_template("dash_student.html", student=student, announcements=announcements)


@app.route("/students")
@role_required("admin", "teacher")
def students_list():
    db = get_db()
    q = request.args.get("q", "").strip()
    class_id = request.args.get("class_id", "").strip()
    status = request.args.get("status", "").strip()

    role = session.get("role")
    teacher_class_ids = get_teacher_class_ids() if role == "teacher" else []
    if role == "teacher":
        if not teacher_class_ids:
            flash("No classes assigned to this teacher.", "error")
            return render_template("students.html", students=[], classes=[], q=q, class_id="", status=status)
        q_marks = ",".join(["?"] * len(teacher_class_ids))
        classes = db.execute(
            f"SELECT id, name, section FROM classes WHERE id IN ({q_marks}) ORDER BY name, section",
            teacher_class_ids,
        ).fetchall()
        if class_id and int(class_id) not in teacher_class_ids:
            class_id = ""
    else:
        classes = db.execute("SELECT id, name, section FROM classes ORDER BY name, section").fetchall()

    where = []
    params = []
    if q:
        where.append("(s.full_name LIKE ? OR s.student_uid LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if class_id:
        where.append("s.class_id = ?")
        params.append(class_id)
    elif role == "teacher":
        q_marks = ",".join(["?"] * len(teacher_class_ids))
        where.append(f"s.class_id IN ({q_marks})")
        params.extend(teacher_class_ids)
    if status:
        where.append("s.status = ?")
        params.append(status)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    students = db.execute(
        f"""
        SELECT s.id, s.student_uid, s.full_name, s.roll_no, s.result_status, s.overall_grade,
               s.status, s.enrollment_date,
               c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        {where_sql}
        ORDER BY s.full_name
        """,
        params,
    ).fetchall()

    return render_template(
        "students.html",
        students=students,
        classes=classes,
        q=q,
        class_id=class_id,
        status=status,
    )


@app.route("/api/students")
@role_required("admin", "teacher")
def api_students():
    db = get_db()
    q = request.args.get("q", "").strip()
    class_id = request.args.get("class_id", "").strip()
    status = request.args.get("status", "").strip()

    role = session.get("role")
    teacher_class_ids = get_teacher_class_ids() if role == "teacher" else []
    if role == "teacher" and not teacher_class_ids:
        return jsonify({"items": []})

    where = []
    params = []
    if q:
        where.append("(s.full_name LIKE ? OR s.student_uid LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if class_id:
        if role == "teacher" and int(class_id) not in teacher_class_ids:
            return jsonify({"items": []})
        where.append("s.class_id = ?")
        params.append(class_id)
    elif role == "teacher":
        q_marks = ",".join(["?"] * len(teacher_class_ids))
        where.append(f"s.class_id IN ({q_marks})")
        params.extend(teacher_class_ids)
    if status:
        where.append("s.status = ?")
        params.append(status)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    rows = db.execute(
        f"""
        SELECT s.id, s.student_uid, s.full_name, s.roll_no, s.result_status, s.overall_grade,
               s.status, s.enrollment_date,
               c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        {where_sql}
        ORDER BY s.full_name
        """,
        params,
    ).fetchall()
    return jsonify({"items": [dict(r) for r in rows]})


@app.route("/students/<int:student_id>")
@role_required("admin", "teacher")
def student_view(student_id: int):
    db = get_db()
    student = db.execute(
        """
        SELECT s.*, c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        WHERE s.id=?
        """,
        (student_id,),
    ).fetchone()
    if not student:
        flash("Student not found.", "error")
        return redirect(url_for("students_list"))
    if session.get("role") == "teacher":
        class_ids = get_teacher_class_ids()
        if student["class_id"] not in class_ids:
            flash("You can only view students from your assigned classes.", "error")
            return redirect(url_for("students_list"))
    return render_template("student_profile.html", student=student)


@app.route("/me")
@role_required("student")
def my_profile():
    db = get_db()
    student_id = session.get("student_id")
    student = db.execute(
        """
        SELECT s.*, c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        WHERE s.id=?
        """,
        (student_id,),
    ).fetchone()
    return render_template("student_profile.html", student=student, is_me=True)


@app.route("/attendance/mark", methods=["GET", "POST"])
@role_required("admin", "teacher")
def attendance_mark():
    db = get_db()
    role = session.get("role")
    if role == "teacher":
        class_ids = get_teacher_class_ids()
        if not class_ids:
            flash("No classes assigned to this teacher.", "error")
            return render_template(
                "attendance_mark.html",
                classes=[],
                selected_class_id="",
                date=datetime.utcnow().date().isoformat(),
                students=[],
                existing={},
            )
        q_marks = ",".join(["?"] * len(class_ids))
        classes = db.execute(
            f"SELECT id, name, section FROM classes WHERE id IN ({q_marks}) ORDER BY name, section",
            class_ids,
        ).fetchall()
    else:
        classes = db.execute("SELECT id, name, section FROM classes ORDER BY name, section").fetchall()
    selected_class_id = request.values.get("class_id", "").strip()
    date = request.values.get("date", datetime.utcnow().date().isoformat()).strip()

    students = []
    existing = {}
    if selected_class_id:
        if role == "teacher" and int(selected_class_id) not in get_teacher_class_ids():
            flash("You can only mark attendance for your assigned classes.", "error")
            return redirect(url_for("attendance_mark"))
        students = db.execute(
            "SELECT id, student_uid, full_name FROM students WHERE class_id=? ORDER BY full_name",
            (selected_class_id,),
        ).fetchall()
        rows = db.execute(
            "SELECT student_id, status FROM attendance WHERE class_id=? AND date=?",
            (selected_class_id, date),
        ).fetchall()
        existing = {r["student_id"]: r["status"] for r in rows}

    if request.method == "POST":
        if not selected_class_id:
            flash("Please select a class.", "error")
            return redirect(url_for("attendance_mark"))

        marked_by = session.get("user_id")
        now = datetime.utcnow().isoformat(timespec="seconds")
        for s in students:
            key = f"att_{s['id']}"
            status = request.form.get(key, "absent")
            if status not in ("present", "absent"):
                status = "absent"
            db.execute(
                """
                INSERT INTO attendance (class_id, student_id, date, status, marked_by_user_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id, date) DO UPDATE SET
                  status=excluded.status,
                  class_id=excluded.class_id,
                  marked_by_user_id=excluded.marked_by_user_id
                """,
                (selected_class_id, s["id"], date, status, marked_by, now),
            )
        db.commit()
        flash("Attendance saved.", "success")
        return redirect(url_for("attendance_mark", class_id=selected_class_id, date=date))

    return render_template(
        "attendance_mark.html",
        classes=classes,
        selected_class_id=selected_class_id,
        date=date,
        students=students,
        existing=existing,
    )


@app.route("/attendance/report.csv")
@role_required("admin", "teacher")
def attendance_report_csv():
    db = get_db()
    class_id = request.args.get("class_id", "").strip()
    start = request.args.get("start", "").strip()
    end = request.args.get("end", "").strip()

    if not (class_id and start and end):
        flash("Provide class_id, start and end dates.", "error")
        return redirect(url_for("attendance_mark"))
    if session.get("role") == "teacher" and int(class_id) not in get_teacher_class_ids():
        flash("You can only download reports for your assigned classes.", "error")
        return redirect(url_for("attendance_mark"))

    rows = db.execute(
        """
        SELECT s.student_uid, s.full_name,
               SUM(CASE WHEN a.status='present' THEN 1 ELSE 0 END) AS present_days,
               COUNT(a.id) AS total_days
        FROM students s
        LEFT JOIN attendance a
          ON a.student_id = s.id
         AND a.date BETWEEN ? AND ?
        WHERE s.class_id=?
        GROUP BY s.id
        ORDER BY s.full_name
        """,
        (start, end, class_id),
    ).fetchall()

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Student ID", "Name", "Present", "Total Marked", "Percentage"])
    for r in rows:
        total = r["total_days"] or 0
        present = r["present_days"] or 0
        pct = (present / total * 100) if total else 0.0
        writer.writerow([r["student_uid"], r["full_name"], present, total, f"{pct:.2f}%"])

    filename = f"attendance_{class_id}_{start}_to_{end}.csv"
    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/exams", methods=["GET", "POST"])
@role_required("admin", "teacher")
def exams():
    db = get_db()
    role = session.get("role")
    if role == "teacher":
        class_ids = get_teacher_class_ids()
        if not class_ids:
            flash("No classes assigned to this teacher.", "error")
            return render_template("exams.html", classes=[], exams=[])
        q_marks = ",".join(["?"] * len(class_ids))
        classes = db.execute(
            f"SELECT id, name, section FROM classes WHERE id IN ({q_marks}) ORDER BY name, section",
            class_ids,
        ).fetchall()
    else:
        classes = db.execute("SELECT id, name, section FROM classes ORDER BY name, section").fetchall()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        class_id = request.form.get("class_id", "").strip()
        date = request.form.get("date", datetime.utcnow().date().isoformat()).strip()

        if not (name and class_id and date):
            flash("Please fill exam name, class and date.", "error")
        else:
            if role == "teacher" and int(class_id) not in get_teacher_class_ids():
                flash("You can only create exams for your assigned classes.", "error")
                return redirect(url_for("exams"))
            now = datetime.utcnow().isoformat(timespec="seconds")
            db.execute(
                "INSERT INTO exams (name, class_id, date, created_at) VALUES (?, ?, ?, ?)",
                (name, class_id, date, now),
            )
            db.commit()
            flash("Exam created.", "success")
            return redirect(url_for("exams"))

    if role == "teacher":
        class_ids = get_teacher_class_ids()
        q_marks = ",".join(["?"] * len(class_ids))
        exams_list = db.execute(
            f"""
            SELECT e.id, e.name, e.date, c.name AS class_name, c.section AS class_section
            FROM exams e
            JOIN classes c ON c.id = e.class_id
            WHERE e.class_id IN ({q_marks})
            ORDER BY e.id DESC
            """,
            class_ids,
        ).fetchall()
    else:
        exams_list = db.execute(
            """
            SELECT e.id, e.name, e.date, c.name AS class_name, c.section AS class_section
            FROM exams e
            JOIN classes c ON c.id = e.class_id
            ORDER BY e.id DESC
            """
        ).fetchall()
    return render_template("exams.html", classes=classes, exams=exams_list)


@app.route("/exams/<int:exam_id>/marks", methods=["GET", "POST"])
@role_required("admin", "teacher")
def exam_marks(exam_id: int):
    db = get_db()
    exam = db.execute(
        """
        SELECT e.*, c.name AS class_name, c.section AS class_section
        FROM exams e
        JOIN classes c ON c.id = e.class_id
        WHERE e.id=?
        """,
        (exam_id,),
    ).fetchone()
    if not exam:
        flash("Exam not found.", "error")
        return redirect(url_for("exams"))
    if session.get("role") == "teacher" and exam["class_id"] not in get_teacher_class_ids():
        flash("You can only manage marks for your assigned classes.", "error")
        return redirect(url_for("exams"))

    students = db.execute(
        "SELECT id, student_uid, full_name FROM students WHERE class_id=? ORDER BY full_name",
        (exam["class_id"],),
    ).fetchall()

    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        max_marks = float(request.form.get("max_marks", "100") or 100)
        if not subject:
            flash("Enter subject name.", "error")
            return redirect(url_for("exam_marks", exam_id=exam_id))

        now = datetime.utcnow().isoformat(timespec="seconds")
        for s in students:
            val = request.form.get(f"m_{s['id']}", "").strip()
            if val == "":
                continue
            try:
                m = float(val)
            except ValueError:
                continue
            db.execute(
                """
                INSERT INTO marks (exam_id, student_id, subject, marks, max_marks, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(exam_id, student_id, subject) DO UPDATE SET
                  marks=excluded.marks,
                  max_marks=excluded.max_marks
                """,
                (exam_id, s["id"], subject, m, max_marks, now),
            )
        db.commit()
        flash("Marks saved.", "success")
        return redirect(url_for("exam_marks", exam_id=exam_id))

    return render_template("exam_marks.html", exam=exam, students=students)


@app.route("/students/<int:student_id>/report-card")
@role_required("admin", "teacher")
def report_card(student_id: int):
    db = get_db()
    student = db.execute(
        """
        SELECT s.*, c.name AS class_name, c.section AS class_section
        FROM students s
        LEFT JOIN classes c ON c.id = s.class_id
        WHERE s.id=?
        """,
        (student_id,),
    ).fetchone()
    if not student:
        flash("Student not found.", "error")
        return redirect(url_for("students_list"))
    if session.get("role") == "teacher" and student["class_id"] not in get_teacher_class_ids():
        flash("You can only view report cards for your assigned classes.", "error")
        return redirect(url_for("students_list"))

    rows = db.execute(
        """
        SELECT e.name AS exam_name, e.date, m.subject, m.marks, m.max_marks
        FROM marks m
        JOIN exams e ON e.id = m.exam_id
        WHERE m.student_id=?
        ORDER BY e.date DESC, m.subject
        """,
        (student_id,),
    ).fetchall()

    total_marks = sum(r["marks"] for r in rows) if rows else 0.0
    total_max = sum(r["max_marks"] for r in rows) if rows else 0.0
    pct = (total_marks / total_max * 100) if total_max else 0.0
    grade = grade_from_percent(pct)

    return render_template(
        "report_card.html",
        student=student,
        rows=rows,
        total_marks=total_marks,
        total_max=total_max,
        pct=pct,
        grade=grade,
    )


@app.route("/fees/plans", methods=["GET", "POST"])
@role_required("admin")
def fee_plans():
    db = get_db()
    classes = db.execute("SELECT id, name, section FROM classes ORDER BY name, section").fetchall()
    if request.method == "POST":
        class_id = request.form.get("class_id", "").strip()
        title = request.form.get("title", "").strip()
        amount = request.form.get("amount", "").strip()
        if not (class_id and title and amount):
            flash("Fill class, title and amount.", "error")
        else:
            now = datetime.utcnow().isoformat(timespec="seconds")
            db.execute(
                "INSERT INTO fee_plans (class_id, title, amount, created_at) VALUES (?, ?, ?, ?)",
                (class_id, title, float(amount), now),
            )
            db.commit()
            flash("Fee plan created.", "success")
            return redirect(url_for("fee_plans"))

    plans = db.execute(
        """
        SELECT fp.id, fp.title, fp.amount, c.name AS class_name, c.section AS class_section
        FROM fee_plans fp
        JOIN classes c ON c.id = fp.class_id
        ORDER BY fp.id DESC
        """
    ).fetchall()
    return render_template("fee_plans.html", classes=classes, plans=plans)


@app.route("/fees/payments", methods=["GET", "POST"])
@role_required("admin")
def fee_payments():
    db = get_db()
    students = db.execute("SELECT id, student_uid, full_name FROM students ORDER BY full_name").fetchall()
    plans = db.execute(
        """
        SELECT fp.id, fp.title, fp.amount, c.name AS class_name, c.section AS class_section
        FROM fee_plans fp
        JOIN classes c ON c.id = fp.class_id
        ORDER BY fp.id DESC
        """
    ).fetchall()

    if request.method == "POST":
        student_id = request.form.get("student_id", "").strip()
        fee_plan_id = request.form.get("fee_plan_id", "").strip()
        amount_paid = request.form.get("amount_paid", "").strip()
        paid_on = request.form.get("paid_on", datetime.utcnow().date().isoformat()).strip()
        if not (student_id and fee_plan_id and amount_paid):
            flash("Fill student, fee plan, amount.", "error")
        else:
            now = datetime.utcnow().isoformat(timespec="seconds")
            receipt_no = f"R-{int(datetime.utcnow().timestamp())}-{student_id}"
            db.execute(
                """
                INSERT INTO fee_payments (student_id, fee_plan_id, amount_paid, paid_on, receipt_no, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (student_id, fee_plan_id, float(amount_paid), paid_on, receipt_no, now),
            )
            db.commit()
            flash("Payment recorded.", "success")
            pid = db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            return redirect(url_for("fee_receipt", payment_id=pid))

    payments = db.execute(
        """
        SELECT p.id, p.amount_paid, p.paid_on, p.receipt_no,
               s.student_uid, s.full_name,
               fp.title AS fee_title
        FROM fee_payments p
        JOIN students s ON s.id = p.student_id
        JOIN fee_plans fp ON fp.id = p.fee_plan_id
        ORDER BY p.id DESC
        LIMIT 50
        """
    ).fetchall()

    return render_template("fee_payments.html", students=students, plans=plans, payments=payments)


@app.route("/fees/pending")
@role_required("admin")
def fee_pending():
    db = get_db()
    rows = db.execute(
        """
        SELECT s.id AS student_id, s.student_uid, s.full_name,
               fp.title, fp.amount,
               COALESCE(SUM(p.amount_paid), 0) AS paid
        FROM students s
        JOIN fee_plans fp ON fp.class_id = s.class_id
        LEFT JOIN fee_payments p ON p.student_id = s.id AND p.fee_plan_id = fp.id
        GROUP BY s.id, fp.id
        HAVING (fp.amount - COALESCE(SUM(p.amount_paid), 0)) > 0.001
        ORDER BY s.full_name
        """
    ).fetchall()
    return render_template("fee_pending.html", rows=rows)


@app.route("/fees/receipt/<int:payment_id>")
@role_required("admin")
def fee_receipt(payment_id: int):
    db = get_db()
    row = db.execute(
        """
        SELECT p.*, s.student_uid, s.full_name, fp.title AS fee_title
        FROM fee_payments p
        JOIN students s ON s.id = p.student_id
        JOIN fee_plans fp ON fp.id = p.fee_plan_id
        WHERE p.id=?
        """,
        (payment_id,),
    ).fetchone()
    if not row:
        flash("Receipt not found.", "error")
        return redirect(url_for("fee_payments"))
    return render_template("receipt.html", p=row)


@app.route("/announcements", methods=["GET", "POST"])
@role_required("admin")
def announcements():
    db = get_db()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        audience = request.form.get("audience", "all").strip()
        send_email = request.form.get("send_email") == "on"

        if not (title and body):
            flash("Title and body required.", "error")
        else:
            now = datetime.utcnow().isoformat(timespec="seconds")
            db.execute(
                """
                INSERT INTO announcements (title, body, audience, created_by_user_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title, body, audience, session.get("user_id"), now),
            )
            db.commit()

            if send_email:
                receiver = app.config.get("CONTACT_RECEIVER_EMAIL", "").strip()
                mail_username = (app.config.get("MAIL_USERNAME") or "").strip()
                mail_password = (app.config.get("MAIL_PASSWORD") or "").strip()
                can_send = bool(receiver and mail_username and mail_password)
                if can_send:
                    try:
                        msg = Message(
                            subject=f"Announcement: {title}",
                            recipients=[receiver],
                            body=body,
                        )
                        mail.send(msg)
                        flash("Announcement created and email sent.", "success")
                    except Exception:
                        flash("Announcement created, but email failed.", "error")
                else:
                    flash("Announcement created. Configure SMTP to enable emails.", "success")
            else:
                flash("Announcement created.", "success")

            return redirect(url_for("announcements"))

    items = db.execute(
        "SELECT id, title, body, audience, created_at FROM announcements ORDER BY id DESC"
    ).fetchall()
    return render_template("announcements.html", items=items)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/services")
def services():
    return render_template("services.html")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        message = request.form.get("message", "").strip()
        website = request.form.get("website", "").strip()

        # Honeypot: bots often fill hidden fields.
        if website:
            flash("Your message has been submitted.", "success")
            return redirect(url_for("contact"))

        if not name or not email or not message:
            flash("Please fill all fields before submitting.", "error")
            return render_template("contact.html", form_data=request.form)

        db = get_db()
        db.execute(
            """
            INSERT INTO contact_messages (name, email, message, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (name, email, message, datetime.utcnow().isoformat(timespec="seconds")),
        )
        db.commit()

        receiver = app.config.get("CONTACT_RECEIVER_EMAIL", "").strip()
        mail_username = (app.config.get("MAIL_USERNAME") or "").strip()
        mail_password = (app.config.get("MAIL_PASSWORD") or "").strip()

        can_send_email = bool(receiver and mail_username and mail_password)

        if can_send_email:
            try:
                subject = f"New Contact Message from {name}"
                body = (
                    f"Name: {name}\n"
                    f"Email: {email}\n\n"
                    f"Message:\n{message}\n"
                )
                msg = Message(subject=subject, recipients=[receiver], body=body)
                mail.send(msg)
                flash(
                    f"Thanks {name}, your message has been sent successfully.",
                    "success",
                )
            except Exception:
                flash(
                    "Message saved, but email delivery failed. Please check mail settings.",
                    "error",
                )
        else:
            flash(
                "Form submitted. Add SMTP config in environment variables to enable email delivery.",
                "success",
            )
        return redirect(url_for("contact"))

    return render_template("contact.html")


@app.route("/admin/messages")
@role_required("admin")
def admin_messages():
    db = get_db()
    messages = db.execute(
        """
        SELECT id, name, email, message, created_at
        FROM contact_messages
        ORDER BY id DESC
        """
    ).fetchall()
    return render_template("admin_messages.html", messages=messages)


if __name__ == "__main__":
    init_db()
    host = os.getenv("FLASK_RUN_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5000"))
    app.run(host=host, port=port, debug=True)
