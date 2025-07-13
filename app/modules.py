import os, io, zipfile, uuid
from flask import Blueprint, render_template, request, redirect, url_for, send_file, current_app
from werkzeug.utils import secure_filename
from .db import get_db_connection
from .firebase import login_required

UPLOAD_FOLDER = current_app.config.get('UPLOAD_FOLDER')

def register_modules(app):
    bp = Blueprint('modules', __name__)

    @bp.route('/tutor/modules/<int:course_id>')
    @login_required(role='tutor')
    def manage_modules(course_id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, week_number, description FROM modules WHERE course_id = %s ORDER BY week_number",
            (course_id,)
        )
        modules = cursor.fetchall()
        for m in modules:
            fc = conn.cursor(dictionary=True)
            fc.execute("SELECT id, original_filename, file_url FROM module_files WHERE module_id = %s", (m['id'],))
            m['files'] = fc.fetchall()
            fc.close()
        conn.close()
        return render_template('modules/manage_modules.html', modules=modules, course_id=course_id)

    @bp.route('/tutor/modules/<int:course_id>/create', methods=['GET','POST'])
    @login_required(role='tutor')
    def create_module(course_id):
        if request.method=='POST':
            week = request.form['week_number']
            desc = request.form['description']
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO modules (course_id, week_number, description) VALUES (%s,%s,%s)",
                (course_id, week, desc)
            )
            module_id = cur.lastrowid
            for f in request.files.getlist('files'):
                if not f or not f.filename: continue
                orig = secure_filename(f.filename)
                ext = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                f.save(path)
                cur.execute(
                    "INSERT INTO module_files (module_id, file_url, file_type, original_filename) VALUES (%s,%s,%s,%s)",
                    (module_id, path, ext.lstrip('.').lower(), orig)
                )
            conn.commit()
            conn.close()
            return redirect(url_for('modules.manage_modules', course_id=course_id))
        return render_template('modules/create_module.html', course_id=course_id)

    @bp.route('/tutor/modules/<int:module_id>/edit', methods=['GET','POST'])
    @login_required(role='tutor')
    def edit_module(module_id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        if request.method=='POST':
            week = request.form['week_number']; desc = request.form['description']
            cur.execute("UPDATE modules SET week_number=%s, description=%s WHERE id=%s", (week, desc, module_id))
            for fid in request.form.getlist('remove_files'):
                cur.execute("SELECT file_url FROM module_files WHERE id=%s", (fid,))
                row = cur.fetchone()
                if row:
                    try: os.remove(row['file_url'])
                    except: pass
                cur.execute("DELETE FROM module_files WHERE id=%s", (fid,))
            for f in request.files.getlist('files'):
                if not f or not f.filename: continue
                orig = secure_filename(f.filename)
                ext = os.path.splitext(orig)[1]
                name = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(app.config['UPLOAD_FOLDER'], name)
                f.save(path)
                cur.execute(
                    "INSERT INTO module_files (module_id, file_url, file_type, original_filename) VALUES (%s,%s,%s,%s)",
                    (module_id, path, ext.lstrip('.').lower(), orig)
                )
            conn.commit(); conn.close()
            return redirect(url_for('modules.manage_modules', course_id=request.form['course_id']))
        cur.execute("SELECT * FROM modules WHERE id=%s", (module_id,))
        module = cur.fetchone()
        cur.execute("SELECT id, original_filename FROM module_files WHERE module_id=%s", (module_id,))
        files = cur.fetchall()
        conn.close()
        return render_template('modules/edit_module.html', module=module, files=files)

    @bp.route('/tutor/modules/files/<int:file_id>/delete')
    @login_required(role='tutor')
    def delete_module_file(file_id):
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT module_id, file_url FROM module_files WHERE id=%s", (file_id,))
        row = cur.fetchone()
        if row:
            try: os.remove(row[1])
            except: pass
            cur.execute("DELETE FROM module_files WHERE id=%s", (file_id,))
            conn.commit()
        conn.close()
        return redirect(url_for('modules.edit_module', module_id=row[0]))

    @bp.route('/tutor/modules/<int:course_id>/download_all')
    @login_required(role='tutor')
    def download_all_modules(course_id):
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT mf.original_filename, mf.file_url FROM module_files mf JOIN modules m ON m.id=mf.module_id WHERE m.course_id=%s", (course_id,))
        files = cur.fetchall(); conn.close()
        mem = io.BytesIO()
        with zipfile.ZipFile(mem, 'w') as z:
            for orig, path in files:
                z.write(path, arcname=orig)
        mem.seek(0)
        return send_file(mem, mimetype='application/zip', as_attachment=True, download_name=f'course_{course_id}_modules.zip')

    @bp.route('/tutor/modules/<int:module_id>/download')
    @login_required(role='tutor')
    def download_module_files(module_id):
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT original_filename, file_url FROM module_files WHERE module_id=%s", (module_id,))
        files = cur.fetchall(); conn.close()
        if not files: return "No files to download", 404
        mem = io.BytesIO()
        with zipfile.ZipFile(mem, 'w') as z:
            for orig, path in files:
                z.write(path, arcname=orig)
        mem.seek(0)
        return send_file(mem, mimetype='application/zip', as_attachment=True, download_name=f'module_{module_id}_files.zip')

    @bp.route('/tutor/modules/<int:module_id>/delete')
    @login_required(role='tutor')
    def delete_module(module_id):
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("SELECT course_id FROM modules WHERE id=%s", (module_id,))
        course_id = cur.fetchone()[0]
        cur.execute("DELETE FROM modules WHERE id=%s", (module_id,))
        conn.commit(); conn.close()
        return redirect(url_for('modules.manage_modules', course_id=course_id))

    # Student stub
    @bp.route("/student/modules")
    @login_required(role="student")
    def module_access():
        return render_template("student/module_access.html")

    app.register_blueprint(bp)