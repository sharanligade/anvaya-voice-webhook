
from flask import Flask, Response

app = Flask(__name__)

@app.route("/")
def home():
    return {"status": "online", "service": "Anvaya AI Voice"}

@app.route("/voice", methods=["GET", "POST"])
def voice():
    twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>
        Hello! Welcome to Anvaya AI.
        Your cloud calling assistant is working successfully.
        Thank you for calling.
    </Say>
    <Hangup/>
</Response>"""
    return Response(twiml, mimetype="text/xml")
