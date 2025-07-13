from flask import Blueprint, render_template, request, redirect, url_for
from .db import get_db_connection
from .firebase import login_required

def register_students(app):
    bp = Blueprint('students', __name__)

    # Tutor CRUD & enrollment
    @bp.route('/tutor/students')
    @login_required(role='tutor')
    def manage_students():
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id, email, name FROM students ORDER BY name")
        students = cur.fetchall(); conn.close()
        return render_template('students/manage_students.html', students=students)

    @bp.route('/tutor/students/create', methods=['GET','POST'])
    @login_required(role='tutor')
    def create_student():
        if request.method=='POST':
            email = request.form['email']; name = request.form['name']
            conn = get_db_connection(); cur = conn.cursor()
            cur.execute("INSERT INTO students (email, name) VALUES (%s,%s)", (email, name))
            conn.commit(); conn.close()
            return redirect(url_for('students.manage_students'))
        return render_template('students/create_student.html')

    @bp.route('/tutor/students/<int:student_id>/edit', methods=['GET','POST'])
    @login_required(role='tutor')
    def edit_student(student_id):
        conn = get_db_connection(); cur = conn.cursor(dictionary=True)
        if request.method=='POST':
            email = request.form['email']; name = request.form['name']
            cur.execute("UPDATE students SET email=%s, name=%s WHERE id=%s", (email, name, student_id))
            conn.commit(); conn.close()
            return redirect(url_for('students.manage_students'))
        cur.execute("SELECT id,email,name FROM students WHERE id=%s", (student_id,))
        student = cur.fetchone(); conn.close()
        if not student: return "Student not found", 404
        return render_template('students/edit_student.html', student=student)

    @bp.route('/tutor/students/<int:student_id>/delete')
    @login_required(role='tutor')
    def delete_student(student_id):
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM students WHERE id=%s", (student_id,))
        conn.commit(); conn.close()
        return redirect(url_for('students.manage_students'))

    @bp.route('/tutor/courses/<int:course_id>/assign', methods=['GET','POST'])
    @login_required(role='tutor')
    def assign_student(course_id):
        conn = get_db_connection(); cur = conn.cursor(dictionary=True)
        if request.method=='POST':
            email = request.form['student_email']
            cur.execute("INSERT INTO course_enrollments (course_id, student_email) VALUES (%s,%s)", (course_id, email))
            conn.commit(); conn.close()
            return redirect(url_for('students.assign_student', course_id=course_id))
        cur.execute("SELECT email FROM students ORDER BY email")
        all_s = [r['email'] for r in cur.fetchall()]
        cur.execute("SELECT student_email FROM course_enrollments WHERE course_id=%s", (course_id,))
        enrolled = {r['student_email'] for r in cur.fetchall()}
        cur.execute("SELECT name FROM courses WHERE id=%s", (course_id,))
        course = cur.fetchone(); conn.close()
        available = [s for s in all_s if s not in enrolled]
        return render_template('students/assign_student.html', course=course, available_students=available, enrolled=enrolled, course_id=course_id)

    @bp.route('/tutor/courses/<int:course_id>/assign/remove')
    @login_required(role='tutor')
    def remove_enrollment(course_id):
        email = request.args.get('student_email')
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM course_enrollments WHERE course_id=%s AND student_email=%s", (course_id, email))
        conn.commit(); conn.close()
        return redirect(url_for('students.assign_student', course_id=course_id))

    app.register_blueprint(bp)