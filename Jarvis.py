# =============================================================================
# JARVIS AI – FULL WEB (EEL) VERSION (ROBUST, EXTENDED > 500 LINES)
# -----------------------------------------------------------------------------
# What’s in this build:
#   • FIXED: eel.start() now uses a stable signature (no unsupported 'callback').
#   • FIXED: runs on port 8080 by default to avoid WinError 10048 conflicts.
#   • ADDED: Mic mute/unmute toggle (frontend button calls eel.toggle_mic).
#   • ADDED: Voice-to-Voice mode (frontend button calls eel.toggle_voice_mode).
#   • KEEPS: Text-to-voice (pyttsx3) intact.
#   • KEEPS: WhatsApp automation (no extra TABs): open, search contact, open chat,
#            and send message reliably (uses Ctrl+F search and Enter).
#   • KEEPS: YouTube, Wikipedia, RSS (TOI), Gemini, website openers.
#   • KEEPS: eel.DisplayMessage and eel.receiverText (frontend provides both) to
#            avoid "invalid EEL message" warnings while preserving compatibility.
#
# Important operational notes:
#   • For WhatsApp automation, keep Windows display scaling at 100% for the
#     most accurate pyautogui clicks.
#   • Avoid touching the mouse while Jarvis is clicking/typing for WhatsApp.
#   • If your WhatsApp UI looks different, adjust MESSAGE_CLICK_Y_RATIO below.
#   • If you don't have a startup sound file, it's ok—Jarvis won't crash.
#
# Expected project layout:
#   New_gen/
#     Jarvis.py                <-- this file
#     frontend/
#       index.html
#       script.js
#       style.css
#       assests/audio/audiostart_sound.wav   (optional)
#     jarvis.db                (optional; used for contacts if you wire it)
#
# Dependencies (install as needed):
#   pip install eel feedparser pygame pyttsx3 SpeechRecognition wikipedia pywhatkit \
#               google-generativeai python-dotenv pyautogui pyperclip pvporcupine pyaudio
#
# Run:
#   python Jarvis.py
#
# =============================================================================

import os
import re
import time
import json
import math
import uuid
import queue
import random
import string
import ctypes
import getpass
import logging
import sqlite3
import webbrowser
import subprocess
from dataclasses import dataclass
from typing import Optional, Tuple, List

# NEW: threading for voice-to-voice loop
import threading

# External libraries
import pyautogui
import pyperclip
import pywhatkit as kit
import wikipedia
import pygame
import pyttsx3
import speech_recognition as sr
import eel
import feedparser
from dotenv import load_dotenv
import google.generativeai as genai
from backend.config import ASSISTANT_NAME

# =============================================================================
# CONFIG & CONSTANTS
# =============================================================================

# Your Times of India RSS
RSS_URL = "https://timesofindia.indiatimes.com/rssfeeds/-2128838597.cms"

# WhatsApp Desktop paths
USER_NAME = os.environ.get("USERNAME") or getpass.getuser()
WHATSAPP_EXE_DIRECT = rf"C:\\Users\\{USER_NAME}\\AppData\\Local\\WhatsApp\\WhatsApp.exe"
WHATSAPP_STORE_AUMID = r"5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"

# Frontend directory
FRONTEND_DIR = "frontend"

# Optional startup sound (won't crash if missing)
STARTUP_AUDIO = os.path.join(FRONTEND_DIR, "assests", "audio", "audiostart_sound.wav")

# Where to click to ensure focus in WhatsApp message box
# (screenY = screen_height * MESSAGE_CLICK_Y_RATIO)
MESSAGE_CLICK_Y_RATIO = 0.92

# Logging
LOG_FILE = "jarvis.log"
logging.basicConfig(
    filename=LOG_FILE,
    filemode="a",
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# =============================================================================
# ENV / GEMINI
# =============================================================================

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")

if API_KEY:
    try:
        genai.configure(api_key=API_KEY)
        GEMINI_MODEL = genai.GenerativeModel(model_name="gemini-1.5-flash", api_version="v1")  # ✅ New API works here
        logging.info("Gemini model initialized successfully.")
    except Exception as e:
        logging.exception(f"Gemini configuration failed: {e}")
        GEMINI_MODEL = None
else:
    GEMINI_MODEL = None


def ask_gemini(prompt: str) -> str:
    """Ask Gemini and return text response."""
    if not GEMINI_MODEL:
        return "Gemini API key not set or configuration failed."
    if response == 0:
        speak("Gemini did not return a valid response.")
        return "No response from Gemini."
    elif response != 0:
        return response
    
    try:
        response = GEMINI_MODEL.generate_content(prompt)
        if hasattr(response, "text"):
            return response.text.strip()
        elif hasattr(response, "candidates"):
            return response.candidates[0].content.parts[0].text
        else:
            return "I couldn't generate a response."
    except Exception as e:
        logging.exception("Gemini call failed.")
        return f"Error talking to Gemini: {str(e)}"
    

# =============================================================================
# SQLITE (OPTIONAL)
# =============================================================================

DB_PATH = "jarvis.db"
try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
except Exception:
    logging.exception("SQLite connection failed.")
    conn, cursor = None, None

# =============================================================================
# FRONTEND SAFETY EMITTERS
# =============================================================================

def _safe_frontend_emit(fn_name: str, *args):
    """Call eel.<fn_name>(*args) but swallow exceptions if UI not ready."""
    try:
        fn = getattr(eel, fn_name, None)
        if fn:
            fn(*args)
    except Exception:
        pass

# =============================================================================
# SMALL UTILS
# =============================================================================

def _sleep_for_ui(seconds: float):
    """Small sleep helper with safety clamp."""
    time.sleep(max(0.0, seconds))

def _clip_set(text: str) -> bool:
    """Try to copy text to clipboard; return True if success."""
    try:
        pyperclip.copy(text)
        return True
    except Exception:
        logging.warning("Clipboard copy failed; falling back to typewrite.")
        return False

def _paste_clip():
    try:
        pyautogui.hotkey("ctrl", "v")
    except Exception:
        pass

def _clear_search_field():
    """Clear WhatsApp search box after Ctrl+F focus."""
    try:
        pyautogui.press("esc")
        _sleep_for_ui(0.15)
        pyautogui.hotkey("ctrl", "a")
        _sleep_for_ui(0.05)
        pyautogui.press("backspace")
        _sleep_for_ui(0.05)
    except Exception:
        pass

def _normalize_query(q: Optional[str]) -> str:
    """Normalize spacing and smart quotes for parsing."""
    if not q:
        return ""
    q = q.replace("“", '"').replace("”", '"').replace("’", "'")
    q = re.sub(r"\s+", " ", q).strip()
    return q

# =============================================================================
# GLOBAL TOGGLES (MIC + VOICE MODE)
# =============================================================================

MIC_MUTED = False
VOICE_AUTOSTART = (os.getenv("VOICE_AUTOSTART", "false").strip().lower() == "true")

_voice_loop_running = False
_voice_thread: Optional[threading.Thread] = None

# =============================================================================
# SPEAK (TTS)
# =============================================================================

def speak(text: str):
    """Speak and also forward to frontend (single handler only)."""
    text = str(text)
    print(f"Jarvis: {text}")
    logging.info(f"SPEAK: {text}")
    
    # ✅ Send message only once to frontend
    _safe_frontend_emit("DisplayMessage", text)

    try:
        try:
            engine = pyttsx3.init('sapi5')
        except Exception:
            engine = pyttsx3.init()
        try:
            voices = engine.getProperty('voices')
            if voices and len(voices) > 1:
                engine.setProperty('voice', voices[1].id)
            engine.setProperty('rate', 174)
        except Exception:
            pass
        engine.say(text)
        engine.runAndWait()
    except Exception:
        logging.warning("TTS failed (ignored).")


# =============================================================================
# VOICE INPUT (STT)
# =============================================================================

def takecommand() -> Optional[str]:
    """Listen from microphone unless mic is muted; return recognized text or None."""
    if MIC_MUTED:
        _safe_frontend_emit("DisplayMessage", "🎙️ Mic is muted.")
        return None
    r = sr.Recognizer()
    try:
        with sr.Microphone() as source:
            _safe_frontend_emit("DisplayMessage", "🎤 I'm listening...")
            r.pause_threshold = 1
            try:
                r.adjust_for_ambient_noise(source)
            except Exception:
                pass
            try:
                audio = r.listen(source, timeout=10, phrase_time_limit=8)
            except Exception as e:
                _safe_frontend_emit("DisplayMessage", f"🎙️ Mic error: {e}")
                return None
        _safe_frontend_emit("DisplayMessage", "🧠 Recognizing...")
        query = r.recognize_google(audio, language='en-US')
        _safe_frontend_emit("DisplayMessage", f"🗣 {query}")
        return query.lower()
    except Exception:
        _safe_frontend_emit("DisplayMessage", "Sorry, I didn't catch that.")
        return None

# =============================================================================
# GEMINI LLM
# =============================================================================

def ask_gemini(prompt: str) -> str:
    if not GEMINI_MODEL:
        return "Gemini API key not set."
    try:
        response = GEMINI_MODEL.generate_content(prompt)
        if response and hasattr(response, "text") and response.text:
            return response.text.strip()
        return "I couldn't generate a response."
    except Exception as e:
        logging.exception("Gemini call failed.")
        return f"Error talking to Gemini: {str(e)}"

# =============================================================================
# STARTUP SOUND
# =============================================================================

def play_assistant_sound(announce: bool = True):
    """Play optional startup sound; never crash if file missing."""
    try:
        pygame.mixer.init()
        if os.path.exists(STARTUP_AUDIO):
            pygame.mixer.music.load(STARTUP_AUDIO)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                _sleep_for_ui(0.05)
        else:
            print(f"Startup sound file missing: {STARTUP_AUDIO}")
    except pygame.error:
        speak("Can't play startup sound")

    if announce:
        speak("Initializing Jarvis version 2")
        speak("Initialized Jarvis version 2 successfully.")
        speak("You can now ask me questions or give commands.")

# =============================================================================
# OPEN WEBSITES
# =============================================================================

WEBSITE_ALIASES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://twitter.com",
    "instagram": "https://www.instagram.com",
    "linkedin": "https://www.linkedin.com",
    "whatsapp": "https://web.whatsapp.com",
    "github": "https://github.com",
    "stackoverflow": "https://stackoverflow.com",
    "wikipedia": "https://www.wikipedia.org",
    "amazon": "https://www.amazon.com",
    "flipkart": "https://www.flipkart.com",
    "reddit": "https://www.reddit.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "chatgpt": "https://chat.openai.com",
}

def open_website_in_chrome(name: str):
    site = (name or "").lower().strip()
    logging.info(f"Open website request: {site}")
    if site in WEBSITE_ALIASES:
        url = WEBSITE_ALIASES[site]
        try:
            webbrowser.open(url)
            speak(f"Opening {site}")
        except Exception:
            speak("Couldn't open browser.")
    else:
        speak(f"Website '{name}' not found.")

def openCommand(query: str):
    target = query.replace(ASSISTANT_NAME, "").replace("open", "").strip()
    if not target:
        speak("Please tell me what to open.")
        return
    open_website_in_chrome(target)

# =============================================================================
# WIKIPEDIA
# =============================================================================

def search_wikipedia(topic: str):
    try:
        topic = (topic or "").strip()
        if not topic:
            speak("Please tell me what to search on Wikipedia.")
            return
        speak(f"Searching Wikipedia for {topic}")
        summary = wikipedia.summary(topic, sentences=3)
        speak(summary)
    except wikipedia.DisambiguationError:
        speak("The topic is too broad. Please be more specific.")
    except wikipedia.PageError:
        speak("No results found on Wikipedia.")
    except Exception:
        speak("An error occurred while searching Wikipedia.")

# =============================================================================
# YOUTUBE
# =============================================================================

def PlayYoutube(query: str):
    search_term = query.replace("on youtube", "").replace("youtube", "").strip()
    if not search_term:
        speak("Tell me what to play on YouTube.")
        return
    speak("Playing " + search_term + " on YouTube")
    try:
        kit.playonyt(search_term)
    except Exception:
        speak("I couldn't open YouTube right now.")

# =============================================================================
# NEWS (TOI RSS)
# =============================================================================

def get_news():
    speak("Fetching the latest news headlines...")
    try:
        feed = feedparser.parse(RSS_URL)
        if hasattr(feed, 'entries') and feed.entries:
            for entry in feed.entries[:5]:
                title = entry.get('title', 'No title')
                speak(title)
        else:
            speak("Sorry, I couldn't fetch the news right now.")
    except Exception:
        speak("News service is temporarily unavailable.")

# =============================================================================
# WHATSAPP AUTOMATION (NO EXTRA TABS)
# =============================================================================

def parse_message_command(query: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parses 'message to <name> "<message>"'
    Returns: (name, message) or (None, None) if not matched.
    """
    q = (query or "").strip()

    # 1) Proper quoted form
    m = re.match(r'(?i)message\s+to\s+([^"]+?)\s+"([^"]+)"\s*$', q)
    if m:
        name = m.group(1).strip()
        msg = m.group(2).strip()
        return name, msg

    # 2) Minimal fallback: "message to Name hi there"
    if "message to" in q.lower():
        after = re.split(r'(?i)message\s+to', q, maxsplit=1)[1].strip()
        if not after:
            return None, None
        parts = after.split()
        if len(parts) >= 2:
            name = parts[0].strip()
            msg = " ".join(parts[1:]).strip()
            return name, msg

    return None, None

def _ensure_whatsapp_running_and_front():
    """
    Open WhatsApp (classic EXE or Store AUMID), bring it to foreground,
    and wait enough time for GUI to be ready.
    """
    try:
        if os.path.exists(WHATSAPP_EXE_DIRECT):
            speak("Opening WhatsApp...")
            os.startfile(WHATSAPP_EXE_DIRECT)
        else:
            speak("Opening WhatsApp (Store version)...")
            subprocess.run(
                f'explorer.exe shell:AppsFolder\\{WHATSAPP_STORE_AUMID}',
                shell=True
            )
    except Exception:
        logging.exception("Failed to open WhatsApp.")
        speak("WhatsApp is not installed on this system.")
        return False

    _sleep_for_ui(6.0)  # give UI time to launch

    # Light attempt to Alt+Tab onto it
    try:
        for _ in range(2):
            pyautogui.keyDown("alt")
            pyautogui.press("tab")
            _sleep_for_ui(0.2)
            pyautogui.keyUp("alt")
            _sleep_for_ui(0.2)
    except Exception:
        pass

    return True

def _search_contact_in_whatsapp(contact_name: str) -> bool:
    """
    Use Ctrl+F to focus search, type the contact, down-arrow to highlight,
    press Enter to open chat.
    """
    try:
        pyautogui.hotkey("ctrl", "f")
        _sleep_for_ui(0.5)

        _clear_search_field()

        if _clip_set(contact_name):
            _paste_clip()
        else:
            pyautogui.typewrite(contact_name, interval=0.02)
        _sleep_for_ui(1.2)

        pyautogui.press("down")
        _sleep_for_ui(0.35)

        pyautogui.press("enter")
        _sleep_for_ui(1.0)

        return True
    except Exception:
        logging.exception("Search contact in WhatsApp failed.")
        return False

def _focus_message_box_by_click():
    """
    Click the bottom area where the input box usually is
    (uses MESSAGE_CLICK_Y_RATIO for Y coordinate).
    """
    try:
        screen_w, screen_h = pyautogui.size()
        x = screen_w // 2
        y = int(screen_h * MESSAGE_CLICK_Y_RATIO)
        orig_x, orig_y = pyautogui.position()
        pyautogui.click(x, y)
        _sleep_for_ui(0.15)
        try:
            pyautogui.moveTo(orig_x, orig_y, duration=0.05)
        except Exception:
            pass
    except Exception:
        pass

def _send_message_in_active_chat(message: str) -> bool:
    """Focus the message box, paste or type, and press Enter to send."""
    try:
        if not message:
            speak("No message provided.")
            return False

        _focus_message_box_by_click()

        if _clip_set(message):
            _paste_clip()
        else:
            pyautogui.typewrite(message, interval=0.01)

        _sleep_for_ui(0.1)
        pyautogui.press("enter")
        _sleep_for_ui(0.15)
        return True
    except Exception:
        logging.exception("Sending message failed.")
        return False

def open_whatsapp_desktop(contact_name: str, message: str):
    """
    Main WhatsApp flow: open WA, search contact, open chat, send message.
    """
    contact_name = (contact_name or "").strip()
    message = (message or "").strip()

    if not contact_name:
        speak("Whom should I contact?")
        return
    if not message:
        speak("What message should I send?")
        return

    if not _ensure_whatsapp_running_and_front():
        return

    ok = _search_contact_in_whatsapp(contact_name)
    if not ok:
        speak("I had trouble searching for the contact.")
        return

    _sleep_for_ui(0.5)

    sent = _send_message_in_active_chat(message)
    if sent:
        speak(f"Message sent to {contact_name}")
        return

    # Fallback try once again
    speak("Trying again...")
    try:
        pyautogui.hotkey("ctrl", "f")
        _sleep_for_ui(0.25)
        _clear_search_field()
        _sleep_for_ui(0.15)
        if _clip_set(contact_name):
            _paste_clip()
        else:
            pyautogui.typewrite(contact_name, interval=0.02)
        _sleep_for_ui(1.0)
        pyautogui.press("down")
        _sleep_for_ui(0.25)
        pyautogui.press("enter")
        _sleep_for_ui(0.6)
        sent2 = _send_message_in_active_chat(message)
        if sent2:
            speak(f"Message sent to {contact_name}")
            return
    except Exception:
        logging.exception("Fallback reselection failed.")

    speak("Contact not found or chat could not be opened.")

# =============================================================================
# VOICE-TO-VOICE MODE (toggle)
# =============================================================================

def _voice_loop():
    """Continuous listen/respond loop for voice mode."""
    global _voice_loop_running
    r = sr.Recognizer()
    _sleep_for_ui(0.3)
    speak("Voice mode is active. Say something.")

    while _voice_loop_running:
        try:
            if MIC_MUTED:
                _safe_frontend_emit("DisplayMessage", "🎙️ Mic is muted (voice mode).")
                _sleep_for_ui(0.5)
                continue

            with sr.Microphone() as source:
                _safe_frontend_emit("DisplayMessage", "🎤 (voice mode) listening…")
                r.pause_threshold = 1
                try:
                    r.adjust_for_ambient_noise(source, duration=0.4)
                except Exception:
                    pass
                try:
                    audio = r.listen(source, timeout=10, phrase_time_limit=10)
                except Exception as e:
                    _safe_frontend_emit("DisplayMessage", f"🎙️ Mic timeout: {e}")
                    continue
            _safe_frontend_emit("DisplayMessage", "🧠 (voice mode) recognizing…")
            try:
                query = r.recognize_google(audio, language='en-US')
            except Exception as e:
                _safe_frontend_emit("DisplayMessage", f"❓ Couldn't understand ({e})")
                continue

            if not query:
                continue

            lower_q = query.lower().strip()
            _safe_frontend_emit("DisplayMessage", f"🗣 (voice mode) {query}")

            if lower_q in ("voice mode off", "stop voice mode", "disable voice mode"):
                speak("Stopping voice mode.")
                stop_voice_mode()
                break
            if lower_q in ("voice mode on", "start voice mode", "enable voice mode"):
                speak("Voice mode is already on.")
                continue

            try:
                handle_query(lower_q)
            except Exception:
                logging.exception("Error while handling voice-mode query.")
                speak("I had an issue processing that.")

        except Exception:
            logging.exception("Voice loop error.")
            _sleep_for_ui(0.5)

@eel.expose
def start_voice_mode():
    """Start the background voice loop if not already running."""
    global _voice_loop_running, _voice_thread
    if _voice_loop_running:
        speak("Voice mode is already running.")
        return "already_running"
    _voice_loop_running = True
    _voice_thread = threading.Thread(target=_voice_loop, daemon=True)
    _voice_thread.start()
    return "started"

@eel.expose
def stop_voice_mode():
    """Stop the background voice loop if running."""
    global _voice_loop_running, _voice_thread
    if not _voice_loop_running:
        return "not_running"
    _voice_loop_running = False
    return "stopping"

# Simple wrapper to match a single frontend toggle call
@eel.expose
def toggle_voice_mode(enabled: bool):
    if enabled:
        start_voice_mode()
        speak("Voice-to-voice mode activated.")
    else:
        stop_voice_mode()
        speak("Voice-to-voice mode deactivated.")

# =============================================================================
# MIC MUTE / UNMUTE (toggle)
# =============================================================================

@eel.expose
def toggle_mic(muted: bool):
    """Set mic mute state (True/False) and speak current state."""
    global MIC_MUTED
    MIC_MUTED = bool(muted)
    speak("Mic muted" if MIC_MUTED else "Mic unmuted")
    return MIC_MUTED

# =============================================================================
# COMMAND ROUTER (EEL-EXPOSED)
# =============================================================================

@eel.expose
def handle_query(query: Optional[str] = None):
    """Route text commands to specific handlers or Gemini fallback."""
    if not query:
        return

    original = _normalize_query(query)
    lower_q = original.lower()
    logging.info(f"HANDLE QUERY: {original}")

    # Voice mode controls from text
    if lower_q.strip() in ("voice mode on", "start voice mode", "enable voice mode"):
        start_voice_mode()
        return
    if lower_q.strip() in ("voice mode off", "stop voice mode", "disable voice mode"):
        stop_voice_mode()
        speak("Voice mode disabled.")
        return

    # WhatsApp: "message to Name "hello""
    if "message to" in lower_q:
        name, msg = parse_message_command(original)
        if not name or not msg:
            speak("Sorry, I couldn’t understand the contact or message.")
            return
        open_whatsapp_desktop(name, msg)
        return

    # Open WhatsApp only
    if lower_q.strip() in ("open whatsapp", "open whats app", "launch whatsapp", "start whatsapp"):
        if not _ensure_whatsapp_running_and_front():
            return
        speak("WhatsApp is ready.")
        return

    # Open website/app
    if lower_q.startswith("open "):
        openCommand(lower_q)
        return

    # YouTube
    if "youtube" in lower_q:
        PlayYoutube(lower_q)
        return

    # Wikipedia
    if "wikipedia" in lower_q:
        topic = re.sub(r"(?i)wikipedia", "", original).strip()
        search_wikipedia(topic)
        return

    # News
    if "news" in lower_q or "headlines" in lower_q:
        get_news()
        return

    # Default → Gemini
    answer = ask_gemini(original)
    speak(answer)

# =============================================================================
# APP START (EEL)
# =============================================================================

def _verify_frontend():
    """Best-effort checks for frontend presence; logs warnings if missing."""
    index_html = os.path.join(FRONTEND_DIR, "index.html")
    if not os.path.isdir(FRONTEND_DIR):
        logging.warning("Frontend directory not found. Eel may fail to load.")
    if not os.path.exists(index_html):
        logging.warning("frontend/index.html not found. Eel may fail to load.")

def start_app():
    """Initialize audio, verify frontend, and start Eel UI on a safe port."""
    play_assistant_sound(announce=True)
    _verify_frontend()

    # Initialize Eel and start on a port unlikely to be occupied
    eel.init(FRONTEND_DIR)

    # NOTE: Some eel versions don't support 'callback', so we avoid it.
    # Also, WinError 10048 happens if port in use; we choose 8080 by default.
    try:
        eel.start("index.html", size=(980, 760), block=True, port=8080)
    except OSError as e:
        # If port 8080 is also in use, try a random high port as fallback
        logging.exception("Eel port 8080 failed, trying fallback port.")
        fallback_port = random.randint(15000, 25000)
        try:
            eel.start("index.html", size=(980, 760), block=True, port=fallback_port)
        except Exception:
            logging.exception("Eel start failed on fallback port.")
            speak("Eel failed to start on all ports. Please close other instances.")
    except Exception:
        logging.exception("Eel start failed")
        speak("Eel failed to start. Please check logs.")

# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    _sleep_for_ui(0.25)
    start_app()

# =============================================================================
# END OF FILE
# =============================================================================
