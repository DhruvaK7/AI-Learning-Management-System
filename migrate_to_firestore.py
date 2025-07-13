#!/usr/bin/env python3
import mysql.connector
from datetime import datetime, date
import firebase_admin
from firebase_admin import credentials, firestore

# ——— CONFIG —————————————————————————————————————————————————————

# 1) Update this only if your key lives somewhere else
SERVICE_ACCOUNT = "serviceAccountKey.json"

# 2) Your MySQL connection info
DB_CONFIG = {
    "host":     "localhost",
    "user":     "root",
    "password": "",        # change if needed
    "database": "lms"
}

# 3) The list of tables (and thus Firestore collections) you want to migrate
TABLES = [
    "courses",
    "assignments",
    "assignment_files",
    "classes",
    "course_enrollments",
    "discussion_posts",
    "modules",
    "module_files",
    "students",
    "submissions",
    "weekly_content",
]

# ——— SETUP ——————————————————————————————————————————————————————

# Initialize Firebase Admin + Firestore
cred = credentials.Certificate(SERVICE_ACCOUNT)
firebase_admin.initialize_app(cred)
db = firestore.client()

def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

# ——— UTILITIES ——————————————————————————————————————————————————

def normalize_row(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        # dates → datetime midnight (Firestore will handle timestamp conversion)
        if isinstance(v, date) and not isinstance(v, datetime):
            v = datetime.combine(v, datetime.min.time())

        # normalize any Windows-style path to URL-friendly
        if k.endswith("file_url") and isinstance(v, str):
            v = v.replace("\\", "/")

        out[k] = v
    return out

def migrate_table(table: str):
    """
    Pull *all* rows from `table`, normalize them, and write them
    into Firestore collection named `table`, using the `id` column
    as the document ID.
    """
    conn = get_db_connection()
    cur  = conn.cursor(dictionary=True)
    cur.execute(f"SELECT * FROM `{table}`")
    rows = cur.fetchall()
    conn.close()

    batch = db.batch()
    for row in rows:
        doc_id = str(row.get("id"))
        data   = normalize_row(row)
        batch.set(db.collection(table).document(doc_id), data)
    batch.commit()

    print(f"✔  {len(rows)} docs in `{table}`")

# ——— MAIN —————————————————————————————————————————————————————

if __name__ == "__main__":
    for tbl in TABLES:
        print(f"→ Migrating table `{tbl}`…")
        migrate_table(tbl)
    print("🎉 All done!")
