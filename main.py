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
from datetime import datetime, timezone, date as _date, time as _time
from flask_mail import Mail, Message
from firebase_admin.auth import EmailAlreadyExistsError


load_dotenv()

app = Flask(__name__)
UPLOAD_ROOT = os.path.join(app.static_folder, 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_ROOT

# ensure both subfolders exist
os.makedirs(os.path.join(UPLOAD_ROOT, 'modules'),     exist_ok=True)
os.makedirs(os.path.join(UPLOAD_ROOT, 'assignments'), exist_ok=True)

app.secret_key = os.getenv("FLASK_SECRET_KEY")

cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# Flask-Mail configuration
app.config['MAIL_SERVER']         = os.getenv('MAIL_SERVER')
app.config['MAIL_PORT']           = int(os.getenv('MAIL_PORT', 587))
app.config['MAIL_USE_TLS']        = os.getenv('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USE_SSL']        = os.getenv('MAIL_USE_SSL', 'false').lower() == 'true'
app.config['MAIL_USERNAME']       = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD']       = os.getenv('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER')

mail = Mail(app)



# ------------------- Auth Middleware -------------------

from functools import wraps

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

            # Role check: allow a single role or any in a list/tuple
            if role:
                allowed = list(role) if isinstance(role, (list, tuple)) else [role]
                if user_role not in allowed:
                    return (
                        f"Access denied—your token had role={user_role!r}, "
                        f"but this route requires one of {allowed!r}",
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

@app.route('/uploads/<path:filename>')
@login_required()
def protected_uploads(filename):
    """
    Serves any file under static/uploads,
    e.g. filename="modules/abc123.pdf" or "assignments/foo.docx"
    """
    folder = app.config['UPLOAD_FOLDER']
    full   = os.path.join(folder, filename)
    if not os.path.isfile(full):
        abort(404)

    # send_from_directory will correctly stream as attachment
    return send_from_directory(folder, filename, as_attachment=True)

# ------------------- Tutor Routes -------------------
# new route in your Flask app
@app.route('/tutor/signup', methods=['GET','POST'])
def tutor_signup():
    if request.method == 'POST':
        email    = request.form['email']
        password = request.form['password']
        # 1) create the Firebase Auth user
        user = auth.create_user(email=email, password=password)
        # 2) immediately grant them the tutor role
        auth.set_custom_user_claims(user.uid, {"role": "tutor"})
        flash("Tutor account created! Log in to continue.", "success")
        return redirect(url_for('login'))
    return render_template('tutor_signup.html')

@app.route('/tutor/invite-teacher', methods=['GET','POST'])
@login_required(role='tutor')
def invite_teacher():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']  # or generate & email a magic link

        # 1) Create the new Auth user
        user = auth.create_user(email=email, password=password)

        # 2) Stamp them as a teacher *and* record which tutor invited them
        inviter = auth.verify_id_token(session['id_token'])['uid']
        auth.set_custom_user_claims(user.uid, {
            "role":     "teacher",
            "tutor_id": inviter
        })

        flash(f"Teacher account for {email} created!", "success")
        return redirect(url_for('manage_teachers'))

    return render_template('tutor/invite_teacher.html')

@app.route("/tutor/dashboard")
@login_required(role="tutor")
def tutor_dashboard():
    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded.get("email")

    # 2) Fetch per-course counts
    courses = []
    for doc in db.collection("courses") \
                .where("tutor_email", "==", tutor_email) \
                .order_by("name") \
                .stream():
        d = doc.to_dict()
        cid = doc.id
        students_count    = len(db.collection("course_enrollments")
                                 .where("course_id","==", cid)
                                 .get())
        modules_count     = len(db.collection("modules")
                                 .where("course_id","==", cid)
                                 .get())
        assignments_count = len(db.collection("assignments")
                                 .where("course_id","==", cid)
                                 .get())
        courses.append({
            "id": cid,
            "name": d["name"],
            "students_count": students_count,
            "modules_count": modules_count,
            "assignments_count": assignments_count
        })

    # 3) Global total students
    total_students = len(db.collection("students").get())

    # 4) Next upcoming class
    next_class = None
    for cl in db.collection("classes") \
                .where("tutor_email","==", tutor_email) \
                .where("start_time", ">", datetime.utcnow()) \
                .order_by("start_time") \
                .limit(1) \
                .stream():
        cd = cl.to_dict()
        next_class = {
            "id": cl.id,
            "title": cd["title"],
            "start_time": cd["start_time"],
            "course_id": cd["course_id"],
            "course_name": cd["course_name"]
        }

    return render_template(
        "tutor_dashboard.html",
        courses=         courses,
        students_count=  total_students,
        next_class=      next_class
    )

@app.route("/tutor/courses/manage")
@login_required(role=['tutor','teacher'])
def manage_courses():
    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded.get("email")

    courses = []
    for doc in db.collection("courses") \
                .where("tutor_email","==", tutor_email) \
                .order_by("name") \
                .stream():
        d   = doc.to_dict()
        cid = doc.id
        students_count    = len(db.collection("course_enrollments")
                                 .where("course_id","==",cid)
                                 .get())
        modules_count     = len(db.collection("modules")
                                 .where("course_id","==",cid)
                                 .get())
        assignments_count = len(db.collection("assignments")
                                 .where("course_id","==",cid)
                                 .get())
        courses.append({
            "id": cid,
            "name": d["name"],
            "students_count": students_count,
            "modules_count": modules_count,
            "assignments_count": assignments_count
        })

    return render_template(
        "courses/manage_courses.html",
        courses=courses
    )

@app.route("/tutor/courses/create", methods=["GET","POST"])
@login_required(role=['tutor','teacher'])
def create_course():
    if request.method == "POST":
        course_name = request.form.get("course_name")
        decoded     = auth.verify_id_token(session.get("id_token"))
        tutor_email = decoded.get("email")

        db.collection("courses").add({
            "name":        course_name,
            "tutor_email": tutor_email
        })
        return redirect(url_for("manage_courses"))

    return render_template("courses/create_course.html")

@app.route("/tutor/courses/<string:course_id>/edit", methods=["GET","POST"])
@login_required(role=['tutor','teacher'])
def edit_course(course_id):
    if request.method == "POST":
        new_name = request.form.get("course_name")
        db.collection("courses") \
          .document(str(course_id)) \
          .update({"name": new_name})
        return redirect(url_for("edit_course", course_id=course_id))

    doc = db.collection("courses").document(str(course_id)).get()
    if not doc.exists:
        return "Course not found", 404
    course = {"id": course_id, **doc.to_dict()}

    return render_template("courses/edit_course.html", course=course)


@app.route("/tutor/courses/<string:course_id>/delete", methods=["POST"])
@login_required(role=['tutor','teacher'])
def delete_course(course_id):
    # Firestore delete:
    db.collection("courses").document(str(course_id)).delete()
    return redirect(url_for("manage_courses"))

# ─── Student: List all my courses ───────────────────────────────────────
@app.route('/student/courses')
@login_required(role='student')
def student_course_list():
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    courses = []
    for e in db.collection("course_enrollments") \
               .where("student_email","==",user_email) \
               .stream():
        cid = e.to_dict().get("course_id")
        cd  = db.collection("courses").document(str(cid)).get()
        if cd.exists:
            courses.append({"id": cid, "name": cd.to_dict().get("name")})

    return render_template(
        'student/views/course_list.html',
        courses=courses
    )

# ─── Student: course landing ────────────────────────────────────────────
@app.route('/student/courses/<string:course_id>')
@login_required(role='student')
def student_course_landing(course_id):
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    doc = db.collection("courses").document(str(course_id)).get()
    if not doc.exists:
        return "Course not found", 404
    course = {"id": course_id, **doc.to_dict()}

    modules_count     = len(db.collection("modules")
                              .where("course_id","==",course_id)
                              .get())
    assignments_count = len(db.collection("assignments")
                              .where("course_id","==",course_id)
                              .get())

    upcoming_modules = [
        {"id": m.id, **m.to_dict()}
        for m in db.collection("modules")
                   .where("course_id","==",course_id)
                   .order_by("week_number")
                   .limit(3)
                   .stream()
    ]

    upcoming_assignments = [
        {"id": a.id, **a.to_dict()}
        for a in db.collection("assignments")
                   .where("course_id","==",course_id)
                   .where("due_date",">=", datetime.utcnow())  # date() or fromiso
                   .order_by("due_date")
                   .limit(3)
                   .stream()
    ]

    rg = list(db.collection("submissions")
               .where("student_email","==",user_email)
               .where("grade","!=" , None)
               .order_by("submitted_at", direction=firestore.Query.DESCENDING)
               .limit(1)
               .stream())
    recent_grade = None
    if rg:
        rd = rg[0].to_dict()
        recent_grade = {
            "assignment": rd.get("assignment_title"),
            "score":      rd.get("grade")
        }

    upcoming_classes = [
        {"id": c.id, **c.to_dict()}
        for c in db.collection("classes")
                   .where("course_id","==",course_id)
                   .where("start_time",">", datetime.utcnow())
                   .order_by("start_time")
                   .limit(3)
                   .stream()
    ]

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
@app.route('/student/courses/<string:course_id>/modules')
@login_required(role='student')
def student_course_modules(course_id):
    # 1) Fetch course
    cd = db.collection("courses").document(str(course_id)).get()
    if not cd.exists:
        abort(404)
    course = {"id": course_id, **cd.to_dict()}

    # 2) Fetch modules
    modules = [
        {"id": m.id, **m.to_dict()}
        for m in db.collection("modules")
                   .where("course_id", "==", course_id)
                   .order_by("week_number")
                   .stream()
    ]

    return render_template(
        'student/views/course_modules.html',
        course=course,
        modules=modules
    )

# ─── Student: View ONE Module ───────────────────────────────────────────
@app.route('/student/courses/<string:course_id>/modules/<string:module_id>')
@login_required(role='student')
def student_view_module(course_id, module_id):
    # 1) Load module
    md = db.collection("modules").document(str(module_id)).get()
    if not md.exists or md.to_dict()["course_id"] != course_id:
        abort(404)
    module = md.to_dict()

    # 2) Load attachments
    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("module_files")
                   .where("module_id", "==", module_id)
                   .stream()
    ]

    return render_template(
        'student/views/view_module.html',
        course_id=course_id,
        module=module,
        files=files
    )

# ─── Student: Course Assignments Landing ────────────────────────────────
@app.route('/student/courses/<string:course_id>/assignments')
@login_required(role='student')
def student_course_assignments(course_id):
    # 1) Course sanity check
    cd = db.collection("courses").document(str(course_id)).get()
    if not cd.exists:
        abort(404)

    # 2) List all assignments
    assignments = [
        {"id": a.id, **a.to_dict()}
        for a in db.collection("assignments")
                   .where("course_id", "==", course_id)
                   .order_by("due_date")
                   .stream()
    ]

    return render_template(
        'student/views/course_assignments.html',
        course_id=course_id,
        assignments=assignments
    )

# ─── Student: View ONE Assignment ────────────────────────────────────────
# ─── Student: View & Submit an Assignment ────────────────────────────────
# main.py (or routes.py)

from flask import (
    render_template, request, redirect, url_for,
    flash, abort, session, current_app
)
from firebase_admin import firestore, auth
import os, uuid

@app.route(
    '/student/courses/<string:course_id>/assignments/<string:assignment_id>',
    methods=['GET','POST']
)
@login_required(role='student')
def student_view_assignment(course_id, assignment_id):
    # Identify student
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    # 1) Load the assignment
    ad = db.collection("assignments").document(assignment_id).get()
    if not ad.exists or ad.to_dict().get("course_id") != course_id:
        abort(404)
    assignment = ad.to_dict()

    # 2) Load attached files for the assignment
    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("assignment_files")
                   .where("assignment_id", "==", assignment_id)
                   .stream()
    ]

    # 3) See if this student has already submitted
    subs = list(
        db.collection("submissions")
          .where("assignment_id", "==", assignment_id)
          .where("student_email",   "==", user_email)
          .limit(1)
          .stream()
    )
    existing = subs[0] if subs else None

    # Inject submission + its ID for the template
    if existing:
        submission = existing.to_dict()
        submission['submission_id'] = existing.id
    else:
        submission = None

    # 4) Handle POST → save/update submission
    if request.method == 'POST':
        # optional text
        text = request.form.get('submission_text', '').strip()

        # optional file upload
        f = request.files.get('submission_file')
        path = None
        if f and f.filename:
            ext  = os.path.splitext(f.filename)[1]
            name = f"{uuid.uuid4().hex}{ext}"
            path = os.path.join(current_app.config['UPLOAD_FOLDER'], name)
            f.save(path)

        if existing:
            # UPDATE
            updates = {
                "submitted_at":    firestore.SERVER_TIMESTAMP,
                "submission_text": text or submission.get("submission_text"),
            }
            if path:
                updates["file_url"] = path
            existing.reference.update(updates)
        else:
            # INSERT new
            db.collection("submissions").add({
                "assignment_id":   assignment_id,
                "student_email":   user_email,
                "submitted_at":    firestore.SERVER_TIMESTAMP,
                "submission_text": text or None,
                "file_url":        path or None
            })

        flash('Your submission has been received!', 'success')
        return redirect(url_for(
            'student_view_assignment',
            course_id=course_id,
            assignment_id=assignment_id
        ))

    # 5) Render the page
    return render_template(
        'student/views/view_assignment.html',
        course_id=course_id,
        assignment=assignment,
        files=files,
        submission=submission
    )


@app.route('/student/courses/<string:course_id>/grades')
@login_required(role='student')
def student_course_grades(course_id):
    decoded    = auth.verify_id_token(session['id_token'])
    user_email = decoded.get('email')

    # 1) Fetch course info for header
    cd = db.collection("courses").document(str(course_id)).get()
    if not cd.exists:
        return "Course not found", 404
    course = {"id": course_id, **cd.to_dict()}

    # 2) Pull all graded submissions
    grades = []
    for s in db.collection("submissions")\
               .where("student_email", "==", user_email)\
               .where("grade", "!=", None)\
               .order_by("submitted_at", direction=firestore.Query.DESCENDING)\
               .stream():
        sd = s.to_dict()
        ad = db.collection("assignments").document(str(sd["assignment_id"])).get()
        grades.append({
            "assignment": ad.to_dict().get("title"),
            "score":      sd.get("grade"),
            "feedback":   sd.get("feedback"),
            "graded_at":  sd.get("submitted_at")
        })

    return render_template(
        'student/grades.html',
        course=course,
        grades=grades
    )

from flask import abort
# ─── Student: View a single class ───────────────────────────────────────
@app.route(
    '/student/courses/<string:course_id>/classes/<string:class_id>',
    methods=['GET']
)
@login_required(role='student')
def student_view_class(course_id, class_id):
    cls_doc = db.collection("classes").document(str(class_id)).get()
    if not cls_doc.exists or cls_doc.to_dict().get("course_id") != course_id:
        abort(404)
    cls = cls_doc.to_dict()

    return render_template(
        'student/views/view_class.html',
        course_id=course_id,
        cls=cls
    )


# ─── Tutor: course landing ─────────────────────────────────────────────
@app.route('/tutor/courses/<string:course_id>')
@login_required(role=['tutor','teacher'])
def tutor_course_landing(course_id):
    # 1) Fetch course
    cd = db.collection("courses").document(str(course_id)).get()
    if not cd.exists:
        return "Course not found", 404
    course = {"id": course_id, **cd.to_dict()}

    # 2) Compute sub-counts
    students_count    = len(db.collection("course_enrollments")
                              .where("course_id","==",course_id)
                              .get())
    modules_count     = len(db.collection("modules")
                              .where("course_id","==",course_id)
                              .get())
    assignments_count = len(db.collection("assignments")
                              .where("course_id","==",course_id)
                              .get())
    classes_count     = len(db.collection("classes")
                              .where("course_id","==",course_id)
                              .get())

    # 3) Preview next 3 upcoming classes
    upcoming_classes = [
        {"id": c.id, **c.to_dict()}
        for c in db.collection("classes")
                   .where("course_id","==",course_id)
                   .where("start_time",">", datetime.utcnow())
                   .order_by("start_time")
                   .limit(3)
                   .stream()
    ]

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
@app.route('/tutor/courses/<string:course_id>/modules')
@login_required(role=['tutor','teacher'])
def manage_modules(course_id):
    modules = []
    for mdoc in db.collection("modules")\
                   .where("course_id","==",course_id)\
                   .order_by("week_number")\
                   .stream():
        md = mdoc.to_dict()
        mid = mdoc.id
        # Attach files
        md['files'] = [
            {"id": f.id, **f.to_dict()}
            for f in db.collection("module_files")
                       .where("module_id","==",mid)
                       .stream()
        ]
        md.update({"id": mid})
        modules.append(md)

    return render_template(
        'modules/manage_modules.html',
        course_id=course_id,
        modules=modules
    )

from flask import render_template, request, redirect, url_for
from werkzeug.utils import secure_filename
import os, uuid
from firebase_admin import firestore

@app.route('/tutor/courses/<string:course_id>/modules/create', methods=['GET','POST'])
@login_required(role=['tutor','teacher'])
def create_module(course_id):
    if request.method == 'POST':
        week_number = int(request.form['week_number'])
        description = request.form['description']

        # 1) PRECREATE doc so we get its .id
        module_ref = db.collection("modules").document()
        module_id  = module_ref.id

        # 2) Write module metadata
        module_ref.set({
            "course_id":   course_id,
            "week_number": week_number,
            "description": description,
            "created_at":  firestore.SERVER_TIMESTAMP
        })

        # 3) Handle uploads → static/uploads/modules/…
        upload_root = current_app.config['UPLOAD_FOLDER']
        subfolder   = 'modules'

        for f in request.files.getlist('files'):
            if not f.filename:
                continue

            orig = secure_filename(f.filename)
            ext  = os.path.splitext(orig)[1]
            name = f"{uuid.uuid4().hex}{ext}"

            # build a clean, forward-slash relative path
            rel_path = f"{subfolder}/{name}"
            abs_path = os.path.join(upload_root, rel_path)

            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            f.save(abs_path)

            # store only the relative path in Firestore
            db.collection("module_files").add({
                "module_id":         module_id,
                "file_url":          rel_path,               # e.g. "modules/abc123.pdf"
                "file_type":         ext.lstrip('.').lower(),
                "original_filename": orig,
                "uploaded_at":       firestore.SERVER_TIMESTAMP
            })

        flash('Module created.', 'success')
        return redirect(url_for('manage_modules', course_id=course_id))

    return render_template('modules/create_module.html', course_id=course_id)

# ─── Tutor: edit a module ─────────────────────────────────────────────────────
@app.route('/tutor/courses/<string:course_id>/modules/<string:module_id>/edit',
           methods=['GET','POST'])
@login_required(role=['tutor','teacher'])
def edit_module(course_id, module_id):
    mref       = db.collection("modules").document(module_id)
    module_doc = mref.get()
    if not module_doc.exists or module_doc.to_dict().get("course_id") != course_id:
        return "Module not found", 404

    module = module_doc.to_dict()
    module['id'] = module_id

    if request.method == 'POST':
        # 1) Update metadata
        mref.update({
            "week_number": int(request.form['week_number']),
            "description": request.form['description']
        })

        # 2) Remove any checked files
        for fid in request.form.getlist('remove_files'):
            ff = db.collection("module_files").document(fid).get()
            if ff.exists:
                # file_url is relative → build absolute
                abs_file = os.path.join(current_app.config['UPLOAD_FOLDER'],
                                         ff.to_dict()['file_url'])
                try:
                    os.remove(abs_file)
                except:
                    pass
                ff.reference.delete()

        # 3) Add any new uploads (exactly same as create_module)
        upload_root = current_app.config['UPLOAD_FOLDER']
        subfolder   = 'modules'

        for f in request.files.getlist('files'):
            if not f.filename:
                continue

            orig = secure_filename(f.filename)
            ext  = os.path.splitext(orig)[1]
            name = f"{uuid.uuid4().hex}{ext}"

            rel_path = f"{subfolder}/{name}"
            abs_path = os.path.join(upload_root, rel_path)

            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            f.save(abs_path)

            db.collection("module_files").add({
                "module_id":         module_id,
                "file_url":          rel_path,
                "file_type":         ext.lstrip('.').lower(),
                "original_filename": orig,
                "uploaded_at":       firestore.SERVER_TIMESTAMP
            })

        flash('Module updated.', 'success')
        return redirect(url_for('manage_modules', course_id=course_id))

    # GET: fetch existing files
    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("module_files")
                   .where("module_id", "==", module_id)
                   .stream()
    ]

    return render_template(
        'modules/edit_module.html',
        course_id=course_id,
        module=module,
        files=files
    )
# ─── Tutor: view one module ───────────────────────────────────────────────────
@app.route('/tutor/courses/<string:course_id>/modules/<string:module_id>')
@login_required(role=['tutor','teacher'])
def view_module(course_id, module_id):
    mdoc = db.collection("modules").document(str(module_id)).get()
    if not mdoc.exists or mdoc.to_dict()["course_id"] != course_id:
        return "Module not found", 404
    module = mdoc.to_dict()

    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("module_files")
                   .where("module_id","==",module_id)
                   .stream()
    ]

    return render_template(
        'modules/view_module.html',
        course_id=course_id,
        module=module,
        files=files
    )

# ─── Tutor: delete one module ────────────────────────────────────────
@app.route('/tutor/courses/<string:course_id>/modules/<string:module_id>/delete',
    methods=['POST'])
@login_required(role=['tutor','teacher'])
def delete_module(course_id, module_id):
    db.collection("modules").document(str(module_id)).delete()
    return redirect(url_for('manage_modules', course_id=course_id))

# ─── Tutor: delete a single file from a module ──────────────────────
@app.route(
  '/tutor/courses/<string:course_id>/modules/<string:module_id>/files/<string:file_id>/delete',
  methods=['POST'])
@login_required(role=['tutor','teacher'])
def delete_module_file(course_id, module_id, file_id):
    mf = db.collection("module_files").document(str(file_id)).get()
    if mf.exists:
        try: os.remove(mf.to_dict()["file_url"])
        except: pass
        mf.reference.delete()
    return redirect(url_for('edit_module',
                            course_id=course_id,
                            module_id=module_id))


# ─── Tutor: download all modules’ files as a .zip ───—
@app.route(
    '/tutor/courses/<string:course_id>/modules/download_all',
    methods=['GET'],
    endpoint='download_all_modules'
)
@login_required()
def download_all_modules(course_id):
    # gather all module-file URLs
    module_ids = [m.id for m in db.collection("modules")
                                 .where("course_id","==",course_id)
                                 .stream()]
    files = []
    for mid in module_ids:
        for f in db.collection("module_files")\
                   .where("module_id","==",mid)\
                   .stream():
            fd = f.to_dict()
            files.append((fd["original_filename"], fd["file_url"]))

    # zip & stream exactly as before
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
    '/tutor/courses/<string:course_id>/modules/<string:module_id>/download',
    methods=['GET'],
    endpoint='download_module_files'
)
@login_required()
def download_module_files(course_id, module_id):
    files = [
        (fd := f.to_dict()) and (fd["original_filename"], fd["file_url"])
        for f in db.collection("module_files")
                   .where("module_id","==",module_id)
                   .stream()
    ]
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
@login_required(role=['tutor','teacher'])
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
               # Firestore upsert:
            db.collection("students").document(user.uid).set({
              "uid":   user.uid,
              "email": email,
              "name":  name
            }, merge=True)

            flash(f"Invitation sent to {email}!", "success")
            return redirect(url_for('manage_students'))

        except Exception as e:
            app.logger.error("Error creating/updating student: %s", e)
            flash(f"Failed to invite student: {e}", "error")
            # fall through to re-render form with error flash

    # GET → render the blank “Add New Student” form
    return render_template('students/create_student.html')

@app.route('/tutor/students')
@login_required(role=['tutor','teacher'])
def manage_students():
    students = [
        {"id": s.id, **s.to_dict()}
        for s in db.collection("students")
                   .order_by("name")
                   .stream()
    ]
    return render_template('students/manage_students.html', students=students)

@app.route('/tutor/students/<student_id>')
@login_required(role=['tutor','teacher'])
def view_student(student_id):
    doc = db.collection("students").document(str(student_id)).get()
    if not doc.exists:
        return "Student not found", 404
    student = {"id": student_id, **doc.to_dict()}
    return render_template('students/view_student.html', student=student)

@app.route('/tutor/students/<student_id>/edit', methods=['GET','POST'])
@login_required(role=['tutor','teacher'])
def edit_student(student_id):
    if request.method == 'POST':
        new_email = request.form['email'].strip().lower()
        new_name  = request.form['name'].strip()
        db.collection("students").document(str(student_id))\
          .update({"email": new_email, "name": new_name})
        flash("Student updated.", "success")
        return redirect(url_for('manage_students'))

    doc = db.collection("students").document(str(student_id)).get()
    if not doc.exists:
        return "Student not found", 404
    student = {"id": student_id, **doc.to_dict()}
    return render_template('students/edit_student.html', student=student)


@app.route('/tutor/students/<student_id>/delete', methods=['POST'])
@login_required(role=['tutor','teacher'])
def delete_student(student_id):
    db.collection("students").document(str(student_id)).delete()
    flash("Student deleted.", "info")
    return redirect(url_for('manage_students'))


@app.route("/tutor/courses/<string:course_id>/assign", methods=["GET","POST"])
@login_required(role=['tutor','teacher'])
def assign_student(course_id):
    if request.method == "POST":
        # normalize email
        student_email = request.form["student_email"].strip().lower()
        if not student_email:
            flash("Please select a student.", "error")
            return redirect(url_for("assign_student", course_id=course_id))

        # build a composite key so .set() will upsert instead of duplicate
        enrollment_id = f"{course_id}__{student_email}"

        db.collection("course_enrollments") \
          .document(enrollment_id) \
          .set({
              "course_id":     course_id,
              "student_email": student_email,
              "enrolled_at":   firestore.SERVER_TIMESTAMP
          })

        flash(f"{student_email} enrolled in course.", "success")
        return redirect(url_for("assign_student", course_id=course_id))

    all_students = [s.to_dict()["email"]
                    for s in db.collection("students")
                               .order_by("email")
                               .stream()]
    enrolled = {e.to_dict()["student_email"]
                for e in db.collection("course_enrollments")
                           .where("course_id","==",course_id)
                           .stream()}
    course = db.collection("courses").document(course_id).get().to_dict()

    return render_template(
        "students/assign_student.html",
        course=course,
        available_students=[s for s in all_students if s.lower() not in enrolled],
        enrolled=enrolled,
        course_id=course_id
    )


@app.route("/tutor/courses/<string:course_id>/assign/remove", methods=["POST"])
@login_required(role=['tutor','teacher'])
def remove_enrollment(course_id):
    # 1) normalize the email just like in assign_student
    student_email = request.form["student_email"].strip().lower()
    if not student_email:
        flash("No student selected to remove.", "error")
        return redirect(url_for("assign_student", course_id=course_id))

    # 2) build the same composite ID
    enrollment_id = f"{course_id}__{student_email}"

    # 3) delete that single doc
    db.collection("course_enrollments")\
      .document(enrollment_id)\
      .delete()

    flash(f"{student_email} has been unenrolled.", "success")
    return redirect(url_for("assign_student", course_id=course_id))

# --------------- Assignments ---------------------

# ─── Tutor: Course‐specific Assignment Hub ─────────────────────────────
@app.route('/tutor/courses/<string:course_id>/assignments')
@login_required(role=['tutor','teacher'])
def course_assignments(course_id):
    # 1) Fetch all assignments for this course
    assigns = []
    for a in db.collection("assignments") \
               .where("course_id", "==", course_id) \
               .order_by("due_date") \
               .stream():
        ad = a.to_dict()
        # 1a) Fetch attachments
        ad['files'] = [
            {"id": f.id, **f.to_dict()}
            for f in db.collection("assignment_files")
                       .where("assignment_id", "==", a.id)
                       .stream()
        ]
        # 1b) Include the assignment’s ID
        ad.update({"id": a.id})
        assigns.append(ad)

    # 2) Split into upcoming vs. past based on a UTC-aware “now”
    now = datetime.now(timezone.utc)
    upcoming, past = [], []
    for a in assigns:
        due = a['due_date']

        # 2a) If we denormalized to a bare date, make it midnight UTC
        if isinstance(due, _date) and not isinstance(due, datetime):
            due = datetime.combine(due, _time.min, tzinfo=timezone.utc)

        # 2b) If for some reason Firestore returned a naive datetime, assume UTC
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)

        # 2c) Compare two UTC-aware datetimes
        if due >= now:
            upcoming.append(a)
        else:
            past.append(a)

    # 3) Render
    return render_template(
        'assignments/hub.html',
        course_id=course_id,
        upcoming=upcoming,
        past=past
    )


@app.route(
    '/tutor/courses/<string:course_id>/assignments/create',
    methods=['GET','POST']
)
@login_required(role=['tutor','teacher'])
def create_assignment(course_id):
    if request.method == 'POST':
        title       = request.form.get('title')
        description = request.form.get('description')
        due_date    = request.form.get('due_date')

        if not title or not due_date:
            flash('Title and due date/time are required.', 'error')
        else:
            # 1) PRECREATE so you get its ID
            assignment_ref = db.collection("assignments").document()
            assignment_id  = assignment_ref.id

            # 2) Write metadata
            assignment_ref.set({
                "course_id":   course_id,
                "title":       title,
                "description": description,
                "due_date":    datetime.fromisoformat(due_date)
            })

            # 3) Handle file uploads
            upload_root = current_app.config['UPLOAD_FOLDER']
            subfolder   = 'assignments'

            for f in request.files.getlist('files'):
                if not f or not f.filename:
                    continue

                orig = secure_filename(f.filename)
                ext  = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"

                # always use forward slashes in the stored path
                rel_path = f"{subfolder}/{name}"
                abs_path = os.path.join(upload_root, rel_path)

                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                f.save(abs_path)

                db.collection("assignment_files").add({
                    "assignment_id":     assignment_id,
                    "file_url":          rel_path,               # e.g. "assignments/abc123.pdf"
                    "file_type":         ext.lstrip('.').lower(),
                    "original_filename": orig
                })

            flash('Assignment created successfully.', 'success')
            return redirect(url_for('course_assignments', course_id=course_id))

    return render_template(
        'assignments/create_assignment.html',
        course_id=course_id
    )
# ─── Tutor: View Assignment ───────────────────────────────────────────
@app.route(
  '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>'
)
@login_required(role=['tutor','teacher'])
def view_assignment(course_id, assignment_id):
    ad = db.collection("assignments").document(str(assignment_id)).get()
    if not ad.exists or ad.to_dict()["course_id"] != course_id:
        return "Assignment not found", 404
    a = ad.to_dict()

    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("assignment_files")
                   .where("assignment_id","==",assignment_id)
                   .stream()
    ]

    assignment = {
        "id": assignment_id,
        **a,
        "files": files
    }

    return render_template(
        'assignments/view_assignment.html',
        assignment=assignment
    )


# ─── Tutor: List & grade submissions for an assignment ────────────────
@app.route(
    '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>/submissions',
    methods=['GET','POST']
)
@login_required(role=['tutor','teacher'])
def assignment_submissions(course_id, assignment_id):
    ad = db.collection("assignments").document(str(assignment_id)).get()
    if not ad.exists or ad.to_dict()["course_id"] != course_id:
        abort(404)
    assignment = {"title": ad.to_dict()["title"]}

    if request.method == 'POST':
        sub_id   = request.form['sub_id']
        grade    = request.form.get('grade','').strip() or None
        feedback = request.form.get('feedback','').strip() or None
        db.collection("submissions").document(sub_id)\
          .update({"grade": grade, "feedback": feedback})
        flash("Graded submission.", "success")

    subs = []
    for s in db.collection("submissions")\
               .where("assignment_id","==",assignment_id)\
               .order_by("submitted_at", direction=firestore.Query.DESCENDING)\
               .stream():
        sd = s.to_dict()
        sd["submission_id"] = s.id
        subs.append(sd)

    return render_template(
        'assignments/submissions.html',
        course_id=course_id,
        assignment_id=assignment_id,
        assignment_title=assignment['title'],
        submissions=subs
    )

# ─── Tutor: Edit Assignment ─────────────────────────────────────────── 
@app.route(
    '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>/edit',
    methods=['GET','POST']
)
@login_required(role=['tutor','teacher'])
def edit_assignment(course_id, assignment_id):
    aref = db.collection("assignments").document(str(assignment_id))
    adoc = aref.get()
    if not adoc.exists or adoc.to_dict().get("course_id") != course_id:
        return "Assignment not found", 404

    assignment = adoc.to_dict()

    if request.method == 'POST':
        # update metadata
        title       = request.form['title']
        description = request.form.get('description')
        due_date    = request.form['due_date']
        aref.update({
            "title":       title,
            "description": description,
            "due_date":    datetime.fromisoformat(due_date)
        })

        # handle any new file uploads (same pattern as create)
        upload_root = current_app.config['UPLOAD_FOLDER']
        subfolder   = 'assignments'

        for f in request.files.getlist('files'):
            if not f or not f.filename:
                continue

            orig = secure_filename(f.filename)
            ext  = os.path.splitext(orig)[1]
            name = f"{uuid.uuid4().hex}{ext}"

            rel_path = f"{subfolder}/{name}"
            abs_path = os.path.join(upload_root, rel_path)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            f.save(abs_path)

            db.collection("assignment_files").add({
                "assignment_id":     assignment_id,
                "file_url":          rel_path,
                "file_type":         ext.lstrip('.').lower(),
                "original_filename": orig
            })

        flash('Assignment updated.', 'success')
        return redirect(url_for('course_assignments', course_id=course_id))

    # GET: fetch existing attachments
    files = [
        {"id": f.id, **f.to_dict()}
        for f in db.collection("assignment_files")
                   .where("assignment_id", "==", assignment_id)
                   .stream()
    ]

    return render_template(
        'assignments/edit_assignment.html',
        assignment={"id": assignment_id, **assignment},
        files=files
    )

# ─── Tutor: Download a single assignment‐file ────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>'
    '/files/<string:file_id>/download'
)
@login_required()
def download_assignment_file(course_id, assignment_id, file_id):
    af = db.collection("assignment_files").document(str(file_id)).get()
    if not af.exists:
        abort(404)
    row = af.to_dict()
    folder, filename = os.path.split(row['file_url'])
    return send_from_directory(
        folder, filename,
        as_attachment=True,
        download_name=row['original_filename']
    )



# ─── Tutor: Upload a single assignment‐file ───────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>'
    '/files/upload',
    methods=['POST']
)
@login_required(role=['tutor','teacher'])
def upload_assignment_file(course_id, assignment_id):
    f = request.files.get('file')
    if f and f.filename:
        orig = secure_filename(f.filename)
        ext  = os.path.splitext(orig)[1]
        name = f"{uuid.uuid4().hex}{ext}"

        upload_root = current_app.config['UPLOAD_FOLDER']
        subfolder   = 'assignments'
        rel_path = f"{subfolder}/{name}"
        abs_path = os.path.join(upload_root, rel_path)

        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        f.save(abs_path)

        db.collection("assignment_files").add({
            "assignment_id":     assignment_id,
            "file_url":          rel_path,
            "file_type":         ext.lstrip('.').lower(),
            "original_filename": orig
        })

        flash(f'Uploaded “{orig}”.', 'success')
    else:
        flash('No file selected.', 'error')

    return redirect(url_for(
        'edit_assignment',
        course_id=course_id,
        assignment_id=assignment_id
    ))

# ─── Tutor: Delete a single assignment‐file ─────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>'
    '/files/<string:file_id>/delete',
    methods=['POST']
)
@login_required(role=['tutor','teacher'])
def delete_assignment_file(course_id, assignment_id, file_id):
    af = db.collection("assignment_files").document(str(file_id)).get()
    if af.exists:
        try: os.remove(af.to_dict()["file_url"])
        except: pass
        af.reference.delete()
    flash('Attachment deleted.', 'success')
    return redirect(url_for(
        'edit_assignment',
        course_id=course_id,
        assignment_id=assignment_id
    ))

# ─── Tutor: Delete Assignment ─────────────────────────────────────────
@app.route(
  '/tutor/courses/<string:course_id>/assignments/<string:assignment_id>/delete',
  methods=['POST']
)
@login_required(role=['tutor','teacher'])
def delete_assignment(course_id, assignment_id):
    # delete assignment_files
    for f in db.collection("assignment_files")\
               .where("assignment_id","==",assignment_id)\
               .stream():
        try: os.remove(f.to_dict()["file_url"])
        except: pass
        f.reference.delete()
    # delete assignment
    db.collection("assignments").document(str(assignment_id)).delete()

    flash('Assignment deleted.', 'success')
    return redirect(url_for('course_assignments', course_id=course_id))


@app.route('/student/courses')
@login_required(role='student')
def student_courses():
    decoded    = auth.verify_id_token(session['id_token'])
    student    = decoded['email']
    courses = []
    for e in db.collection("course_enrollments")\
               .where("student_email","==",student)\
               .stream():
        cd = db.collection("courses").document(str(e.to_dict()["course_id"])).get()
        if cd.exists:
            d = cd.to_dict()
            courses.append({"id": cd.id, "name": d["name"], "description": d.get("description")})

# ─── Student: List Their Assignments ──────────────────────────────────
@app.route('/student/assignments')
@login_required(role='student')
def student_assignments():
    decoded       = auth.verify_id_token(session.get('id_token'))
    student_email = decoded.get('email')

    assignments = []
    for e in db.collection("course_enrollments")\
               .where("student_email","==",student_email)\
               .stream():
        cid = e.to_dict()["course_id"]
        for a in db.collection("assignments")\
                   .where("course_id","==",cid)\
                   .order_by("due_date")\
                   .stream():
            assignments.append({"id": a.id, **a.to_dict()})

    return render_template(
        'assignments/student_assignments.html',
        assignments=assignments
    )


# ---------------- Classess Routes (Tutor) ----------------
@app.route("/tutor/classes/calendar")
@login_required(role="tutor")
def tutor_calendar():
    decoded     = auth.verify_id_token(session.get("id_token"))
    tutor_email = decoded["email"]

    upcoming = [
        {"id": c.id, **c.to_dict()}
        for c in db.collection("classes")
                   .where("tutor_email","==",tutor_email)
                   .where("start_time",">",datetime.utcnow())
                   .order_by("start_time")
                   .stream()
    ]

    return render_template("classes/calendar.html", upcoming=upcoming)


# ─── Download a student-submitted file ──────────────────────────────────
@app.route('/files/submission/<string:sub_id>/download')
@login_required()
def download_submission_file(sub_id):
    sub = db.collection("submissions").document(sub_id).get()
    if not sub.exists or not sub.to_dict().get("file_url"):
        abort(404)
    path = sub.to_dict()["file_url"]
    folder, fname = os.path.split(path)
    return send_from_directory(folder, fname, as_attachment=True)

# ─── Tutor: list classes ──────────────────────────────────────────────
@app.route('/tutor/courses/<string:course_id>/classes')
@login_required(role=['tutor','teacher'])
def manage_classes(course_id):
    # 1) Load the course doc and abort if missing
    course_doc = db.collection("courses").document(course_id).get()
    if not course_doc.exists:
        abort(404)

    # 2) Safe-to-dict and grab name
    data = course_doc.to_dict() or {}
    course = {
        "id":   course_id,
        "name": data.get("name", "Course")
    }

    # 3) Fetch its classes
    classes = [
        {"id": c.id, **c.to_dict()}
        for c in db.collection("classes")
                   .where("course_id", "==", course_id)
                   .order_by("start_time")
                   .stream()
    ]

    return render_template(
        'classes/manage_classes.html',
        course=course,
        classes=classes,
        course_id=course_id
    )




# ─── Tutor: create a class ───────────────────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/classes/create',
    methods=['GET','POST'])
@login_required(role=['tutor','teacher'])
def create_class(course_id):
    # 0) Identify the tutor (or teacher) who’s creating this
    decoded     = auth.verify_id_token(session.get('id_token'))
    tutor_email = decoded.get('email')
    tutor_id    = decoded.get('uid')

    # 1) (Optional) pull course_name for display & later filtering
    course_doc = db.collection("courses").document(course_id).get()
    course_name = course_doc.to_dict().get("name") if course_doc.exists else None

    if request.method == 'POST':
        # 2) Grab the form data
        title        = request.form['title']
        description  = request.form.get('description')
        start_time   = datetime.fromisoformat(request.form['start_time'])
        end_time     = datetime.fromisoformat(request.form['end_time'])
        meeting_link = request.form.get('meeting_link') or None

        # 3) Create the class doc with ownership fields
        db.collection("classes").add({
            "course_id":    course_id,
            "course_name":  course_name,
            "title":        title,
            "description":  description,
            "start_time":   start_time,
            "end_time":     end_time,
            "meeting_link": meeting_link,
            "tutor_email":  tutor_email,
            "tutor_id":     tutor_id,
            "created_at":   firestore.SERVER_TIMESTAMP
        })

        flash("Class created.", "success")
        return redirect(url_for('manage_classes', course_id=course_id))

    # GET → render the form
    return render_template(
        'classes/create_class.html',
        course_id=course_id
    )

# ─── Tutor: edit a class ─────────────────────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/classes/<string:class_id>/edit',
    methods=['GET','POST']
)
@login_required(role=['tutor','teacher'])
def edit_class(course_id, class_id):
    cref = db.collection("classes").document(class_id)
    cls_snapshot = cref.get()

    # 1) Ensure the class exists and really belongs to this course
    if not cls_snapshot.exists or cls_snapshot.to_dict().get("course_id") != course_id:
        abort(404)

    cls = cls_snapshot.to_dict()
    cls["id"] = class_id

    if request.method == 'POST':
        # 2) Update
        title        = request.form['title']
        description  = request.form.get('description')
        start_time   = datetime.fromisoformat(request.form['start_time'])
        end_time     = datetime.fromisoformat(request.form['end_time'])
        meeting_link = request.form.get('meeting_link') or None

        cref.update({
            "title":        title,
            "description":  description,
            "start_time":   start_time,
            "end_time":     end_time,
            "meeting_link": meeting_link
        })
        flash("Class updated.", "success")
        return redirect(url_for('manage_classes', course_id=course_id))

    # 3) GET → render with `cls` dict and `course_id`
    return render_template(
        'classes/edit_class.html',
        cls=cls,
        course_id=course_id
    )


# ─── Tutor: delete a class ───────────────────────────────────────────
@app.route(
    '/tutor/courses/<string:course_id>/classes/<string:class_id>/delete',
    methods=['POST']
)
@login_required(role=['tutor','teacher'])
def delete_class(course_id, class_id):
    db.collection("classes").document(str(class_id)).delete()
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
    # — existing: decode token & get student email
    decoded       = auth.verify_id_token(session.get("id_token"))
    student_email = decoded.get("email")

    # — existing: build their list of enrolled courses
    courses = []
    for e in db.collection("course_enrollments")\
               .where("student_email", "==", student_email)\
               .stream():
        cid = e.to_dict().get("course_id")
        c   = db.collection("courses").document(str(cid)).get()
        if c.exists:
            courses.append({
                "id":   c.id,
                "name": c.to_dict().get("name")
            })

    # — new #1: gather all pending (future) assignments
    now                   = datetime.now(timezone.utc)
    upcoming_assignments  = []
    for course in courses:
        cid = course["id"]
        for a in db.collection("assignments") \
                   .where("course_id", "==", cid) \
                   .where("due_date",    ">=", now) \
                   .order_by("due_date") \
                   .stream():
            ad = a.to_dict()
            ad["id"] = a.id
            upcoming_assignments.append(ad)

    # — new #2: find the single, earliest upcoming class
    next_class = None
    earliest   = None
    for course in courses:
        cid = course["id"]
        q = (
            db.collection("classes")
              .where("course_id","==",cid)
              .where("start_time",">",now)
              .order_by("start_time")
              .limit(1)
              .stream()
        )
        for cl in q:
            data  = cl.to_dict()
            start = data["start_time"]
            if earliest is None or start < earliest:
                earliest   = start
                next_class = {
                    "id":    cl.id,
                    "title": data.get("title", "No title"),
                    "date":  start
                }

    # — new #3: pull the most recent graded submission
    recent_grade = None
    rg = list(
        db.collection("submissions")
          .where("student_email","==",student_email)
          .where("grade",         "!=", None)
          .order_by("submitted_at", direction=firestore.Query.DESCENDING)
          .limit(1)
          .stream()
    )
    if rg:
        rd = rg[0].to_dict()
        recent_grade = {
            "assignment": rd.get("assignment_title", "—"),
            "score":      rd.get("grade")
        }

    # — render, now passing all four contexts
    return render_template(
        "student/student_dashboard.html",
        courses=              courses,
        upcoming_assignments= upcoming_assignments,
        next_class=           next_class,
        recent_grade=         recent_grade
    )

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
