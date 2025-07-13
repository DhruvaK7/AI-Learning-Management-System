from flask import Blueprint, render_template, request, redirect, url_for, flash, g
from .db import get_db
from .firebase import login_required


def register_courses(app):
    """
    Register routes for tutor course management and public course landing.
    """
    bp = Blueprint('courses', __name__)

    @bp.route('/tutor/courses/manage')
    @login_required(role='tutor')
    def manage_courses():
        db = get_db()
        cur = db.cursor(dictionary=True)
        cur.execute(
            'SELECT id, name FROM courses WHERE tutor_email = %s',
            (g.user['email'],)
        )
        courses = cur.fetchall()
        return render_template('courses/manage_courses.html', courses=courses)

    @bp.route('/tutor/courses/create', methods=('GET', 'POST'))
    @login_required(role='tutor')
    def create_course():
        if request.method == 'POST':
            name = request.form.get('name')
            if not name:
                flash('Course name is required.', 'error')
            else:
                db = get_db()
                cur = db.cursor()
                cur.execute(
                    'INSERT INTO courses (name, tutor_email) VALUES (%s, %s)',
                    (name, g.user['email'])
                )
                db.commit()
                flash('Course created successfully.', 'success')
                return redirect(url_for('courses.manage_courses'))
        return render_template('courses/create_course.html')

    @bp.route('/tutor/courses/<int:course_id>/edit', methods=('GET', 'POST'))
    @login_required(role='tutor')
    def edit_course(course_id):
        db = get_db()
        cur = db.cursor(dictionary=True)
        cur.execute(
            'SELECT id, name FROM courses WHERE id = %s AND tutor_email = %s',
            (course_id, g.user['email'])
        )
        course = cur.fetchone()
        if not course:
            flash('Course not found or unauthorized.', 'error')
            return redirect(url_for('courses.manage_courses'))
        if request.method == 'POST':
            name = request.form.get('name')
            if not name:
                flash('Course name cannot be empty.', 'error')
            else:
                cur = db.cursor()
                cur.execute(
                    'UPDATE courses SET name = %s WHERE id = %s',
                    (name, course_id)
                )
                db.commit()
                flash('Course updated successfully.', 'success')
                return redirect(url_for('courses.manage_courses'))
        return render_template('courses/edit_course.html', course=course)

    @bp.route('/tutor/courses/<int:course_id>/delete', methods=('POST',))
    @login_required(role='tutor')
    def delete_course(course_id):
        db = get_db()
        cur = db.cursor()
        cur.execute(
            'DELETE FROM courses WHERE id = %s AND tutor_email = %s',
            (course_id, g.user['email'])
        )
        db.commit()
        flash('Course deleted.', 'success')
        return redirect(url_for('courses.manage_courses'))

    @bp.route('/courses/<int:course_id>')
    @login_required()  # public view for enrolled students
    def course_landing(course_id):
        db = get_db()
        cur = db.cursor(dictionary=True)
        cur.execute('SELECT id, name FROM courses WHERE id = %s', (course_id,))
        course = cur.fetchone()
        if not course:
            flash('Course not found.', 'error')
            return redirect(url_for('student.dashboard'))
        return render_template('courses/course_landing.html', course=course)

    app.register_blueprint(bp)
