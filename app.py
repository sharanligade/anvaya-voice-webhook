
import os
import time
import logging
import requests

from flask import Flask, Response, request, abort
from xml.sax.saxutils import escape
from twilio.request_validator import RequestValidator

app = Flask(__name__)
app.logger.setLevel(logging.INFO)

# ==========================================
# SERVER CONFIGURATION
# ==========================================

BASE_URL = "https://anvaya-voice-webhook.onrender.com"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

TWILIO_AUTH_TOKEN = os.getenv(
    "TWILIO_AUTH_TOKEN", ""
).strip()

MODEL = os.getenv(
    "GROQ_MODEL",
    "llama-3.3-70b-versatile"
).strip()

conversations = {}

SYSTEM_PROMPT = """
You are Anvaya AI, a professional and friendly
voice assistant representing RDS Digital.

Your responsibilities:
- Understand customer requirements.
- Respond naturally like a human assistant.
- Discuss website development, CRM, mobile apps,
  digital marketing, SEO and branding.
- Ask about the customer's project, budget,
  requirements and timeline.
- Ask only one question at a time.
- Keep responses short and conversational.
- Remember previous messages in the conversation.
- Do not invent prices or company information.
- Do not falsely confirm appointments.
- Be polite, helpful and professional.
- Do not use markdown, emojis or special formatting.
- Respond in the language used by the customer.
"""

# ==========================================
# TWILIO SECURITY VALIDATION
# ==========================================

def verify_twilio():

    token = os.getenv(
        "TWILIO_AUTH_TOKEN", ""
    ).strip()

    if not token:
        app.logger.warning(
            "Twilio Auth Token missing"
        )
        abort(503)

    signature = request.headers.get(
        "X-Twilio-Signature", ""
    )

    if not signature:
        app.logger.warning(
            "Twilio signature missing"
        )
        abort(403)

    url = BASE_URL.rstrip("/") + request.path

    if request.query_string:
        url += "?" + request.query_string.decode()

    validator = RequestValidator(token)

    if not validator.validate(
        url,
        request.form,
        signature
    ):
        app.logger.warning(
            "Twilio signature mismatch: path=%s",
            request.path
        )
        abort(403)

    app.logger.info(
        "Twilio verification successful: %s",
        request.path
    )


# ==========================================
# TWIML XML RESPONSE
# ==========================================

def xml_response(content):

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Response>'
        + content +
        '</Response>'
    )

    return Response(
        xml,
        mimetype="text/xml"
    )


# ==========================================
# LISTEN TO CUSTOMER
# ==========================================

def listen(message):

    return xml_response(f'''
        <Gather
            input="speech"
            language="en-IN"
            timeout="6"
            speechTimeout="auto"
            action="{BASE_URL}/reply"
            method="POST">

            <Say>{escape(message)}</Say>

        </Gather>

        <Say>
            Sorry, I did not hear a response.
            Thank you for calling Anvaya AI.
            Have a great day.
        </Say>

        <Hangup/>
    ''')


# ==========================================
# GROQ AI RESPONSE GENERATOR
# ==========================================

def generate_reply(history):

    if not GROQ_API_KEY:
        raise RuntimeError("Groq API key missing")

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
        "Groq API response status: %s",
        response.status_code
    )

    response.raise_for_status()

    data = response.json()

    answer = data["choices"][0]["message"]["content"]

    if not answer:
        raise RuntimeError("Empty AI response")

    return answer.strip()


# ==========================================
# SERVER HEALTH CHECK
# ==========================================

@app.route("/")
def home():

    return {
        "status": "online",
        "service": "Anvaya AI Voice V3.1",
        "ai_provider": "Groq",
        "model": MODEL,
        "api_configured": bool(GROQ_API_KEY),
        "twilio_configured": bool(TWILIO_AUTH_TOKEN)
    }


# ==========================================
# START VOICE CALL
# ==========================================

@app.route("/voice", methods=["GET", "POST"])
def voice():

    if request.method == "GET":

        return {
            "status": "ready",
            "service": "Anvaya AI Voice V3.1",
            "endpoint": "/voice",
            "method": "POST"
        }

    verify_twilio()

    call_sid = request.form.get(
        "CallSid", ""
    )

    if not call_sid:
        abort(400)

    now = time.time()

    # Remove expired conversations

    for sid in list(conversations):

        if now - conversations[sid]["created"] > 600:

            conversations.pop(sid, None)

    greeting = (
        "Hello! Welcome to Anvaya AI. "
        "I am your virtual assistant from RDS Digital. "
        "How can I help you today?"
    )

    conversations[call_sid] = {

        "created": now,

        "history": [
            {
                "role": "assistant",
                "content": greeting
            }
        ],

        "turns": 0
    }

    app.logger.info(
        "New AI conversation started"
    )

    return listen(greeting)


# ==========================================
# HANDLE CUSTOMER RESPONSE
# ==========================================

@app.route("/reply", methods=["POST"])
def reply():

    verify_twilio()

    call_sid = request.form.get(
        "CallSid", ""
    )

    speech = request.form.get(
        "SpeechResult", ""
    ).strip()[:1500]

    session = conversations.get(call_sid)

    if not session:

        return xml_response("""
            <Say>
                Your session has expired.
                Please call again.
            </Say>
            <Hangup/>
        """)

    # Limit conversation duration

    if time.time() - session["created"] > 600:

        conversations.pop(call_sid, None)

        return xml_response("""
            <Say>
                Thank you for speaking with Anvaya AI.
                Have a great day.
            </Say>
            <Hangup/>
        """)

    session["turns"] += 1

    # Limit conversation turns

    if session["turns"] > 10:

        conversations.pop(call_sid, None)

        return xml_response("""
            <Say>
                Thank you for testing Anvaya AI.
                Have a wonderful day.
            </Say>
            <Hangup/>
        """)

    if not speech:

        return listen(
            "Sorry, could you please repeat that?"
        )

    app.logger.info(
        "Customer speech received"
    )

    normalized = speech.lower().strip(".!? ")

    # End conversation

    if normalized in [
        "bye",
        "goodbye",
        "stop",
        "end call",
        "hang up",
        "not interested",
        "do not call",
        "thank you goodbye"
    ]:

        conversations.pop(call_sid, None)

        return xml_response("""
            <Say>
                Thank you for your time.
                Have a great day!
            </Say>
            <Hangup/>
        """)

    history = session["history"]

    history.append({
        "role": "user",
        "content": speech
    })

    try:

        answer = generate_reply(history)

        app.logger.info(
            "AI response generated successfully"
        )

    except requests.exceptions.Timeout:

        app.logger.warning(
            "Groq API request timed out"
        )

        answer = (
            "Sorry, my response is taking longer "
            "than expected. Could you please repeat?"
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


# ==========================================
# ERROR HANDLERS
# ==========================================

@app.errorhandler(403)
def forbidden(error):

    return {
        "error": "Twilio authentication failed",
        "status": 403
    }, 403


@app.errorhandler(503)
def unavailable(error):

    return {
        "error": "Server configuration incomplete",
        "status": 503
    }, 503


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":

    port = int(os.getenv("PORT", 10000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
