import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY")
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "static/uploads/modules")
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "lms")
    SERVICE_ACCOUNT = os.getenv("SERVICE_ACCOUNT", "serviceAccountKey.json")