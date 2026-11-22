import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import google.generativeai as genai
import pygame
import pyttsx3
import speech_recognition as sr
from openai import OpenAI

# ---------------------------------------------------------------- configuration
WAKE_WORD = "molly"
STOP_PHRASES = ("that's all", "goodbye")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
MAX_HISTORY_MESSAGES = 20  # keep the last N messages (10 exchanges) as context

USE_OPENAI_TTS = True  # False = always use the local pyttsx3 voice
OPENAI_TTS_MODEL = "tts-1"
OPENAI_VOICE = "nova"  # try "alloy" for a more neutral voice
LOCAL_TTS_RATE = 190
LOCAL_TTS_VOICE_INDEX = 1  # 0 for male voice and 1 for female voice

MIN_ENERGY_THRESHOLD = 400  # floor for microphone sensitivity after calibration
LISTEN_TIMEOUT = 10  # seconds to wait for speech to start
PHRASE_TIME_LIMIT = 15  # max seconds for a single phrase

LOG_DIR = Path("logs")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


# ---------------------------------------------------------------------- logging
def log(text: str) -> None:
    """Append a timestamped line to today's chat log."""
    LOG_DIR.mkdir(exist_ok=True)
    now = datetime.now()
    path = LOG_DIR / f"chatlog-{now:%Y-%m-%d}.txt"
    with path.open("a", encoding="utf-8") as f:
        f.write(f"[{now:%H:%M:%S}] {text}\n")


# --------------------------------------------------------------- text to speech
class Speaker:
    """Speaks text aloud using OpenAI TTS, falling back to a local voice."""

    def __init__(self, use_openai: bool) -> None:
        self.use_openai = use_openai
        self._openai = OpenAI() if use_openai else None
        self._engine = None  # local engine is created only if needed
        if use_openai:
            pygame.mixer.init()

    def say(self, text: str) -> None:
        if not text.strip():
            return
        if self.use_openai:
            try:
                self._say_openai(text)
                return
            except Exception as exc:  # network, quota, audio device...
                print(f"[OpenAI TTS failed: {exc}. Using local voice.]")
        self._say_local(text)

    def _say_openai(self, text: str) -> None:
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            path = tmp.name
        try:
            with self._openai.audio.speech.with_streaming_response.create(
                model=OPENAI_TTS_MODEL, voice=OPENAI_VOICE, input=text
            ) as response:
                response.stream_to_file(path)
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.05)
        except KeyboardInterrupt:  # Ctrl+C skips the current sentence
            pygame.mixer.music.stop()
        finally:
            pygame.mixer.music.unload()
            os.remove(path)

    def _say_local(self, text: str) -> None:
        if self._engine is None:
            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", LOCAL_TTS_RATE)
            voices = self._engine.getProperty("voices")
            if len(voices) > LOCAL_TTS_VOICE_INDEX:
                self._engine.setProperty("voice", voices[LOCAL_TTS_VOICE_INDEX].id)
        self._engine.say(text)
        self._engine.runAndWait()


# ------------------------------------------------------------------- listening
def calibrate(rec: sr.Recognizer, mic: sr.Microphone) -> None:
    """Measure background noise once at startup."""
    rec.dynamic_energy_threshold = False
    with mic as source:
        rec.adjust_for_ambient_noise(source, duration=1)
    rec.energy_threshold = max(rec.energy_threshold, MIN_ENERGY_THRESHOLD)


def listen_once(rec: sr.Recognizer, mic: sr.Microphone) -> str | None:
    """Return what was heard (lowercase), or None if nothing usable was heard."""
    with mic as source:  # mic is closed again before Molly speaks
        try:
            audio = rec.listen(
                source, timeout=LISTEN_TIMEOUT, phrase_time_limit=PHRASE_TIME_LIMIT
            )
        except sr.WaitTimeoutError:
            return None
    try:
        return rec.recognize_google(audio).lower()
    except sr.UnknownValueError:  # speech was unintelligible
        return None
    except sr.RequestError as exc:
        print(f"[Speech recognition service unavailable: {exc}]")
        time.sleep(2)
        return None


# ------------------------------------------------------------------ AI response
def clean_markdown(text: str) -> str:
    """Remove markdown symbols that sound odd when read aloud."""
    return re.sub(r"[*`#]", "", text)


def stream_reply(model, history: list, speaker: Speaker) -> str:
    """Stream Gemini's answer, speaking each sentence as soon as it is complete.

    Speaking sentence by sentence means Molly starts talking after the first
    sentence instead of waiting for the whole answer.
    """
    parts: list[str] = []
    buffer = ""
    for chunk in model.generate_content(history, stream=True):
        try:
            piece = clean_markdown(chunk.text)
        except ValueError:  # chunk was empty or blocked by safety filters
            continue
        print(piece, end="", flush=True)
        parts.append(piece)
        buffer += piece
        *sentences, buffer = SENTENCE_END.split(buffer)
        for sentence in sentences:
            speaker.say(sentence)
    if buffer.strip():
        speaker.say(buffer)
    print("\n")
    return "".join(parts)


# ------------------------------------------------------------------------ main
def main() -> None:
    google_key = os.getenv("GOOGLE_API_KEY")
    if not google_key:
        sys.exit("Missing GOOGLE_API_KEY environment variable.")
    genai.configure(api_key=google_key)
    model = genai.GenerativeModel(GEMINI_MODEL)

    use_openai = USE_OPENAI_TTS and bool(os.getenv("OPENAI_API_KEY"))
    if USE_OPENAI_TTS and not use_openai:
        print("[OPENAI_API_KEY not set - using the local voice.]")
    speaker = Speaker(use_openai)

    rec = sr.Recognizer()
    mic = sr.Microphone()
    print("Calibrating microphone, please stay quiet for a moment...")
    calibrate(rec, mic)

    sleeping = True
    history: list[dict] = []
    print(f"Molly is ready. Say '{WAKE_WORD}' to wake me up. (Ctrl+C to quit)")

    try:
        while True:
            heard = listen_once(rec, mic)
            if not heard:
                continue
            print(f"Recognized: {heard}")

            if sleeping:
                if WAKE_WORD not in heard:
                    continue
                request = heard.split(WAKE_WORD, 1)[1].strip()
                sleeping = False
                history.clear()
                log("_" * 40)
                if len(request) < 5:  # just the wake word, no real question
                    log("AI: Hi, how can I help you?")
                    speaker.say("Hi, how can I help you?")
                    continue
            else:
                request = heard

            if any(phrase in request for phrase in STOP_PHRASES):
                log(f"You: {request}")
                log("AI: Goodbye.")
                print("Goodbye!")
                speaker.say("Goodbye!")
                sleeping = True
                continue

            if WAKE_WORD in request:
                request = request.split(WAKE_WORD, 1)[1].strip()
            if not request:
                continue

            log(f"You: {request}")
            print(f"You: {request}\nAI: ", end="")
            history.append({"role": "user", "parts": [request]})
            try:
                reply = stream_reply(model, history, speaker)
            except Exception as exc:
                history.pop()  # don't leave an unanswered question in the history
                print(f"\n[Gemini error: {exc}]")
                speaker.say("Sorry, I had trouble answering that.")
                continue

            history.append({"role": "model", "parts": [reply]})
            del history[:-MAX_HISTORY_MESSAGES]  # trim old context, keeps pairs
            log(f"AI: {reply}")
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
