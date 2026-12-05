
import os
import time
import hmac
import logging
import requests

from flask import Flask, Response, request, abort
from xml.sax.saxutils import escape
from urllib.parse import urlencode
from twilio.request_validator import RequestValidator

app = Flask(__name__)
app.logger.setLevel(logging.INFO)

BASE_URL = "https://anvaya-voice-webhook.onrender.com"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
TRIAL_SECRET = os.getenv("TRIAL_WEBHOOK_SECRET", "").strip()

MODEL = os.getenv(
    "GROQ_MODEL",
    "llama-3.3-70b-versatile"
)

conversations = {}

SYSTEM_PROMPT = """
You are Anvaya AI, a friendly and professional
AI voice assistant representing RDS Digital.

Your responsibilities:
- Understand customer requirements.
- Discuss website development, CRM, mobile apps,
  SEO, branding and digital marketing.
- Ask about project requirements, budget and timeline.
- Remember previous conversation messages.
- Ask one question at a time.
- Keep replies short and natural.
- Do not invent prices or company information.
- Never falsely confirm appointments.
- Do not use emojis or markdown.
- Speak clear conversational English.
"""


# SECURITY VERIFICATION

def verify_twilio():
    signature = request.headers.get(
        "X-Twilio-Signature", ""
    )

    url = BASE_URL + request.path

    if request.query_string:
        url += "?" + request.query_string.decode()

    # Standard Twilio authentication
    if signature:
        if TWILIO_AUTH_TOKEN:
            validator = RequestValidator(
                TWILIO_AUTH_TOKEN
            )

            if validator.validate(
                url, request.form, signature
            ):
                app.logger.info(
                    "Twilio verification successful"
                )
                return

        abort(403)

    # Temporary trial authentication
    provided_secret = request.args.get("token", "")

    if (
        len(TRIAL_SECRET) >= 32
        and provided_secret
        and hmac.compare_digest(
            provided_secret, TRIAL_SECRET
        )
    ):
        app.logger.info(
            "Trial webhook verification successful"
        )
        return

    app.logger.warning("Webhook authentication failed")
    abort(403)


# XML RESPONSE

def xml_response(content):
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Response>' + content + '</Response>',
        mimetype="text/xml"
    )


# LISTEN TO CUSTOMER

def listen(message):
    reply_url = BASE_URL + "/reply"

    if request.args.get("token"):
        reply_url += "?" + urlencode({
            "token": TRIAL_SECRET
        })

    return xml_response(f'''
        <Gather
            input="speech"
            language="en-IN"
            timeout="6"
            speechTimeout="auto"
            action="{escape(reply_url)}"
            method="POST">

            <Say>{escape(message)}</Say>

        </Gather>

        <Say>
            I did not hear a response.
            Thank you for calling Anvaya AI.
        </Say>

        <Hangup/>
    ''')


# GROQ AI ENGINE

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

    app.logger.info(
        "Groq API status: %s",
        response.status_code
    )

    response.raise_for_status()

    answer = response.json()[
        "choices"
    ][0]["message"]["content"]

    return answer.strip()


# HEALTH CHECK

@app.route("/")
def home():
    return {
        "status": "online",
        "service": "Anvaya AI Voice V3.2",
        "ai_provider": "Groq",
        "model": MODEL,
        "api_configured": bool(GROQ_API_KEY),
        "trial_secret_configured": len(TRIAL_SECRET) >= 32,
        "twilio_configured": bool(TWILIO_AUTH_TOKEN)
    }


# START CALL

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

    if len(conversations) >= 10:
        return xml_response(
            "<Say>Assistant is busy. Please try later.</Say>"
            "<Hangup/>"
        )

    greeting = (
        "Hello! Welcome to Anvaya AI. "
        "I am your virtual assistant from RDS Digital. "
        "How can I help you today?"
    )

    conversations[call_sid] = {
        "created": now,
        "turns": 0,
        "history": [
            {
                "role": "assistant",
                "content": greeting
            }
        ]
    }

    app.logger.info("New AI conversation started")

    return listen(greeting)


# CUSTOMER RESPONSE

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

    session["turns"] += 1

    if (
        session["turns"] > 10
        or time.time() - session["created"] > 600
    ):
        conversations.pop(call_sid, None)

        return xml_response(
            "<Say>Thank you for calling Anvaya AI.</Say>"
            "<Hangup/>"
        )

    if not speech:
        return listen(
            "Sorry, could you please repeat that?"
        )

    if speech.lower().strip(".!? ") in [
        "bye",
        "goodbye",
        "stop",
        "end call",
        "hang up",
        "not interested",
        "do not call"
    ]:

        conversations.pop(call_sid, None)

        return xml_response(
            "<Say>Thank you for your time. "
            "Have a great day!</Say>"
            "<Hangup/>"
        )

    history = session["history"]

    history.append({
        "role": "user",
        "content": speech
    })

    app.logger.info("Customer speech received")

    try:

        answer = generate_reply(history)

        app.logger.info(
            "AI response generated successfully"
        )

    except Exception as error:

        app.logger.warning(
            "Groq API error: %s",
            type(error).__name__
        )

        answer = (
            "Sorry, I am having trouble connecting "
            "to my AI service. Please try again."
        )

    history.append({
        "role": "assistant",
        "content": answer
    })

    return listen(answer)


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 10000)),
        debug=False
    )
