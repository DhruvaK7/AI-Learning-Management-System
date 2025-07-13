import firebase_admin
from firebase_admin import credentials, auth

# Initialize Firebase Admin SDK
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)

# Replace with the actual UID from Firebase
uid = input("Enter user UID: ")
role = input("Enter role to assign (e.g. 'student' or 'tutor'): ")

# Set custom user claims
auth.set_custom_user_claims(uid, {'role': role})
print(f"Role '{role}' has been set for user {uid}.")
