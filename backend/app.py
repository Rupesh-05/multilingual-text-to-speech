from flask import Flask, jsonify, request, send_file, session
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from deep_translator import GoogleTranslator
from functools import wraps, lru_cache
import edge_tts
import asyncio
import sqlite3
import io
import os
import re
import time
import threading


app = Flask(__name__)

# =====================================================
# CONFIGURATION
# =====================================================

FRONTEND_URL = os.getenv("FRONTEND_URL", "").rstrip("/")

app.secret_key = os.getenv(
    "SECRET_KEY",
    "development-secret-key-change-in-production"
)

allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173"
]

if FRONTEND_URL:
    allowed_origins.append(FRONTEND_URL)

CORS(
    app,
    origins=allowed_origins,
    supports_credentials=True
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = (
    "None" if FRONTEND_URL else "Lax"
)
app.config["SESSION_COOKIE_SECURE"] = bool(FRONTEND_URL)


# =====================================================
# DATABASE
# =====================================================

DATABASE = os.path.join(
    os.path.dirname(__file__),
    "tts_app.db"
)


def get_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():

    connection = get_db()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS speech_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            language TEXT NOT NULL,
            voice TEXT NOT NULL,
            rate REAL NOT NULL,
            date TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    connection.commit()
    connection.close()


# Initialize database when Flask/Gunicorn loads
init_db()


# =====================================================
# SUPPORTED VOICES
# =====================================================

VOICES = {

    "en-US": {
        "female": "en-US-AriaNeural",
        "male": "en-US-GuyNeural"
    },

    "hi-IN": {
        "female": "hi-IN-SwaraNeural",
        "male": "hi-IN-MadhurNeural"
    },

    "gu-IN": {
        "female": "gu-IN-DhwaniNeural",
        "male": "gu-IN-NiranjanNeural"
    },

    "mr-IN": {
        "female": "mr-IN-AarohiNeural",
        "male": "mr-IN-ManoharNeural"
    },

    "es-ES": {
        "female": "es-ES-ElviraNeural",
        "male": "es-ES-AlvaroNeural"
    },

    "fr-FR": {
        "female": "fr-FR-DeniseNeural",
        "male": "fr-FR-HenriNeural"
    },

    "de-DE": {
        "female": "de-DE-KatjaNeural",
        "male": "de-DE-ConradNeural"
    },

    "te-IN": {
        "female": "te-IN-ShrutiNeural",
        "male": "te-IN-MohanNeural"
    }
}


LANGUAGE_CODES = {
    "en-US": "en",
    "hi-IN": "hi",
    "gu-IN": "gu",
    "mr-IN": "mr",
    "es-ES": "es",
    "fr-FR": "fr",
    "de-DE": "de",
    "te-IN": "te"
}


# =====================================================
# LOGIN PROTECTION
# =====================================================

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            return jsonify({
                "error": "Please log in first"
            }), 401

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# TRANSLATION SYSTEM
# CACHING + REQUEST SPACING + RETRIES
# =====================================================

_translation_lock = threading.Lock()

_last_translation_request = 0

_MIN_TRANSLATION_INTERVAL = 1.2


def is_translation_rate_limit(error):

    message = str(error).lower()

    return (
        "too many requests" in message
        or "rate limit" in message
        or "429" in message
        or "quota" in message
    )


@lru_cache(maxsize=256)
def translate_text(text, language):

    global _last_translation_request

    # English does not need translation
    if language == "en-US":
        return text

    if language not in LANGUAGE_CODES:
        raise Exception("Unsupported translation language")

    # Serialize translation requests within this process
    with _translation_lock:

        max_attempts = 3

        for attempt in range(max_attempts):

            try:

                # Maintain a minimum gap between requests
                current_time = time.time()

                elapsed = (
                    current_time - _last_translation_request
                )

                if elapsed < _MIN_TRANSLATION_INTERVAL:

                    time.sleep(
                        _MIN_TRANSLATION_INTERVAL - elapsed
                    )

                _last_translation_request = time.time()

                translated =  GoogleTranslator(
                    source="en",
                    target=LANGUAGE_CODES[language]
                ).translate(text)

                if not translated:
                    raise Exception(
                        "Translation returned empty text"
                    )

                return translated

            except Exception as error:

                if (
                    is_translation_rate_limit(error)
                    and attempt < max_attempts - 1
                ):

                    wait_time = 5 * (attempt + 1)

                    time.sleep(wait_time)

                    continue

                raise


def translation_error_message(error):

    message = str(error).lower()

    if (
        "too many requests" in message
        or "rate limit" in message
        or "429" in message
        or "quota" in message
    ):

        return (
            "Translation service is temporarily busy. "
            "Please wait a few minutes and try again."
        )

    return (
        "Translation failed. Please check your internet "
        "connection and try again."
    )


# =====================================================
# HEALTH CHECK
# =====================================================

@app.route("/api/health", methods=["GET"])
def health():

    return jsonify({
        "status": "success",
        "message": "Text-to-Speech Backend is running!"
    })


# =====================================================
# REGISTER
# =====================================================

@app.route("/api/register", methods=["POST"])
def register():

    data = request.get_json(silent=True) or {}

    username = data.get("username", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not username or not email or not password:

        return jsonify({
            "error": "All fields are required"
        }), 400

    if not re.match(
        r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        email
    ):

        return jsonify({
            "error": "Enter a valid email address"
        }), 400

    if len(password) < 8:

        return jsonify({
            "error": "Password must contain at least 8 characters"
        }), 400

    connection = get_db()

    try:

        cursor = connection.execute(
            """
            INSERT INTO users (username, email, password)
            VALUES (?, ?, ?)
            """,
            (
                username,
                email,
                generate_password_hash(password)
            )
        )

        connection.commit()

        session.clear()

        session["user_id"] = cursor.lastrowid
        session["username"] = username

        return jsonify({
            "status": "success",
            "message": "Registration successful",
            "username": username
        }), 201

    except sqlite3.IntegrityError:

        return jsonify({
            "error": "This email is already registered"
        }), 409

    finally:

        connection.close()


# =====================================================
# LOGIN
# =====================================================

@app.route("/api/login", methods=["POST"])
def login():

    data = request.get_json(silent=True) or {}

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:

        return jsonify({
            "error": "Enter your email and password"
        }), 400

    connection = get_db()

    user = connection.execute(
        "SELECT * FROM users WHERE email = ?",
        (email,)
    ).fetchone()

    connection.close()

    if not user or not check_password_hash(
        user["password"],
        password
    ):

        return jsonify({
            "error": "Invalid email or password"
        }), 401

    session.clear()

    session["user_id"] = user["id"]
    session["username"] = user["username"]

    return jsonify({
        "status": "success",
        "message": "Login successful",
        "username": user["username"]
    })


# =====================================================
# CHECK CURRENT USER
# =====================================================

@app.route("/api/me", methods=["GET"])
def current_user():

    if "user_id" not in session:

        return jsonify({
            "logged_in": False
        })

    return jsonify({
        "logged_in": True,
        "username": session["username"]
    })


# =====================================================
# LOGOUT
# =====================================================

@app.route("/api/logout", methods=["POST"])
def logout():

    session.clear()

    return jsonify({
        "status": "success",
        "message": "Logged out successfully"
    })


# =====================================================
# SAVE SPEECH HISTORY
# =====================================================

@app.route("/api/history", methods=["POST"])
@login_required
def save_history():

    data = request.get_json(silent=True) or {}

    text = data.get("text", "").strip()
    language = data.get("language", "")
    voice = data.get("voice", "")
    date = data.get("date", "")

    try:

        rate = float(data.get("rate", 1))

    except (TypeError, ValueError):

        return jsonify({
            "error": "Invalid speaking speed"
        }), 400

    if not text or len(text) > 500:

        return jsonify({
            "error": "Text must contain 1 to 500 characters"
        }), 400

    if language not in VOICES or voice not in ["male", "female"]:

        return jsonify({
            "error": "Invalid language or voice"
        }), 400

    if not 0.5 <= rate <= 2:

        return jsonify({
            "error": "Invalid speaking speed"
        }), 400

    connection = get_db()

    connection.execute(
        """
        INSERT INTO speech_history
        (user_id, text, language, voice, rate, date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            session["user_id"],
            text,
            language,
            voice,
            rate,
            date
        )
    )

    connection.commit()
    connection.close()

    return jsonify({
        "status": "success",
        "message": "History saved"
    })


# =====================================================
# GET SPEECH HISTORY
# =====================================================

@app.route("/api/history", methods=["GET"])
@login_required
def get_history():

    connection = get_db()

    rows = connection.execute(
        """
        SELECT id, text, language, voice, rate, date
        FROM speech_history
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (session["user_id"],)
    ).fetchall()

    connection.close()

    return jsonify([
        dict(row) for row in rows
    ])


# =====================================================
# CLEAR SPEECH HISTORY
# =====================================================

@app.route("/api/history", methods=["DELETE"])
@login_required
def delete_history():

    connection = get_db()

    connection.execute(
        "DELETE FROM speech_history WHERE user_id = ?",
        (session["user_id"],)
    )

    connection.commit()
    connection.close()

    return jsonify({
        "status": "success",
        "message": "History cleared"
    })


# =====================================================
# TRANSLATION API
# =====================================================

@app.route("/api/translate", methods=["POST"])
def translate_api():

    data = request.get_json(silent=True) or {}

    text = data.get("text", "").strip()
    language = data.get("language", "en-US")

    if not text:

        return jsonify({
            "error": "Please enter some text"
        }), 400

    if len(text) > 500:

        return jsonify({
            "error": "Maximum 500 characters allowed"
        }), 400

    if language not in LANGUAGE_CODES:

        return jsonify({
            "error": "Language not supported"
        }), 400

    try:

        translated_text = translate_text(
            text,
            language
        )

        return jsonify({
            "status": "success",
            "original_text": text,
            "translated_text": translated_text
        })

    except Exception as error:

        app.logger.exception("Translation failed")

        return jsonify({
            "error": translation_error_message(error)
        }), 503


# =====================================================
# TEXT TO SPEECH GENERATION
# =====================================================

@app.route("/api/tts", methods=["POST"])
def generate_speech():

    data = request.get_json(silent=True) or {}

    text = data.get("text", "").strip()
    language = data.get("language", "en-US")
    voice_type = data.get("voice", "female")

    try:

        rate = float(data.get("rate", 1))

    except (TypeError, ValueError):

        return jsonify({
            "error": "Invalid speaking speed"
        }), 400

    if not text:

        return jsonify({
            "error": "Please enter some text"
        }), 400

    if len(text) > 500:

        return jsonify({
            "error": "Maximum 500 characters allowed"
        }), 400

    if language not in VOICES:

        return jsonify({
            "error": "Language not supported"
        }), 400

    if voice_type not in ["male", "female"]:

        return jsonify({
            "error": "Invalid voice selection"
        }), 400

    if not 0.5 <= rate <= 2:

        return jsonify({
            "error": "Speaking speed must be between 0.5 and 2"
        }), 400

    # Translate text
    try:

        translated_text = translate_text(
            text,
            language
        )

    except Exception as error:

        app.logger.exception(
            "Speech translation failed"
        )

        return jsonify({
            "error": translation_error_message(error)
        }), 503

    selected_voice = VOICES[language][voice_type]

    rate_percent = round((rate - 1) * 100)
    rate_string = f"{rate_percent:+d}%"

    # Generate audio
    try:

        async def create_audio():

            communicate = edge_tts.Communicate(
                translated_text,
                selected_voice,
                rate=rate_string
            )

            audio_data = bytearray()

            async for chunk in communicate.stream():

                if chunk["type"] == "audio":

                    audio_data.extend(chunk["data"])

            return bytes(audio_data)

        audio_data = asyncio.run(create_audio())

        if not audio_data:

            return jsonify({
                "error": "No audio was generated"
            }), 500

        return send_file(
            io.BytesIO(audio_data),
            mimetype="audio/mpeg",
            as_attachment=False,
            download_name="speech.mp3"
        )

    except Exception:

        app.logger.exception(
            "Speech generation failed"
        )

        return jsonify({
            "error": "Speech generation failed. Please try again."
        }), 500


# =====================================================
# RUN APPLICATION
# =====================================================

if __name__ == "__main__":

    app.run(
        debug=True,
        port=5000
    )