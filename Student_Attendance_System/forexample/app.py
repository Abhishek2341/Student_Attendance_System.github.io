from flask import Flask, render_template, request, redirect, url_for, flash, session
import sqlite3
from datetime import datetime, timedelta
import base64
import cv2
import numpy as np
import face_recognition
from flask import request, jsonify
import io
import matplotlib
matplotlib.use('Agg')   # use non-GUI backend for server
import matplotlib.pyplot as plt
from flask import send_file


app = Flask(__name__)
app.secret_key = "your_secret_key"

#----Add this Flask route to generate the chart
@app.route("/student/attendance_chart.png")
def attendance_chart():
    # only students allowed
    if "user" not in session or session["user"]["role"] != "student":
        return ("Access denied", 403)

    student_id = session["user"]["id"]

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    # get lectures (you could filter by date or teacher if desired)
    c.execute("SELECT id, title FROM lectures ORDER BY date")
    lectures = c.fetchall()

    labels = []
    values = []

    for lec in lectures:
        lec_id, title = lec[0], lec[1] or "Untitled"
        # short label for chart readability
        if len(title) > 15:
            label = title[:15] + "..."
        else:
            label = title
        labels.append(label)

        c.execute("SELECT 1 FROM attendance WHERE lecture_id=? AND student_id=?", (lec_id, student_id))
        row = c.fetchone()
        values.append(1 if row else 0)

    conn.close()

    # If there are no lectures, return a tiny placeholder image
    if not labels:
        fig = plt.figure(figsize=(4,1.5))
        plt.text(0.5, 0.5, "No lectures", ha='center', va='center')
        plt.axis('off')
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight')
        plt.close(fig)
        buf.seek(0)
        return send_file(buf, mimetype='image/png')

    # draw bar chart
    fig, ax = plt.subplots(figsize=(max(4, len(labels)*0.6), 3))
    ax.bar(labels, values)
    ax.set_ylim(-0.1, 1.2)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(['Absent', 'Present'])
    ax.set_ylabel('Status')
    ax.set_title('Your Attendance per Lecture')
    plt.xticks(rotation=30, ha='right')
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format='png', bbox_inches='tight')
    plt.close(fig)
    buf.seek(0)
    return send_file(buf, mimetype='image/png')
#---------------
# ---------- Database Setup ----------
def init_db():
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    
    # Create tables if they don't exist
       # make sure foreign keys are enabled
    
    c.execute("PRAGMA foreign_keys = ON")

    c.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT,
        role TEXT,
        face_encoding BLOB
    )
    ''')

    c.execute('''
    CREATE TABLE IF NOT EXISTS lectures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id INTEGER,
        title TEXT NOT NULL,
        date TEXT,
        time TEXT,
        attendance_open INTEGER DEFAULT 0,
        attendance_open_time TEXT,
        FOREIGN KEY (teacher_id) REFERENCES users(id)
    )
    ''')

    c.execute('''
    CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lecture_id INTEGER,
        student_id INTEGER,
        timestamp TEXT,
        UNIQUE(lecture_id, student_id),
        FOREIGN KEY (lecture_id) REFERENCES lectures(id),
        FOREIGN KEY (student_id) REFERENCES users(id)
    )
    ''')

    c.execute("PRAGMA table_info(users)")
    existing_cols = [col[1] for col in c.fetchall()]
    if "face_encoding" not in existing_cols:
        c.execute('''ALTER TABLE users ADD COLUMN face_encoding BLOB''')
    c.execute("PRAGMA table_info(lectures)")
    existing_cols = [col[1] for col in c.fetchall()]

    if "attendance_open" not in existing_cols:
        c.execute("ALTER TABLE lectures ADD COLUMN attendance_open INTEGER DEFAULT 0")
    if "attendance_open_time" not in existing_cols:
        c.execute("ALTER TABLE lectures ADD COLUMN attendance_open_time TEXT")


  
    conn.commit()
    conn.close()


# ---------- Routes ----------
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form["role"]
        face_image_data = request.form.get("face_image")

        face_encoding_bytes = None

        if role == "student" and face_image_data:
           

            # decode base64 image
            img_data = base64.b64decode(face_image_data.split(",")[1])
            img_array = np.frombuffer(img_data, np.uint8)
            frame = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

            # extract face encoding
            face_locations = face_recognition.face_locations(frame)
            encodings = face_recognition.face_encodings(frame, face_locations)

            if encodings:
                face_encoding = encodings[0]
                face_encoding_bytes = face_encoding.tobytes()
            else:
                flash("No face detected. Please try again.", "danger")
                return redirect(url_for("signup"))

        conn = sqlite3.connect("database.db")
        c = conn.cursor()
        try:
            c.execute("INSERT INTO users (name, email, password, role, face_encoding) VALUES (?, ?, ?, ?, ?)",
                      (name, email, password, role, face_encoding_bytes))
            conn.commit()
            flash("Signup successful! Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already exists.", "danger")
            return redirect(url_for("signup"))
        finally:
            conn.close()

    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    email = request.form.get("loginEmail")
    password = request.form.get("loginPassword")
    role = request.form.get("loginRole")

    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=? AND password=? AND role=?", (email, password, role))
    user = c.fetchone()
    conn.close()

    if user:
        session["user"] = {"id": user[0], "name": user[1], "email": user[2], "role": user[4]}
        flash(f"Welcome {user[1]}! Logged in as {user[4]}.", "success")
        if user[4] == "teacher":
            return redirect(url_for("teacher_dashboard"))
        else:
            return redirect(url_for("student_dashboard"))
    else:
        flash("Invalid credentials or role mismatch!", "danger")
        return redirect(url_for("home"))


@app.route("/teacher/dashboard", methods=["GET", "POST"])
def teacher_dashboard():
    if "user" not in session or session["user"]["role"] != "teacher":
        flash("Access denied! Teachers only.", "danger")
        return redirect(url_for("home"))

    teacher_id = session["user"]["id"]

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    c.execute("SELECT id, title, date, attendance_open, attendance_open_time FROM lectures WHERE teacher_id=?", (session["user"]["id"],))
    lectures = c.fetchall()

    # Add new lecture
    if request.method == "POST":
        title = request.form.get("lectureTitle")
        date = request.form.get("lectureDate")  # comes from datetime-local input
        c.execute("INSERT INTO lectures (teacher_id, title, date) VALUES (?, ?, ?)",
                  (teacher_id, title, date))
        conn.commit()
    return render_template("teacher_dashboard.html", lectures=lectures)

@app.route("/open_attendance/<int:lecture_id>")
def open_attendance(lecture_id):
    if "user" not in session or session["user"]["role"] != "teacher":
        flash("Access denied!", "danger")
        return redirect(url_for("home"))

    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("UPDATE lectures SET attendance_open=1, attendance_open_time=? WHERE id=?",
              (now, lecture_id))
    conn.commit()
    conn.close()

    flash("Attendance permitted for 5 minutes!", "success")
    return redirect(url_for("teacher_dashboard"))

    # Get lecture list
    c.execute("SELECT id, title, date FROM lectures WHERE teacher_id=?", (teacher_id,))
    lectures = c.fetchall()
    conn.close()

    return render_template("teacher_dashboard.html", lectures=lectures)


@app.route("/student/dashboard")
def student_dashboard():
    if "user" not in session or session["user"]["role"] != "student":
        flash("Access denied! Students only.", "danger")
        return redirect(url_for("home"))

    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT id, title, date, attendance_open, attendance_open_time FROM lectures")
    lectures = c.fetchall()
    conn.close()

    return render_template("student_dashboard.html", lectures=lectures)

@app.route("/student/mark_attendance_face/<int:lecture_id>", methods=["POST"])
def mark_attendance_face(lecture_id):
    if "user" not in session or session["user"]["role"] != "student":
        return jsonify({"message": "Access denied!"})

    student_id = session["user"]["id"]
    data = request.get_json()
    image_data = data["image"].split(",")[1]  # remove "data:image/png;base64,"

    # Decode image
    img_bytes = base64.b64decode(image_data)
    img_array = np.frombuffer(img_bytes, np.uint8)
    frame = cv2.imdecode(img_array, cv2.IMREAD_COLOR)

    # Get face encodings from the captured image
    face_locations = face_recognition.face_locations(frame)
    encodings = face_recognition.face_encodings(frame, face_locations)

    if not encodings:
        return jsonify({"message": "No face detected!"})

    student_encoding = encodings[0]

    # Load stored encoding for this student
    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("SELECT face_encoding FROM users WHERE id=?", (student_id,))
    row = c.fetchone()
    conn.close()

    if not row or not row[0]:
        return jsonify({"message": "No face registered for this student."})

    # Convert stored encoding back
    known_encoding = np.frombuffer(row[0], dtype=np.float64)

    # Compare
    results = face_recognition.compare_faces([known_encoding], student_encoding)

    if results[0]:
        # Mark attendance
        conn = sqlite3.connect("database.db")
        c = conn.cursor()
        try:
            c.execute("INSERT INTO attendance (lecture_id, student_id, timestamp) VALUES (?, ?, ?)",
                      (lecture_id, student_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            message = "Attendance marked successfully!"
        except sqlite3.IntegrityError:
            message = "You already marked attendance."
            success= False
        conn.close()
        return jsonify({"success": success, "message": message})
    else:
        return jsonify({"success": False, "message": "Face does not match registered student!"})

@app.route("/delete_lecture/<int:lecture_id>")
def delete_lecture(lecture_id):
    if "user" not in session or session["user"]["role"] != "teacher":
        flash("Access denied!", "danger")
        return redirect(url_for("home"))

    conn = sqlite3.connect("database.db")
    c = conn.cursor()
    c.execute("DELETE FROM lectures WHERE id=? AND teacher_id=?", (lecture_id, session["user"]["id"]))
    conn.commit()
    conn.close()
    flash("Lecture deleted!", "info")
    return redirect(url_for("teacher_dashboard"))


@app.route("/logout")
def logout():
    session.pop("user", None)
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))




if __name__ == "__main__":
    init_db()
    app.run(debug=True)
