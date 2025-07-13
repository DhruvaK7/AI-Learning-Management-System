import firebase_admin
from firebase_admin import credentials, auth
from flask import Blueprint, render_template, request, session, redirect, url_for, current_app
from functools import wraps
from .config import Config

# Initialize Firebase once
firebase_admin.initialize_app(
    credentials.Certificate(Config.SERVICE_ACCOUNT)
)

# Auth decorator
def login_required(role=None):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            id_token = session.get("id_token")
            if not id_token:
                return redirect(url_for("auth.login"))
            try:
                decoded = auth.verify_id_token(id_token)
            except Exception:
                return redirect(url_for("auth.login"))
            user_role = decoded.get("role")
            if role and user_role != role:
                return "Access denied", 403
            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator

# Public routes: index, login, logout, no-cache headers, back-button
def register_auth(app):
    bp = Blueprint('auth', __name__)

    @bp.route("/")
    def index():
        return redirect(url_for('auth.login'))

    @bp.route("/login", methods=["GET", "POST"])
    def login():
        session.clear()
        error = None
        if request.method == "POST":
            id_token = request.form.get("idToken")
            if not id_token:
                error = "No login token provided."
            else:
                try:
                    decoded = auth.verify_id_token(id_token)
                    session["id_token"] = id_token
                    role = decoded.get("role", "student")
                    if role == "tutor":
                        return redirect(url_for("dashboard.tutor_dashboard"))
                    return redirect(url_for("dashboard.student_dashboard"))
                except Exception as e:
                    current_app.logger.error(f"Login failed: {e}")
                    error = "Authentication failed. Please try again."
        return render_template("login.html", error=error)

    @bp.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for('auth.login'))

    @app.after_request
    def add_no_cache_headers(response):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.context_processor
    def inject_back_url():
        no_back = {'index', 'auth.login', 'dashboard.tutor_dashboard', 'dashboard.student_dashboard'}
        if request.endpoint in no_back:
            return {'back_url': None}
        path = request.path.rstrip('/')
        if not path:
            return {'back_url': None}
        parent = path.rsplit('/', 1)[0] or '/'
        return {'back_url': parent}

    app.register_blueprint(bp)