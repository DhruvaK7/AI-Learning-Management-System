import os
from flask import Flask
from .config import Config
from .firebase import register_auth
from .dashboard import register_dashboard
from .courses import register_courses
from .modules import register_modules
from .students import register_students
# If you create these next:
# from .assignments import register_assignments
# from .classes import register_classes
# from .discussions import register_discussions

def create_app():
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(Config)

    # ensure upload folder exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # register all blueprints
    register_auth(app)
    register_dashboard(app)
    register_courses(app)
    register_modules(app)
    register_students(app)
    # register_assignments(app)
    # register_classes(app)
    # register_discussions(app)

    return app
