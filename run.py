# run.py (entry point)
from flask import Flask
from dotenv import load_dotenv

# load environment before importing app factory
load_dotenv()
from app import create_app

app = create_app()

if __name__ == '__main__':
    app.run(debug=True)
