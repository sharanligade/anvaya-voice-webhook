
from flask import Flask, Response, request
from xml.sax.saxutils import escape

app = Flask(__name__)

BASE_URL = "https://anvaya-voice-webhook.onrender.com"

def xml_response(content):
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Response>' + content + '</Response>',
        mimetype="text/xml"
    )

@app.route("/")
def home():
    return {
        "status": "online",
        "service": "Anvaya AI Voice V2"
    }

@app.route("/voice", methods=["GET", "POST"])
def voice():
    return xml_response(f'''
        <Gather input="speech"
                language="en-IN"
                timeout="5"
                speechTimeout="auto"
                action="{BASE_URL}/reply"
                method="POST">
            <Say>
                Hello! Welcome to Anvaya AI.
                What service are you looking for today?
            </Say>
        </Gather>
        <Say>Sorry, I did not hear your response.</Say>
        <Hangup/>
    ''')

@app.route("/reply", methods=["POST"])
def reply():
    speech = request.form.get("SpeechResult", "").strip()
    text = speech.lower()

    if not speech:
        answer = "Sorry, I could not understand you."
    elif "website" in text:
        answer = "Great! We provide website development services."
    elif "marketing" in text:
        answer = "We provide digital marketing services."
    elif "crm" in text:
        answer = "We provide customized CRM solutions."
    else:
        answer = "Thank you. I heard you say " + speech

    return xml_response(f'''
        <Say>{escape(answer)}</Say>
        <Say>Thank you for testing Anvaya AI.</Say>
        <Hangup/>
    ''')
