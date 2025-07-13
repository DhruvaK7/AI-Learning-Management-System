from flask import Flask, render_template, request, redirect, url_for, session
import firebase_admin
from firebase_admin import credentials, auth, firestore
from functools import wraps
import os
import io
import zipfile
from flask import send_file, flash, send_from_directory, abort
from werkzeug.utils import secure_filename
import uuid
from dotenv import load_dotenv
import mysql.connector
from datetime import datetime, date as _date, time as _time
from flask_mail import Mail, Message
from firebase_admin.auth import EmailAlreadyExistsError


load_dotenv()

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'static/uploads/modules'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# Load .env (if you’re using python-dotenv)
from dotenv import load_dotenv
load_dotenv()

# Flask-Mail configuration
app.config['MAIL_SERVER']         = os.getenv('MAIL_SERVER')
app.config['MAIL_PORT']           = int(os.getenv('MAIL_PORT', 587))
app.config['MAIL_USE_TLS']        = os.getenv('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USE_SSL']        = os.getenv('MAIL_USE_SSL', 'false').lower() == 'true'
app.config['MAIL_USERNAME']       = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD']       = os.getenv('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER')

mail = Mail(app)


# ------------------- Database Connection -------------------

def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",      # XAMPP default
        database="lms"
    )

# ------------------- Auth Middleware -------------------

def login_required(role=None):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            id_token = session.get("id_token")
            if not id_token:
                return "No token in session—redirecting to login", 302, {"Location": url_for("login")}

            # Try to decode & SHOW exactly what we got back
            try:
                decoded = auth.verify_id_token(id_token)
            except Exception as e:
                return f"❌ Token verify failed: {e}", 403

            # Dump it in the console
            app.logger.info("🔐 decoded token payload: %r", decoded)

            # Default to 'student' if no role claim is present
            user_role = decoded.get("role", "student")
            app.logger.info("🔐 user_role claim: %r  (required: %r)", user_role, role)

            # Role check
            if role and user_role != role:
                return (
                    f"Access denied—your token had role={user_role!r}, but this route "
                    f"requires role={role!r}", 
                    403
                )

            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator


# ------------------- Public Routes -------------------

@app.route("/")
def index():
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    # Always start by clearing any old session
    session.clear()

    error = None
    if request.method == "POST":
        # Grab the token from your form
        id_token = request.form.get("idToken")
        if not id_token:
            error = "No login token provided."
        else:
            try:
                # Verify with Firebase
                decoded = auth.verify_id_token(id_token)
                # Store the good token
                session["id_token"] = id_token
                # Redirect based on role
                role = decoded.get("role", "student")
                if role == "tutor":
                    return redirect(url_for("tutor_dashboard"))
                else:
                    return redirect(url_for("student_dashboard"))
            except Exception as e:
                # Log for your server console
                app.logger.error(f"Login failed: {e}")
                error = "Authentication failed. Please try again."

    # If GET, or POST with error, render the form with any message
    return render_template("login.html", error=error)
@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"]        = "no-cache"
    return response


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.context_processor
def inject_is_login():
    ep = request.endpoint or ""
    # True if endpoint is exactly 'login' or ends with '.login'
    return {"is_login_page": ep == "login" or ep.endswith(".login")}

@app.context_processor
def inject_user_role():
    from firebase_admin import auth
    role = None
    id_token = session.get("id_token")
    if id_token:
        try:
            decoded = auth.verify_id_token(id_token)
            role = decoded.get("role", "student")
        except Exception:
            role = None
    return {"user_role": role}

@app.context_processor
def inject_globals():
    # 1) Am I on the login page?
    ep = request.endpoint or ""
    is_login = (ep == "login")

    # 2) Figure out the user’s role from their Firebase token
    role = None
    token = session.get("id_token")
    if token:
        try:
            decoded = auth.verify_id_token(token)
            role = decoded.get("role", "student")
        except Exception:
            pass

    # 3) Compute a back_url for non‐login views
    back_url = None
    if not is_login:
        # ─── Tutors’ course landing: back → tutor dashboard
        if ep == "tutor_course_landing":
            back_url = url_for("tutor_dashboard")

        # ─── Students’ course landing: back → student dashboard
        elif ep == "student_course_landing":
            back_url = url_for("student_dashboard")

        # ─── Course-level assignment hub: back → tutor course landing
        elif ep == "course_assignments":
            cid = request.view_args.get("course_id")
            if cid:
                back_url = url_for("tutor_course_landing", course_id=cid)

        # ─── Any assignment detail/edit/create/submissions page:
        #       back → the course’s assignment hub
        elif ep in (
            "create_assignment",
            "edit_assignment",
            "view_assignment",
            "assignment_submissions"
        ):
            cid = request.view_args.get("course_id")
            if cid:
                back_url = url_for("course_assignments", course_id=cid)

        # ─── Module pages: back → modules list
        elif ep in ("create_module", "view_module", "edit_module"):
            cid = request.view_args.get("course_id")
            if cid:
                back_url = url_for("manage_modules", course_id=cid)

        # ─── Deleting a module file: back → module edit form
        elif ep == "delete_module_file":
            va = request.view_args or {}
            back_url = url_for(
                "edit_module",
                course_id=va.get("course_id"),
                module_id=va.get("module_id")
            )

        # ─── Fallback: use HTTP referrer if it’s internal, else tutor dashboard
        else:
            ref = request.headers.get("Referer")
            if ref and ref.startswith(request.host_url):
                back_url = ref
            else:
                back_url = url_for("tutor_dashboard")

    return {
        "is_login_page": is_login,
        "user_role":     role,
        "back_url":      back_url
    }

@app.route('/test-mail')
def test_mail():
    msg = Message(
      subject="SendGrid SMTP Test",
      recipients=["your.personal@email.com"]
    )
    msg.body = "✅ If you got this, SendGrid is configured correctly!"
    mail.send(msg)
    return "Test email dispatched—check your inbox!"

UPLOAD_FOLDER = os.path.join(app.static_folder, 'uploads')

@app.route('/static/uploads/<path:filename>')
@login_required()   # any logged‐in user
def protected_uploads(filename):
    """
    Intercept all /static/uploads/... requests and serve via send_from_directory()
    (so we can enforce login, and handle forward‐slashes on Windows, etc.)
    """
    return send_from_directory(
        UPLOAD_FOLDER,
        filename,
        as_attachment=True
    )
# ------------------- Tutor Routes -------------------
@app.route("/tutor/dashboard")
@login_required(role="tutor")
def tutor_dashboard():
    conn   = get_db_connection()
    cur    = conn.cursor(dictionary=True)

    # 1) Identify tutor
    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded.get("email")

    # 2) Fetch per-course counts (for the “My Courses” cards)
    cur.execute("""
        SELECT
          c.id,
          c.name,
          (SELECT COUNT(*) FROM course_enrollments e WHERE e.course_id = c.id) AS students_count,
          (SELECT COUNT(*) FROM modules          m WHERE m.course_id = c.id) AS modules_count,
          (SELECT COUNT(*) FROM assignments      a WHERE a.course_id = c.id) AS assignments_count
        FROM courses c
        WHERE c.tutor_email = %s
        ORDER BY c.name
    """, (tutor_email,))
    courses = cur.fetchall()

    # 3) Global total students FROM the students table
    cur.execute("SELECT COUNT(*) AS total_students FROM students")
    total_students = cur.fetchone()["total_students"]

    # 4) Next upcoming class for this tutor
    cur.execute("""
      SELECT 
        cl.id,
        cl.title,
        cl.start_time,
        co.id   AS course_id,
        co.name AS course_name
      FROM classes cl
      JOIN courses co ON co.id = cl.course_id
      WHERE co.tutor_email = %s
        AND cl.start_time > NOW()
      ORDER BY cl.start_time
      LIMIT 1
    """, (tutor_email,))
    next_class = cur.fetchone()

    conn.close()

    return render_template(
      "tutor_dashboard.html",
      courses=         courses,
      students_count=  total_students,
      next_class=      next_class
    )

@app.route("/tutor/courses/manage")
@login_required(role="tutor")
def manage_courses():
    conn   = get_db_connection()
    cur    = conn.cursor(dictionary=True)

    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded.get("email")

    cur.execute("""
        SELECT
          c.id,
          c.name,
          (SELECT COUNT(*) FROM course_enrollments e 
             WHERE e.course_id = c.id) AS students_count,
          (SELECT COUNT(*) FROM modules m 
             WHERE m.course_id = c.id) AS modules_count,
          (SELECT COUNT(*) FROM assignments a 
             WHERE a.course_id = c.id) AS assignments_count
        FROM courses c
        WHERE c.tutor_email = %s
        ORDER BY c.name
    """, (tutor_email,))
    courses = cur.fetchall()
    conn.close()

    return render_template(
      "courses/manage_courses.html",
      courses=courses
    )
@app.route("/tutor/courses/create", methods=["GET", "POST"])
@login_required(role="tutor")
def create_course():
    if request.method == "POST":
        course_name = request.form["course_name"]
        decoded = auth.verify_id_token(session.get("id_token"))
        tutor_email = decoded.get("email")

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO courses (name, tutor_email) VALUES (%s, %s)",
            (course_name, tutor_email)
        )
        conn.commit()
        conn.close()
        return redirect(url_for("manage_courses"))

    return render_template("courses/create_course.html")

@app.route("/tutor/courses/<int:course_id>/edit", methods=["GET", "POST"])
@login_required(role="tutor")
def edit_course(course_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        new_name = request.form["course_name"]
        cursor.execute(
            "UPDATE courses SET name = %s WHERE id = %s",
            (new_name, course_id)
        )
        conn.commit()
        conn.close()
        # reload the same page so you can continue to click through
        return redirect(url_for("edit_course", course_id=course_id))

    # GET: fetch the course record
    cursor.execute("SELECT id, name FROM courses WHERE id = %s", (course_id,))
    course = cursor.fetchone()
    conn.close()

    if not course:
        return "Course not found", 404

    return render_template("courses/edit_course.html", course=course)

@app.route("/tutor/courses/<int:course_id>/delete", methods=["POST"])
@login_required(role="tutor")
def delete_course(course_id):
    conn   = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM courses WHERE id = %s", (course_id,))
    conn.commit()
    conn.close()
    # Redirect back to the list—browser will end up on /tutor/courses/manage
    return redirect(url_for("manage_courses"))
# ─── Student: List all my courses ───────────────────────────────────────
@app.route('/student/courses')
@login_required(role='student')
def student_course_list():
    # 1) Identify student
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    # 2) Find all courses this student is enrolled in
    cur.execute("""
      SELECT c.id, c.name
        FROM courses c
  INNER JOIN course_enrollments e ON e.course_id = c.id
       WHERE e.student_email = %s
    """, (user_email,))
    courses = cur.fetchall()
    conn.close()

    return render_template(
      'student/views/course_list.html',
      courses=courses
    )

# ─── Student: course landing ────────────────────────────────────────────
@app.route('/student/courses/<int:course_id>')
@login_required(role='student')
def student_course_landing(course_id):
    # 1) Identify student
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # 2) Fetch course
    cur.execute("SELECT id, name FROM courses WHERE id = %s", (course_id,))
    course = cur.fetchone()
    if not course:
        conn.close()
        return "Course not found", 404

    # 3) Counts
    cur.execute("SELECT COUNT(*) AS cnt FROM modules WHERE course_id = %s", (course_id,))
    modules_count = cur.fetchone()['cnt']
    cur.execute("SELECT COUNT(*) AS cnt FROM assignments WHERE course_id = %s", (course_id,))
    assignments_count = cur.fetchone()['cnt']

    # 4) Preview upcoming modules
    cur.execute("""
      SELECT id, week_number
        FROM modules
       WHERE course_id = %s
    ORDER BY week_number
       LIMIT 3
    """, (course_id,))
    upcoming_modules = cur.fetchall()

    # 5) Preview upcoming assignments
    cur.execute("""
      SELECT id, title, due_date
        FROM assignments
       WHERE course_id = %s
         AND due_date >= CURDATE()
    ORDER BY due_date
       LIMIT 3
    """, (course_id,))
    upcoming_assignments = cur.fetchall()

    # 6) Latest grade (if column exists)
    recent_grade = None
    try:
        cur.execute("""
          SELECT a.title AS assignment, s.score
            FROM submissions s
      INNER JOIN assignments a ON a.id = s.assignment_id
           WHERE s.student_email = %s
             AND s.score IS NOT NULL
        ORDER BY s.graded_at DESC
           LIMIT 1
        """, (user_email,))
        recent_grade = cur.fetchone()
    except mysql.connector.errors.ProgrammingError:
        app.logger.info("Skipping recent_grade lookup: score column missing")

    # 7) Preview next 3 upcoming classes
    cur.execute("""
        SELECT id, title, start_time
          FROM classes
         WHERE course_id = %s
           AND start_time > NOW()
      ORDER BY start_time
         LIMIT 3
    """, (course_id,))
    upcoming_classes = cur.fetchall()

    conn.close()

    return render_template(
        'courses/course_landing.html',
        course=course,
        modules_count=modules_count,
        assignments_count=assignments_count,
        upcoming_modules=upcoming_modules,
        upcoming_assignments=upcoming_assignments,
        recent_grade=recent_grade,
        upcoming_classes=upcoming_classes
    )
# ─── Student: Course Modules Landing ────────────────────────────────────
@app.route('/student/courses/<int:course_id>/modules')
@login_required(role='student')
def student_course_modules(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    # course info
    cur.execute("SELECT id, name FROM courses WHERE id=%s", (course_id,))
    course = cur.fetchone()
    if not course:
        conn.close(); abort(404)

    # module list
    cur.execute("""
      SELECT id, week_number, description
        FROM modules
       WHERE course_id=%s
    ORDER BY week_number
    """, (course_id,))
    modules = cur.fetchall()
    conn.close()

    return render_template(
      'student/views/course_modules.html',
      course=course,
      modules=modules
    )


# ─── Student: View ONE Module ───────────────────────────────────────────
@app.route('/student/courses/<int:course_id>/modules/<int:module_id>')
@login_required(role='student')
def student_view_module(course_id, module_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    # load module
    cur.execute("""
      SELECT week_number, description
        FROM modules
       WHERE id=%s AND course_id=%s
    """, (module_id, course_id))
    module = cur.fetchone()
    if not module:
        conn.close(); abort(404)

    # load attachments
    cur.execute("""
      SELECT id, file_url, original_filename
        FROM module_files
       WHERE module_id=%s
    """, (module_id,))
    files = cur.fetchall()
    conn.close()

    return render_template(
      'student/views/view_module.html',
      course_id=course_id,
      module=module,
      files=files
    )


# ─── Student: Course Assignments Landing ────────────────────────────────
@app.route('/student/courses/<int:course_id>/assignments')
@login_required(role='student')
def student_course_assignments(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    # course sanity check
    cur.execute("SELECT id, name FROM courses WHERE id=%s", (course_id,))
    course = cur.fetchone()
    if not course:
        conn.close(); abort(404)

    # list all assignments
    cur.execute("""
      SELECT id, title, due_date, description
        FROM assignments
       WHERE course_id=%s
    ORDER BY due_date
    """, (course_id,))
    assignments = cur.fetchall()
    conn.close()

    return render_template(
      'student/views/course_assignments.html',
      course_id=course_id,
      assignments=assignments
    )


# ─── Student: View ONE Assignment ────────────────────────────────────────
# ─── Student: View & Submit an Assignment ────────────────────────────────
@app.route(
    '/student/courses/<int:course_id>/assignments/<int:assignment_id>',
    methods=['GET','POST']
)
@login_required(role='student')
def student_view_assignment(course_id, assignment_id):
    # 1) Identify student
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # 2) Load the assignment
    cur.execute("""
      SELECT title, description, due_date
        FROM assignments
       WHERE id=%s AND course_id=%s
    """, (assignment_id, course_id))
    assignment = cur.fetchone()
    if not assignment:
        conn.close()
        abort(404)

    # 3) Load attached files for the assignment
    cur.execute("""
      SELECT id, file_url, original_filename
        FROM assignment_files
       WHERE assignment_id=%s
    """, (assignment_id,))
    files = cur.fetchall()

    # 4) See if this student has already submitted
    cur.execute("""
      SELECT id, file_url, submitted_at, grade, feedback, submission_text
        FROM submissions
       WHERE assignment_id=%s
         AND student_email=%s
    """, (assignment_id, user_email))
    submission = cur.fetchone()

    # 5) If POST → save the student’s new submission
    if request.method == 'POST':
        # handle optional text
        text = request.form.get('submission_text','').strip()

        # handle optional file
        f = request.files.get('submission_file')
        path = None
        if f and f.filename:
            ext  = os.path.splitext(f.filename)[1]
            name = f"{uuid.uuid4().hex}{ext}"
            path = os.path.join(app.config['UPLOAD_FOLDER'], name)
            f.save(path)

        if submission:
            # UPDATE existing
            cur.execute("""
              UPDATE submissions
                 SET submitted_at=NOW(),
                     submission_text=%s,
                     file_url=COALESCE(%s,file_url)
               WHERE id=%s
            """, (text or submission['submission_text'], path, submission['id']))
        else:
            # INSERT new
            cur.execute("""
              INSERT INTO submissions
                  (assignment_id, student_email, submitted_at, submission_text, file_url)
              VALUES (%s,%s,NOW(),%s,%s)
            """, (assignment_id, user_email, text, path))

        conn.commit()
        conn.close()
        flash('Your submission has been received!', 'success')
        return redirect(url_for(
            'student_view_assignment',
            course_id=course_id,
            assignment_id=assignment_id
        ))

    conn.close()

    # 6) Render the page
    return render_template(
      'student/views/view_assignment.html',
      course_id=course_id,
      assignment=assignment,
      files=files,
      submission=submission
    )
@app.route('/student/courses/<int:course_id>/grades')
@login_required(role='student')
def student_course_grades(course_id):
    # 1) Decode student email
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    conn   = get_db_connection()
    cur    = conn.cursor(dictionary=True)

    # 2) Fetch course info (for header)
    cur.execute("SELECT id, name FROM courses WHERE id=%s", (course_id,))
    course = cur.fetchone()
    if not course:
        conn.close()
        return "Course not found", 404

    # 3) Pull all graded submissions for this student in this course
    cur.execute("""
      SELECT 
        a.title           AS assignment,
        s.grade           AS score,        -- use the 'grade' column
        s.feedback        AS feedback,
        s.submitted_at    AS graded_at     -- reuse submitted_at as the timestamp
      FROM submissions s
      JOIN assignments a 
        ON a.id = s.assignment_id
      WHERE s.student_email = %s
        AND a.course_id     = %s
        AND s.grade IS NOT NULL         -- filter on 'grade' not 'score'
      ORDER BY s.submitted_at DESC      -- order by your timestamp
    """, (user_email, course_id))
    grades = cur.fetchall()

    conn.close()
    return render_template(
        'student/grades.html',
        course=course,
        grades=grades
    )

from flask import abort
# ─── Student: View a single class ───────────────────────────────────────
@app.route(
    '/student/courses/<int:course_id>/classes/<int:class_id>',
    methods=['GET'],
)
@login_required(role='student')
def student_view_class(course_id, class_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    # fetch the class
    cur.execute(
        "SELECT title, description, start_time, end_time, meeting_link "
        "FROM classes "
        "WHERE id = %s AND course_id = %s",
        (class_id, course_id)
    )
    cls = cur.fetchone()
    conn.close()

    if not cls:
        abort(404)

    return render_template(
        'student/views/view_class.html',
        course_id=course_id,
        cls=cls
    )

# ─── Tutor: course landing ─────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>')
@login_required(role='tutor')
def tutor_course_landing(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # 1) Fetch course
    cur.execute("SELECT id, name FROM courses WHERE id = %s", (course_id,))
    course = cur.fetchone()
    if not course:
        conn.close()
        return "Course not found", 404

    # 2) Compute sub-counts
    cur.execute("SELECT COUNT(*) AS cnt FROM course_enrollments WHERE course_id = %s",
                (course_id,))
    students_count = cur.fetchone()['cnt']

    cur.execute("SELECT COUNT(*) AS cnt FROM modules WHERE course_id = %s",
                (course_id,))
    modules_count = cur.fetchone()['cnt']

    cur.execute("SELECT COUNT(*) AS cnt FROM assignments WHERE course_id = %s",
                (course_id,))
    assignments_count = cur.fetchone()['cnt']

    # 3) Classes count
    cur.execute("SELECT COUNT(*) AS cnt FROM classes WHERE course_id = %s",
                (course_id,))
    classes_count = cur.fetchone()['cnt']

    # 4) Preview next 3 upcoming classes
    cur.execute("""
        SELECT id, title, start_time
          FROM classes
         WHERE course_id = %s
           AND start_time > NOW()
      ORDER BY start_time
         LIMIT 3
    """, (course_id,))
    upcoming_classes = cur.fetchall()

    conn.close()

    return render_template(
        'courses/tutor_course_landing.html',
        course=course,
        course_id=course_id,
        students_count=students_count,
        modules_count=modules_count,
        assignments_count=assignments_count,
        classes_count=classes_count,
        upcoming_classes=upcoming_classes
    )


# ─── Tutor: list modules for a course ─────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/modules')
@login_required(role='tutor')
def manage_modules(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT id, week_number, description
          FROM modules
         WHERE course_id = %s
         ORDER BY week_number
    """, (course_id,))
    modules = cur.fetchall()

    # attach files to each
    for m in modules:
        fc = conn.cursor(dictionary=True)
        fc.execute("""
            SELECT id, original_filename, file_url
              FROM module_files
             WHERE module_id = %s
        """, (m['id'],))
        m['files'] = fc.fetchall()
        fc.close()

    conn.close()
    return render_template(
        'modules/manage_modules.html',
        course_id=course_id,
        modules=modules
    )

# ─── Tutor: create a new module ──────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/modules/create', methods=['GET','POST'])
@login_required(role='tutor')
def create_module(course_id):
    if request.method == 'POST':
        week_number = request.form['week_number']
        description = request.form['description']

        conn = get_db_connection()
        cur  = conn.cursor()
        cur.execute(
            "INSERT INTO modules (course_id, week_number, description) VALUES (%s,%s,%s)",
            (course_id, week_number, description)
        )
        module_id = cur.lastrowid

        # save uploads
        for f in request.files.getlist('files'):
            if f and f.filename:
                orig = secure_filename(f.filename)
                ext  = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                f.save(path)

                cur.execute("""
                    INSERT INTO module_files 
                       (module_id, file_url, file_type, original_filename)
                    VALUES (%s,%s,%s,%s)
                """, (module_id, path, ext.lstrip('.').lower(), orig))

        conn.commit()
        conn.close()
        return redirect(url_for('manage_modules', course_id=course_id))

    return render_template('modules/create_module.html', course_id=course_id)

# ─── Tutor: view one module ───────────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/modules/<int:module_id>')
@login_required(role='tutor')
def view_module(course_id, module_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM modules WHERE id = %s AND course_id = %s",
                (module_id, course_id))
    module = cur.fetchone()
    if not module:
        conn.close()
        return "Module not found", 404

    cur.execute("SELECT id, original_filename, file_url FROM module_files WHERE module_id = %s",
                (module_id,))
    files = cur.fetchall()
    conn.close()

    return render_template('modules/view_module.html',
                           course_id=course_id,
                           module=module,
                           files=files)

# ─── Tutor: edit a module ─────────────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/modules/<int:module_id>/edit',
           methods=['GET','POST'])
@login_required(role='tutor')
def edit_module(course_id, module_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM modules WHERE id = %s AND course_id = %s",
                (module_id, course_id))
    module = cur.fetchone()
    if not module:
        conn.close()
        return "Module not found", 404

    if request.method == 'POST':
        week = request.form['week_number']
        desc = request.form['description']
        cur.execute(
            "UPDATE modules SET week_number=%s, description=%s WHERE id=%s",
            (week, desc, module_id)
        )

        # remove checked files
        for fid in request.form.getlist('remove_files'):
            cur.execute("SELECT file_url FROM module_files WHERE id=%s", (fid,))
            row = cur.fetchone()
            if row:
                try: os.remove(row['file_url'])
                except: pass
            cur.execute("DELETE FROM module_files WHERE id=%s", (fid,))

        # add new uploads
        for f in request.files.getlist('files'):
            if f and f.filename:
                orig = secure_filename(f.filename)
                ext  = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                f.save(path)
                cur.execute("""
                    INSERT INTO module_files
                       (module_id, file_url, file_type, original_filename)
                    VALUES (%s,%s,%s,%s)
                """, (module_id, path, ext.lstrip('.').lower(), orig))

        conn.commit()
        conn.close()
        return redirect(url_for('manage_modules', course_id=course_id))

    # GET
    cur.execute("SELECT id, original_filename FROM module_files WHERE module_id=%s",
                (module_id,))
    files = cur.fetchall()
    conn.close()
    return render_template('modules/edit_module.html',
                           course_id=course_id,
                           module=module,
                           files=files)

# ─── Tutor: delete one module ────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/modules/<int:module_id>/delete',
           methods=['POST'])
@login_required(role='tutor')
def delete_module(course_id, module_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    # remove module
    cur.execute("DELETE FROM modules WHERE id=%s AND course_id=%s",
                (module_id, course_id))
    conn.commit()
    conn.close()
    return redirect(url_for('manage_modules', course_id=course_id))

# ─── Tutor: delete a single file from a module ──────────────────────
@app.route(
  '/tutor/courses/<int:course_id>/modules/<int:module_id>/files/<int:file_id>/delete',
  methods=['POST'])
@login_required(role='tutor')
def delete_module_file(course_id, module_id, file_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    cur.execute(
      "SELECT file_url FROM module_files WHERE id=%s AND module_id=%s",
      (file_id, module_id))
    row = cur.fetchone()
    if row:
        try: os.remove(row[0])
        except: pass
    cur.execute("DELETE FROM module_files WHERE id=%s", (file_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('edit_module',
                            course_id=course_id,
                            module_id=module_id))

# ─── Tutor: download all modules’ files as a .zip ───—
@app.route(
    '/tutor/courses/<int:course_id>/modules/download_all',
    methods=['GET'],
    endpoint='download_all_modules'
)
@login_required()
def download_all_modules(course_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    cur.execute("""
      SELECT mf.original_filename, mf.file_url
        FROM module_files mf
  INNER JOIN modules m ON m.id = mf.module_id
       WHERE m.course_id=%s
    """, (course_id,))
    files = cur.fetchall()
    conn.close()

    mem = io.BytesIO()
    with zipfile.ZipFile(mem, 'w') as z:
        for name, path in files:
            z.write(path, arcname=name)
    mem.seek(0)
    return send_file(
      mem,
      mimetype='application/zip',
      as_attachment=True,
      download_name=f'modules_course_{course_id}.zip'
    )


# ─── Tutor: download one module’s files as a .zip ───—
@app.route(
    '/tutor/courses/<int:course_id>/modules/<int:module_id>/download',
    methods=['GET'],
    endpoint='download_module_files'
)
@login_required()
def download_module_files(course_id, module_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    cur.execute("""
      SELECT original_filename, file_url
        FROM module_files
       WHERE module_id=%s
    """, (module_id,))
    files = cur.fetchall()
    conn.close()

    if not files:
        return "No files", 404

    mem = io.BytesIO()
    with zipfile.ZipFile(mem, 'w') as z:
        for name, path in files:
            z.write(path, arcname=name)
    mem.seek(0)
    return send_file(
      mem,
      mimetype='application/zip',
      as_attachment=True,
      download_name=f'module_{module_id}.zip'
    )

# --- Create/Assign/Delete Students ---
@app.route('/tutor/students/create', methods=['GET','POST'])
@login_required(role='tutor')
def create_student():
    if request.method == 'POST':
        name  = request.form['name'].strip()
        email = request.form['email'].strip().lower()

        try:
            # 1) Create or fetch the Firebase user
            try:
                user = auth.create_user(email=email, display_name=name)
            except EmailAlreadyExistsError:
                app.logger.info("Firebase user already exists, fetching by email")
                user = auth.get_user_by_email(email)
                # Optionally update their display name
                auth.update_user(user.uid, display_name=name)

            # 2) Ensure the 'student' custom claim is set
            auth.set_custom_user_claims(user.uid, {'role': 'student'})

            # 3) Generate the one-time password-setup link
            reset_link = auth.generate_password_reset_link(email)

            # 4) Email that link via Flask-Mail / SendGrid
            msg = Message(
                subject="You’ve been invited to Nexuno LMS",
                recipients=[email]
            )
            msg.body = (
                f"Hi {name},\n\n"
                "You’ve been added to the Nexuno LMS. "
                "Please click the link below to set your password:\n\n"
                f"{reset_link}\n\n"
                "If you did not expect this invitation, you can ignore this email."
            )
            mail.send(msg)

            # 5) Upsert into your MySQL students table
            conn   = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("""
              INSERT INTO students (uid, email, name)
              VALUES (%s, %s, %s)
              ON DUPLICATE KEY UPDATE
                email = VALUES(email),
                name  = VALUES(name)
            """, (user.uid, email, name))
            conn.commit()
            conn.close()

            flash(f"Invitation sent to {email}!", "success")
            return redirect(url_for('manage_students'))

        except Exception as e:
            app.logger.error("Error creating/updating student: %s", e)
            flash(f"Failed to invite student: {e}", "error")
            # fall through to re-render form with error flash

    # GET → render the blank “Add New Student” form
    return render_template('students/create_student.html')

@app.route('/tutor/students')
@login_required(role='tutor')
def manage_students():
    conn   = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, email, name FROM students ORDER BY name")
    students = cursor.fetchall()
    conn.close()
    return render_template('students/manage_students.html', students=students)


@app.route('/tutor/students/<int:student_id>')
@login_required(role='tutor')
def view_student(student_id):
    conn   = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, email, name FROM students WHERE id=%s", (student_id,))
    student = cursor.fetchone()
    conn.close()
    if not student:
        return "Student not found", 404
    return render_template('students/view_student.html', student=student)


@app.route('/tutor/students/<int:student_id>/edit', methods=['GET','POST'])
@login_required(role='tutor')
def edit_student(student_id):
    conn   = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        new_email = request.form['email'].strip().lower()
        new_name  = request.form['name'].strip()
        cursor.execute(
            "UPDATE students SET email=%s, name=%s WHERE id=%s",
            (new_email, new_name, student_id)
        )
        conn.commit()
        conn.close()
        flash("Student updated.", "success")
        return redirect(url_for('manage_students'))

    cursor.execute("SELECT id, email, name FROM students WHERE id=%s", (student_id,))
    student = cursor.fetchone()
    conn.close()
    if not student:
        return "Student not found", 404
    return render_template('students/edit_student.html', student=student)


@app.route('/tutor/students/<int:student_id>/delete', methods=['POST'])
@login_required(role='tutor')
def delete_student(student_id):
    conn   = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM students WHERE id=%s", (student_id,))
    conn.commit()
    conn.close()
    flash("Student deleted.", "info")
    return redirect(url_for('manage_students'))


@app.route("/tutor/courses/<int:course_id>/assign", methods=["GET", "POST"])
@login_required(role="tutor")
def assign_student(course_id):
    conn   = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        student_email = request.form["student_email"]
        cursor.execute(
            "INSERT INTO course_enrollments (course_id, student_email) VALUES (%s, %s)",
            (course_id, student_email)
        )
        conn.commit()
        return redirect(url_for("assign_student", course_id=course_id))

    # fetch data for GET
    cursor.execute("SELECT email FROM students ORDER BY email")
    all_students = [r["email"] for r in cursor.fetchall()]
    cursor.execute(
        "SELECT student_email FROM course_enrollments WHERE course_id=%s",
        (course_id,)
    )
    enrolled = {r["student_email"] for r in cursor.fetchall()}
    available = [s for s in all_students if s not in enrolled]
    cursor.execute("SELECT name FROM courses WHERE id=%s", (course_id,))
    course = cursor.fetchone()
    conn.close()

    return render_template(
        "students/assign_student.html",
        course=course,
        available_students=available,
        enrolled=enrolled,
        course_id=course_id
    )


@app.route("/tutor/courses/<int:course_id>/assign/remove", methods=["POST"])
@login_required(role="tutor")
def remove_enrollment(course_id):
    email = request.form["student_email"]
    conn  = get_db_connection()
    cur   = conn.cursor()
    cur.execute(
        "DELETE FROM course_enrollments WHERE course_id=%s AND student_email=%s",
        (course_id, email)
    )
    conn.commit()
    conn.close()
    return redirect(url_for("assign_student", course_id=course_id))
# --------------- Assignments ---------------------

# ─── Tutor: Course‐specific Assignment Hub ─────────────────────────────
@app.route('/tutor/courses/<int:course_id>/assignments')
@login_required(role='tutor')
def course_assignments(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # 1) load all assignments for this course
    cur.execute("""
        SELECT id, title, description, due_date
          FROM assignments
         WHERE course_id = %s
         ORDER BY due_date
    """, (course_id,))
    assigns = cur.fetchall()

    # 2) for each assignment, fetch its attachments
    for a in assigns:
        cur.execute(
            "SELECT id, file_url, original_filename "
            "FROM assignment_files WHERE assignment_id = %s",
            (a['id'],)
        )
        a['files'] = cur.fetchall()

    conn.close()

    # 3) split upcoming vs. past by comparing due_date to now
    now = datetime.now()
    upcoming, past = [], []
    for a in assigns:
        due = a['due_date']
        # if stored as date only, combine with midnight
        if isinstance(due, _date) and not isinstance(due, datetime):
            due = datetime.combine(due, _time.min)
        (upcoming if due >= now else past).append(a)

    return render_template(
        'assignments/hub.html',
        course_id=course_id,
        upcoming=upcoming,
        past=past
    )

# ─── Tutor: Create Assignment ──────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/assignments/create', methods=['GET','POST'])
@login_required(role='tutor')
def create_assignment(course_id):
    if request.method == 'POST':
        title       = request.form.get('title')
        description = request.form.get('description')
        due_date    = request.form.get('due_date')
        if not title or not due_date:
            flash('Title and due date/time are required.', 'error')
        else:
            conn = get_db_connection()
            cur  = conn.cursor()
            cur.execute(
                "INSERT INTO assignments (course_id, title, description, due_date) VALUES (%s,%s,%s,%s)",
                (course_id, title, description, due_date)
            )
            assignment_id = cur.lastrowid
            # Save uploaded files
            for f in request.files.getlist('files'):
                if f and f.filename:
                    orig = secure_filename(f.filename)
                    ext  = os.path.splitext(orig)[1]
                    name = f"{uuid.uuid4().hex}{ext}"
                    path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                    f.save(path)
                    cur.execute(
                        "INSERT INTO assignment_files "
                        "(assignment_id, file_url, file_type, original_filename) "
                        "VALUES (%s,%s,%s,%s)",
                        (assignment_id, path, ext.lstrip('.').lower(), orig)
                    )
            conn.commit()
            conn.close()
            flash('Assignment created successfully.', 'success')
            return redirect(url_for('course_assignments', course_id=course_id))

    return render_template(
        'assignments/create_assignment.html',
        course_id=course_id
    )

# ─── Tutor: View Assignment ───────────────────────────────────────────
@app.route(
  '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>'
)
@login_required(role='tutor')
def view_assignment(course_id, assignment_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT a.id, a.title, a.description, a.due_date,
               af.id AS file_id, af.original_filename, af.file_url
          FROM assignments a
     LEFT JOIN assignment_files af ON af.assignment_id = a.id
         WHERE a.id = %s AND a.course_id = %s
    """, (assignment_id, course_id))
    rows = cur.fetchall()
    conn.close()

    if not rows:
        return "Assignment not found", 404

    assignment = {
      'id':          rows[0]['id'],
      'course_id':   course_id,
      'title':       rows[0]['title'],
      'description': rows[0]['description'],
      'due_date':    rows[0]['due_date'],
      'files': [
        {'id': r['file_id'], 'name': r['original_filename'], 'url': r['file_url']}
        for r in rows if r['file_id'] is not None
      ]
    }

    return render_template(
      'assignments/view_assignment.html',
      assignment=assignment
    )

# ─── Tutor: List & grade submissions for an assignment ────────────────
@app.route(
    '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>/submissions',
    methods=['GET','POST']
)
@login_required(role='tutor')
def assignment_submissions(course_id, assignment_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # 1) make sure assignment exists
    cur.execute(
      "SELECT title FROM assignments WHERE id=%s AND course_id=%s",
      (assignment_id, course_id)
    )
    assignment = cur.fetchone()
    if not assignment:
        conn.close()
        abort(404)

    # 2) If tutor just POSTed grades/feedback, handle that
    if request.method == 'POST':
        sub_id   = request.form['sub_id']
        grade    = request.form.get('grade','').strip() or None
        feedback = request.form.get('feedback','').strip() or None
        cur.execute("""
          UPDATE submissions
             SET grade=%s, feedback=%s
           WHERE id=%s
        """, (grade, feedback, sub_id))
        conn.commit()
        flash("Graded submission.", "success")

    # 3) Fetch all submissions
    cur.execute("""
      SELECT
        s.id AS submission_id,
        s.student_email,
        s.submitted_at,
        s.submission_text,
        s.file_url,
        s.grade,
        s.feedback
      FROM submissions s
     WHERE s.assignment_id=%s
     ORDER BY s.submitted_at DESC
    """, (assignment_id,))
    subs = cur.fetchall()
    conn.close()

    return render_template(
      'assignments/submissions.html',
      course_id=course_id,
      assignment_id=assignment_id,
      assignment_title=assignment['title'],
      submissions=subs
    )

# ─── Tutor: Edit Assignment ─────────────────────────────────────────── 
@app.route(
    '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>/edit',
    methods=['GET', 'POST']
)
@login_required(role='tutor')
def edit_assignment(course_id, assignment_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # Load assignment
    cur.execute(
        "SELECT * FROM assignments WHERE id=%s AND course_id=%s",
        (assignment_id, course_id)
    )
    assignment = cur.fetchone()
    if not assignment:
        conn.close()
        return "Assignment not found", 404

    if request.method == 'POST':
        # 1) Update metadata
        title       = request.form['title']
        description = request.form.get('description')
        due_date    = request.form['due_date']
        cur.execute(
            "UPDATE assignments "
            "SET title=%s, description=%s, due_date=%s "
            "WHERE id=%s",
            (title, description, due_date, assignment_id)
        )

        # 2) Save any new file uploads
        for f in request.files.getlist('files'):
            if f and f.filename:
                orig = secure_filename(f.filename)
                ext  = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                f.save(path)
                cur.execute(
                    "INSERT INTO assignment_files "
                    "(assignment_id, file_url, file_type, original_filename) "
                    "VALUES (%s,%s,%s,%s)",
                    (assignment_id, path, ext.lstrip('.').lower(), orig)
                )

        conn.commit()
        conn.close()

        flash('Assignment updated.', 'success')
        # ← Redirect to the Assignment Hub after save
        return redirect(url_for(
            'course_assignments',
            course_id=course_id
        ))

    # GET: load existing attachments
    cur.execute(
        "SELECT id, original_filename FROM assignment_files "
        "WHERE assignment_id=%s",
        (assignment_id,)
    )
    files = cur.fetchall()
    conn.close()

    return render_template(
        'assignments/edit_assignment.html',
        assignment=assignment,
        files=files
    )


# ─── Tutor: Download a single assignment‐file ────────────────────────────
@app.route(
    '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>'
    '/files/<int:file_id>/download'
)
@login_required()
def download_assignment_file(course_id, assignment_id, file_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT file_url, original_filename FROM assignment_files WHERE id=%s",
        (file_id,)
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return abort(404)

    folder, filename = os.path.split(row['file_url'])
    return send_from_directory(
        folder,
        filename,
        as_attachment=True,
        download_name=row['original_filename']
    )

# ─── Tutor: Upload a single assignment‐file ───────────────────────────────
@app.route(
    '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>'
    '/files/upload',
    methods=['POST']
)
@login_required(role='tutor')
def upload_assignment_file(course_id, assignment_id):
    f = request.files.get('file')
    if f and f.filename:
        orig = secure_filename(f.filename)
        ext  = os.path.splitext(orig)[1]
        name = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(app.config['UPLOAD_FOLDER'], name)
        f.save(path)

        conn = get_db_connection()
        cur  = conn.cursor()
        cur.execute(
            "INSERT INTO assignment_files "
            "(assignment_id, file_url, file_type, original_filename) "
            "VALUES (%s,%s,%s,%s)",
            (assignment_id, path, ext.lstrip('.').lower(), orig)
        )
        conn.commit()
        conn.close()
        flash(f'Uploaded “{orig}”.', 'success')
    else:
        flash('No file selected.', 'error')

    # Redirect back to the same edit page so you see the new file in Existing Files
    return redirect(url_for(
        'edit_assignment',
        course_id=course_id,
        assignment_id=assignment_id
    ))

# ─── Tutor: Delete a single assignment‐file ─────────────────────────────
@app.route(
    '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>'
    '/files/<int:file_id>/delete',
    methods=['POST']
)
@login_required(role='tutor')
def delete_assignment_file(course_id, assignment_id, file_id):
    conn = get_db_connection()
    cur  = conn.cursor()

    # Delete file from disk & DB
    cur.execute(
        "SELECT file_url FROM assignment_files WHERE id = %s",
        (file_id,)
    )
    for (url,) in cur.fetchall():
        try:
            os.remove(url)
        except OSError:
            pass

    cur.execute(
        "DELETE FROM assignment_files WHERE id = %s",
        (file_id,)
    )

    conn.commit()
    conn.close()

    flash('Attachment deleted.', 'success')
    # stay on the Edit page
    return redirect(url_for(
        'edit_assignment',
        course_id=course_id,
        assignment_id=assignment_id
    ))


# ─── Tutor: Delete Assignment ─────────────────────────────────────────
@app.route(
  '/tutor/courses/<int:course_id>/assignments/<int:assignment_id>/delete',
  methods=['POST']
)
@login_required(role='tutor')
def delete_assignment(course_id, assignment_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    # Delete files from disk & DB
    cur.execute(
      "SELECT file_url FROM assignment_files WHERE assignment_id = %s",
      (assignment_id,)
    )
    for (url,) in cur.fetchall():
        try: os.remove(url)
        except: pass
    cur.execute("DELETE FROM assignment_files WHERE assignment_id = %s", (assignment_id,))
    # Delete the assignment
    cur.execute("DELETE FROM assignments WHERE id = %s AND course_id = %s",
                (assignment_id, course_id))
    conn.commit()
    conn.close()

    flash('Assignment deleted.', 'success')
    return redirect(url_for('course_assignments', course_id=course_id))
@app.route('/student/courses')
@login_required(role='student')
def student_courses():
    # fetch only the courses this student is enrolled in
    decoded    = auth.verify_id_token(session['id_token'])
    student    = decoded['email']
    conn, cur  = get_db_connection(), conn.cursor(dictionary=True)
    cur.execute("""
      SELECT c.id, c.name, c.description
        FROM courses c
   INNER JOIN course_enrollments e ON e.course_id = c.id
       WHERE e.student_email = %s
       ORDER BY c.name
    """, (student,))
    courses = cur.fetchall()
    conn.close()
    return render_template('student/views/course_list.html', courses=courses)
# ─── Student: List Their Assignments ──────────────────────────────────
@app.route('/student/assignments')
@login_required(role='student')
def student_assignments():
    decoded      = auth.verify_id_token(session.get('id_token'))
    student_email = decoded.get('email')
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT a.id, a.course_id, a.title, a.description, a.due_date
         FROM assignments a
         JOIN course_enrollments e ON a.course_id = e.course_id
        WHERE e.student_email = %s
        ORDER BY a.due_date
    """, (student_email,))
    assignments = cur.fetchall()
    conn.close()

    return render_template(
      'assignments/student_assignments.html',
      assignments=assignments
    )
# ---------------- Classess Routes (Tutor) ----------------
@app.route("/tutor/classes/calendar")
@login_required(role="tutor")
def tutor_calendar():
    # Decode tutor
    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded["email"]

    # Fetch all future classes
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT
            c.id,
            c.course_id,
            c.title,
            c.start_time,
            co.name AS course_name
        FROM classes c
        JOIN courses co
          ON co.id = c.course_id
        WHERE co.tutor_email = %s
          AND c.start_time > NOW()
        ORDER BY c.start_time
    """, (tutor_email,))
    upcoming = cur.fetchall()
    conn.close()

    return render_template("classes/calendar.html", upcoming=upcoming)

# ─── Download a student-submitted file ──────────────────────────────────
@app.route('/files/submission/<int:sub_id>/download')
@login_required()   # <-- no role restriction
def download_submission_file(sub_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute(
      "SELECT file_url FROM submissions WHERE id=%s",
      (sub_id,)
    )
    row = cur.fetchone()
    conn.close()
    if not row or not row['file_url']:
        abort(404)
    # we never stored original_filename for submissions, so we let the browser
    # infer it from the saved filename
    folder, fname = os.path.split(row['file_url'])
    return send_from_directory(
      folder, fname,
      as_attachment=True
    )
# ─── Tutor: list classes ──────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/classes')
@login_required(role='tutor')
def manage_classes(course_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # Fetch course name
    cur.execute("SELECT name FROM courses WHERE id=%s", (course_id,))
    course = cur.fetchone() or {'name': 'Course'}

    # Fetch all classes
    cur.execute("""
      SELECT id, title, start_time, end_time, meeting_link
        FROM classes
       WHERE course_id=%s
    ORDER BY start_time
    """, (course_id,))
    classes = cur.fetchall()

    conn.close()
    return render_template(
        'classes/manage_classes.html',
        course=course,
        classes=classes,
        course_id=course_id
    )

# ─── Tutor: create a class ───────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/classes/create', methods=['GET','POST'])
@login_required(role='tutor')
def create_class(course_id):
    if request.method == 'POST':
        title        = request.form['title']
        description  = request.form.get('description')
        start_time   = request.form['start_time']   # "YYYY-MM-DDTHH:MM"
        end_time     = request.form['end_time']
        meeting_link = request.form.get('meeting_link') or None

        conn = get_db_connection()
        cur  = conn.cursor()
        cur.execute("""
          INSERT INTO classes
            (course_id, title, description, start_time, end_time, meeting_link)
          VALUES (%s,%s,%s,%s,%s,%s)
        """, (course_id, title, description,
              start_time, end_time, meeting_link))
        conn.commit()
        conn.close()
        flash("Class created.", "success")
        return redirect(url_for('manage_classes', course_id=course_id))

    return render_template(
        'classes/create_class.html',
        course_id=course_id
    )

# ─── Tutor: edit a class ─────────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/classes/<int:class_id>/edit',
           methods=['GET','POST'])
@login_required(role='tutor')
def edit_class(course_id, class_id):
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)

    # fetch existing
    cur.execute("""
      SELECT * FROM classes
       WHERE id=%s AND course_id=%s
    """, (class_id, course_id))
    cls = cur.fetchone()
    if not cls:
        conn.close()
        return "Class not found", 404

    if request.method == 'POST':
        title        = request.form['title']
        description  = request.form.get('description')
        start_time   = request.form['start_time']
        end_time     = request.form['end_time']
        meeting_link = request.form.get('meeting_link') or None

        cur.execute("""
          UPDATE classes
             SET title=%s,
                 description=%s,
                 start_time=%s,
                 end_time=%s,
                 meeting_link=%s
           WHERE id=%s
        """, (title, description, start_time, end_time, meeting_link, class_id))
        conn.commit()
        conn.close()
        flash("Class updated.", "success")
        return redirect(url_for('manage_classes', course_id=course_id))

    conn.close()
    return render_template(
        'classes/edit_class.html',
        cls=cls,
        course_id=course_id
    )

# ─── Tutor: delete a class ───────────────────────────────────────────
@app.route('/tutor/courses/<int:course_id>/classes/<int:class_id>/delete',
           methods=['POST'])
@login_required(role='tutor')
def delete_class(course_id, class_id):
    conn = get_db_connection()
    cur  = conn.cursor()
    cur.execute(
      "DELETE FROM classes WHERE id=%s AND course_id=%s",
      (class_id, course_id)
    )
    conn.commit()
    conn.close()
    flash("Class deleted.", "success")
    return redirect(url_for('manage_classes', course_id=course_id))
# ------------------- Other Tutor Stubs -------------------

@app.route("/tutor/weekly-content")
@login_required(role="tutor")
def weekly_content():
    return render_template("weekly_content.html")

@app.route("/tutor/grade")
@login_required(role="tutor")
def grade_submissions():
    return render_template("assignments/grade_submissions.html")

@app.route("/tutor/discussions")
@login_required(role="tutor")
def discussion_moderation():
    return render_template("discussion_moderation.html")

# ------------------- Student Routes -------------------

@app.route("/student/dashboard")
@login_required(role="student")
def student_dashboard():
    decoded = auth.verify_id_token(session.get("id_token"))
    student_email = decoded.get("email")

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.id, c.name
         FROM courses c
         JOIN course_enrollments e ON c.id = e.course_id
        WHERE e.student_email = %s
    """, (student_email,))
    courses = [dict(id=row[0], name=row[1]) for row in cursor.fetchall()]
    conn.close()

    return render_template("student/student_dashboard.html", courses=courses)

@app.route("/student/class-view")
@login_required(role="student")
def class_view():
    return render_template("student/class_view.html")

@app.route("/student/modules")
@login_required(role="student")
def module_access():
    return render_template("student/module_access.html")

@app.route("/student/upload")
@login_required(role="student")
def upload_assignment():
    return render_template("assignments/upload_assignment.html")

@app.route("/student/grades")
@login_required(role="student")
def my_grades():
    return render_template("my_grades.html")

@app.route("/student/discussions")
@login_required(role="student")
def discussion_board():
    return render_template("discussion_board.html")

if __name__ == "__main__":
    app.run(debug=True)
