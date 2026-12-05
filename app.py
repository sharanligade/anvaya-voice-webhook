
import os
import time
import requests

from flask import Flask, Response, request, abort
from xml.sax.saxutils import escape
from twilio.request_validator import RequestValidator

app = Flask(__name__)

BASE_URL = "https://anvaya-voice-webhook.onrender.com"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")

MODEL = os.getenv(
    "GROQ_MODEL",
    "llama-3.3-70b-versatile"
)

conversations = {}

SYSTEM_PROMPT = """
You are Anvaya AI, a friendly voice assistant
representing RDS Digital.

Your responsibilities:
- Understand customer requirements.
- Answer questions naturally.
- Discuss website development, CRM,
  digital marketing and mobile apps.
- Ask about budget and project timeline.
- Ask one question at a time.
- Keep replies short, maximum two sentences.
- Do not invent prices or confirmed appointments.
- Be polite and professional.
- Reply in the language used by the customer.
"""

def verify_twilio():
    if not TWILIO_AUTH_TOKEN:
        abort(503)

    validator = RequestValidator(TWILIO_AUTH_TOKEN)

    url = BASE_URL + request.path
    if request.query_string:
        url += "?" + request.query_string.decode()

    signature = request.headers.get(
        "X-Twilio-Signature", ""
    )

    if not validator.validate(
        url, request.form, signature
    ):
        abort(403)


def xml_response(content):
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Response>' + content + '</Response>',
        mimetype="text/xml"
    )


def listen(message):
    return xml_response(f'''
        <Gather input="speech"
                language="en-IN"
                timeout="6"
                speechTimeout="auto"
                action="{BASE_URL}/reply"
                method="POST">
            <Say>{escape(message)}</Say>
        </Gather>
        <Say>
            I did not hear a response.
            Thank you for calling Anvaya AI.
        </Say>
        <Hangup/>
    ''')


def generate_reply(history):
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                }
            ] + history[-12:],
            "temperature": 0.5,
            "max_tokens": 100
        },
        timeout=6
    )

    response.raise_for_status()

    return response.json()["choices"][0]["message"]["content"]


@app.route("/")
def home():
    return {
        "status": "online",
        "service": "Anvaya AI Voice V3",
        "ai_provider": "Groq",
        "api_configured": bool(GROQ_API_KEY)
    }


@app.route("/voice", methods=["GET", "POST"])
def voice():
    if request.method == "GET":
        return {"status": "voice endpoint ready"}

    verify_twilio()

    call_sid = request.form.get("CallSid", "")
    if not call_sid:
        abort(400)

    now = time.time()

    for sid in list(conversations):
        if now - conversations[sid]["created"] > 600:
            conversations.pop(sid, None)

    greeting = (
        "Hello! Welcome to Anvaya AI. "
        "I am your virtual assistant. "
        "How can I help you today?"
    )

    conversations[call_sid] = {
        "created": now,
        "history": [
            {"role": "assistant", "content": greeting}
        ],
        "turns": 0
    }

    return listen(greeting)


@app.route("/reply", methods=["POST"])
def reply():
    verify_twilio()

    call_sid = request.form.get("CallSid", "")
    speech = request.form.get(
        "SpeechResult", ""
    ).strip()[:1500]

    session = conversations.get(call_sid)

    if not session:
        return xml_response(
            "<Say>Session expired. Please call again.</Say>"
            "<Hangup/>"
        )

    if not speech:
        return listen(
            "Sorry, could you please repeat that?"
        )

    if speech.lower().strip(".!? ") in [
        "bye", "goodbye", "stop", "end call",
        "not interested", "do not call"
    ]:
        conversations.pop(call_sid, None)

        return xml_response("""
            <Say>
                Thank you for your time.
                Have a great day!
            </Say>
            <Hangup/>
        """)

    session["turns"] += 1

    if session["turns"] > 10:
        conversations.pop(call_sid, None)
        return xml_response(
            "<Say>Thank you for testing Anvaya AI.</Say>"
            "<Hangup/>"
        )

    history = session["history"]

    history.append({
        "role": "user",
        "content": speech
    })

    try:
        answer = generate_reply(history)

    except Exception as error:
        app.logger.warning(
            "Groq request failed: %s",
            type(error).__name__
        )

        answer = (
            "Sorry, I am having trouble connecting "
            "to my AI service. Could you try again?"
        )

    history.append({
        "role": "assistant",
        "content": answer
    })

    return listen(answer)
