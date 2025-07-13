from flask import Blueprint, render_template, session
from firebase_admin import auth
from .db import get_db_connection
from .firebase import login_required

def register_dashboard(app):
    bp = Blueprint('dashboard', __name__)

    @bp.route("/tutor/dashboard")
    @login_required(role="tutor")
    def tutor_dashboard():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        decoded = auth.verify_id_token(session.get("id_token"))
        tutor_email = decoded.get("email")
        cursor.execute(
            "SELECT id, name FROM courses WHERE tutor_email = %s ORDER BY name",
            (tutor_email,)
        )
        courses = cursor.fetchall()
        conn.close()
        return render_template("tutor_dashboard.html", courses=courses)

    @bp.route("/student/dashboard")
    @login_required(role="student")
    def student_dashboard():
        decoded = auth.verify_id_token(session.get("id_token"))
        student_email = decoded.get("email")
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT c.id, c.name
            FROM courses c
            JOIN course_enrollments e ON c.id = e.course_id
            WHERE e.student_email = %s
            """,
            (student_email,)
        )
        courses = [dict(id=r[0], name=r[1]) for r in cursor.fetchall()]
        conn.close()
        return render_template("student/student_dashboard.html", courses=courses)
