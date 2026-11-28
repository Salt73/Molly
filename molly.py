"""Molly the AI Voice Assistant.

Run `python molly.py` for voice mode (wake word "Molly"),
or `python molly.py --text` to chat with Molly using the keyboard.
"""
import argparse
import os
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import pygame
import pyttsx3
import speech_recognition as sr
from google import genai
from google.genai import types
from openai import OpenAI

try:  # optional: load API keys from a local .env file
    from dotenv import load_dotenv
except ImportError:  # python-dotenv not installed - rely on real env vars
    load_dotenv = None

# ---------------------------------------------------------------- configuration
WAKE_WORD = "molly"
STOP_PHRASES = ("that's all", "goodbye")

GEMINI_MODEL_DEFAULT = "gemini-3.8-flash"  # override with the GEMINI_MODEL env var
GEMINI_MODEL_FALLBACKS = ("gemini-3.7-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite")
MAX_HISTORY_MESSAGES = 20  # keep the last N messages (10 exchanges) as context

MOLLY_PERSONA = (
    "You are Molly, a cheerful, warm and witty AI voice assistant made by "
    "Mohammed Sultan. You love chatting, helping and exploring ideas with people. "
    "Your answers are read aloud, so keep them short and conversational "
    "(usually one to three sentences unless the user asks for more detail), "
    "speak naturally like a friendly companion, and avoid markdown, bullet "
    "lists, code blocks, tables and emojis unless the user explicitly asks "
    "for them. If you don't know something, say so honestly and kindly."
)

USE_OPENAI_TTS = True  # False = always use the local pyttsx3 voice
OPENAI_TTS_MODEL = "tts-1"
OPENAI_VOICE = "nova"  # try "alloy" for a more neutral voice
LOCAL_TTS_RATE = 190
LOCAL_TTS_VOICE_INDEX = 1  # 0 for male voice and 1 for female voice

MIN_ENERGY_THRESHOLD = 150  # gentle floor for microphone sensitivity after calibration
LISTEN_TIMEOUT = 8  # seconds to wait for speech to start
PHRASE_TIME_LIMIT = 20  # max seconds for a single phrase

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
        """Speak locally without hanging on repeated calls (fixes Windows SAPI5 pyttsx3 deadlock)."""
        if sys.platform == "win32":
            try:
                import win32com.client  # installed alongside pyttsx3 on Windows
                voice = win32com.client.Dispatch("SAPI.SpVoice")
                voices = voice.GetVoices()
                if voices.Count > LOCAL_TTS_VOICE_INDEX:
                    voice.Voice = voices.Item(LOCAL_TTS_VOICE_INDEX)
                # Map WPM (~190) to SAPI rate scale (-10..10, where 0 is ~175 WPM)
                voice.Rate = max(-10, min(10, int((LOCAL_TTS_RATE - 175) / 15)))
                voice.Speak(text)
                return
            except Exception:
                pass  # fall through to fresh pyttsx3 engine

        engine = None
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", LOCAL_TTS_RATE)
            voices = engine.getProperty("voices") or []
            if len(voices) > LOCAL_TTS_VOICE_INDEX:
                engine.setProperty("voice", voices[LOCAL_TTS_VOICE_INDEX].id)
            engine.say(text)
            engine.runAndWait()
        except Exception as exc:
            print(f"[Local TTS error: {exc}]")
        finally:
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass


# ------------------------------------------------------------------- listening
def calibrate(rec: sr.Recognizer, mic: sr.Microphone) -> None:
    """Measure background noise once at startup and adapt smoothly to any mic."""
    rec.dynamic_energy_threshold = True
    rec.pause_threshold = 1.0
    with mic as source:
        rec.adjust_for_ambient_noise(source, duration=1)
    rec.energy_threshold = max(rec.energy_threshold, MIN_ENERGY_THRESHOLD)


def listen_once(rec: sr.Recognizer, mic: sr.Microphone) -> str | None:
    """Return what was heard (lowercase), or None if nothing usable was heard."""
    try:
        with mic as source:  # mic is closed again before Molly speaks
            audio = rec.listen(
                source, timeout=LISTEN_TIMEOUT, phrase_time_limit=PHRASE_TIME_LIMIT
            )
    except sr.WaitTimeoutError:
        return None
    except OSError as exc:
        print(f"[Microphone error: {exc}]")
        time.sleep(1)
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
class MollyBrain:
    """A Gemini chat session (google-genai SDK) with Molly's personality and model fallback."""

    def __init__(self, client: genai.Client, model: str) -> None:
        self.client = client
        self.model = model
        self._candidates = list(dict.fromkeys([model, GEMINI_MODEL_DEFAULT, *GEMINI_MODEL_FALLBACKS]))
        self.config = types.GenerateContentConfig(system_instruction=MOLLY_PERSONA)
        self.chat = None
        self.reset()

    def reset(self, history: list | None = None) -> None:
        """Start a fresh conversation (optionally seeded with earlier turns)."""
        self.chat = self.client.chats.create(
            model=self.model, config=self.config, history=history or []
        )

    def stream(self, message: str):
        """Yield the reply text chunk by chunk, falling back if a model ID is unavailable."""
        try:
            for chunk in self.chat.send_message_stream(message):
                if chunk.text:  # None for empty or blocked chunks
                    yield chunk.text
            return
        except Exception as exc:
            err = str(exc).lower()
            is_model_error = any(
                token in err
                for token in (
                    "404",
                    "503",
                    "not found",
                    "not_found",
                    "deprecated",
                    "unsupported",
                    "unavailable",
                    "overloaded",
                    "high demand",
                )
            )
            if not is_model_error:
                raise
            # Preserve prior turns and switch to the next available Gemini Flash model
            prior = self.chat.get_history(curated=True) if self.chat else []
            for fallback in self._candidates:
                if fallback == self.model:
                    continue
                try:
                    print(f"\n[Model '{self.model}' unavailable — switching to '{fallback}']")
                    self.model = fallback
                    self.reset(prior)
                    for chunk in self.chat.send_message_stream(message):
                        if chunk.text:
                            yield chunk.text
                    return
                except Exception:
                    continue
            raise

    def trim_history(self) -> None:
        """Keep only the last MAX_HISTORY_MESSAGES turns as context."""
        history = self.chat.get_history(curated=True)
        if len(history) <= MAX_HISTORY_MESSAGES:
            return
        history = history[-MAX_HISTORY_MESSAGES:]
        while history and history[0].role != "user":  # must start with the user
            history = history[1:]
        self.reset(history)


def clean_markdown(text: str) -> str:
    """Remove markdown symbols that sound odd when read aloud."""
    return re.sub(r"[*`#]", "", text)


def stream_reply(brain: MollyBrain, request: str, speaker: Speaker) -> str:
    """Stream Gemini's answer, speaking each sentence as soon as it is complete.

    Speaking sentence by sentence means Molly starts talking after the first
    sentence instead of waiting for the whole answer.
    """
    parts: list[str] = []
    buffer = ""
    for text in brain.stream(request):
        piece = clean_markdown(text)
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


def answer(brain: MollyBrain, request: str, speaker: Speaker) -> None:
    """Send one request to Gemini, print/speak the reply and log both sides."""
    log(f"You: {request}")
    print("AI: ", end="", flush=True)
    try:
        reply = stream_reply(brain, request, speaker)
    except Exception as exc:  # failed turns are not added to the chat history
        print(f"\n[Gemini error: {exc}]")
        speaker.say("Sorry, I had trouble answering that.")
        return
    brain.trim_history()
    log(f"AI: {reply}")


# ----------------------------------------------------------------------- modes
def run_voice_mode(brain: MollyBrain, speaker: Speaker) -> None:
    rec = sr.Recognizer()
    mic = sr.Microphone()
    print("Calibrating microphone, please stay quiet for a moment...")
    calibrate(rec, mic)

    sleeping = True
    print(f"Molly is ready. Say '{WAKE_WORD}' to wake me up. (Ctrl+C to quit)")

    while True:
        print("[Listening...]" if not sleeping else f"[Sleeping — say '{WAKE_WORD}']", end="\r", flush=True)
        heard = listen_once(rec, mic)
        if not heard:
            continue
        print(" " * 40, end="\r")
        print(f"Recognized: {heard}")

        if sleeping:
            if WAKE_WORD not in heard:
                continue
            request = heard.split(WAKE_WORD, 1)[1].strip()
            sleeping = False
            brain.reset()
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

        print(f"You: {request}")
        answer(brain, request, speaker)


def run_text_mode(brain: MollyBrain, speaker: Speaker) -> None:
    print("Molly is ready to chat! Type your message and press Enter.")
    print("Type 'goodbye' or 'that's all' to quit. (Ctrl+C also works)\n")
    log("_" * 40)
    while True:
        try:
            request = input("You: ").strip()
        except EOFError:
            break
        if not request:
            continue
        if any(phrase in request.lower() for phrase in STOP_PHRASES):
            log(f"You: {request}")
            log("AI: Goodbye.")
            print("AI: Goodbye!")
            speaker.say("Goodbye!")
            break
        answer(brain, request, speaker)


# ------------------------------------------------------------------------ main
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Molly the AI Voice Assistant")
    parser.add_argument(
        "--text",
        action="store_true",
        help="chat with Molly by typing instead of speaking (she still talks back)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if load_dotenv is not None:
        load_dotenv()

    google_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not google_key:
        sys.exit("Missing GOOGLE_API_KEY (or GEMINI_API_KEY) - set it or add it to .env.")
    model = os.getenv("GEMINI_MODEL", GEMINI_MODEL_DEFAULT)
    brain = MollyBrain(genai.Client(api_key=google_key), model)

    use_openai = USE_OPENAI_TTS and bool(os.getenv("OPENAI_API_KEY"))
    if USE_OPENAI_TTS and not use_openai:
        print("[OPENAI_API_KEY not set - using the local voice.]")
    speaker = Speaker(use_openai)

    try:
        if args.text:
            run_text_mode(brain, speaker)
        else:
            run_voice_mode(brain, speaker)
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
