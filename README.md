<!-- 🎙️ Molly the AI Assistant 🎙️ -->

<p align="center"></p>
<h1 align="center">🤖 Molly the AI Voice Assistant</h1>
<p align="center">
  <i>“Hello, I’m Molly — the smart voice assistant powered by Google Gemini and OpenAI!”</i><br>
  <b>Your voice-enabled AI buddy for chatting, helping, and exploring ideas with sound and text.</b>
</p>
<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-green.svg" alt="Python">
  <img src="https://img.shields.io/badge/Google-GenAI_SDK-blue.svg" alt="Google GenAI">
  <img src="https://img.shields.io/badge/SpeechRecognition-robust.svg" alt="SpeechRecognition">
  <img src="https://img.shields.io/badge/PyGame-Audio-orange.svg" alt="PyGame">
</p>

---

## 🤖 Meet Molly — Your Voice-Powered AI Companion

Molly is an intelligent AI assistant that listens to you and talks back, built on Google’s modern **`google-genai`** SDK (`gemini-3.8-flash` by default, with automatic fallback to `gemini-flash-latest`) with OpenAI-powered text-to-speech and automatic local fallback.  
Mainly activated by voice through the wake phrase **“Molly”**, she also supports full keyboard chat via `--text`!

- 🎙️ **Voice Activation:** Just say “Hello Molly” to wake her up and start talking naturally.  
- 💬 **Chat & Voice:** Speak into your mic (`python molly.py`) or type your requests (`python molly.py --text`) and get cheerful, conversational AI responses.  
- 🔊 **Natural TTS:** Molly speaks responses aloud sentence-by-sentence using OpenAI TTS (`nova`) or local `pyttsx3` synthesis for zero-wait dialogue.  
- 📝 **Conversation Logs:** All interactions are saved with timestamps in daily `logs/chatlog-YYYY-MM-DD.txt` files for review.  
- 🎛️ **Robust and Responsive:** Designed with ambient noise calibration, `.env` key loading, and graceful error handling.

---

## ⚡ Features

- **Wake word detection:** Molly listens actively in the background and wakes up when called by name.  
- **Cheerful Molly persona:** Built-in system prompt keeps replies warm, natural, and concise when spoken aloud.  
- **Streaming AI replies:** Responses stream sentence-by-sentence so Molly starts speaking right away.  
- **Dual input modes:** Voice mode by default, or `--text` keyboard chat mode when you’re in a quiet room.  
- **Configurable TTS:** Uses cloud OpenAI audio when `OPENAI_API_KEY` is set, or seamlessly falls back to offline `pyttsx3`.  
- **Daily logging:** Timestamps and conversation history saved to `logs/` automatically.

---

## 🛠️ Molly’s Toolkit - Installation Guide

<em>"Get Molly ready to chat with you in no time!"</em>

**Step 1:** Install Python 3.10 or higher.

**Step 2:** Clone or download this project and navigate to the folder:
```bash
git clone https://github.com/Salt73/Molly.git
cd Molly
```

**Step 3:** (Recommended) Create and activate a virtual environment:

- On Windows:
  ```bash
  python -m venv venv
  .\venv\Scripts\activate
  ```
- On Mac/Linux:
  ```bash
  python3 -m venv venv
  source venv/bin/activate
  ```

**Step 4:** Install dependencies:
```bash
pip install -r requirements.txt
```

> 📌 **Note:**  
> Installing `pyaudio` may require system packages such as PortAudio (`brew install portaudio` on macOS, `sudo apt install python3-pyaudio` on Ubuntu). If you only want keyboard mode (`--text`), `pyaudio` is not used at runtime.

**Step 5:** Configure your API keys:
```bash
cp .env.example .env
```
Open `.env` and set your `GOOGLE_API_KEY` (get one free from [Google AI Studio](https://aistudio.google.com/apikey)). Optionally add `OPENAI_API_KEY` for OpenAI's natural `nova` voice, or leave it blank to use your system's offline voice!

---

## 🎬 How to Wake Molly and Start Talking

### 🎙️ Voice Mode (Wake Word)
```bash
python molly.py
```
- Speak **“Hello Molly”** (or “Molly, ...”) to wake her up.  
- Ask questions, brainstorm ideas, or just chat naturally.  
- Say **“that’s all”** or **“goodbye”** to let Molly go back to sleep.  

### ⌨️ Keyboard Chat Mode
```bash
python molly.py --text
```
- Type your messages and press **Enter** — Molly still speaks her answers aloud!  
- Type **`goodbye`** or **`that's all`** to exit.

---

## 👩‍🔬 For Curious Techies

Want more? Add a GUI button, extend with multi-language support, or customize `GEMINI_MODEL` in `.env`!  
Use Molly for productivity, accessibility, creative experiments, or just for fun!

> “Call out to Molly and let your ideas spark — she’s ready to listen, help, and chat with you!”  
> — Your friendly neighborhood voice assistant

---

<h3 align="center">🤖 Enjoy Chatting with Molly!</h3>
<p align="center"><i>“Molly listens, replies, and remembers your words. Try it and see!”</i></p>
<p align="center">Made with Python by Mohammed Sultan</p>
<p align="center">
  <img src="https://forthebadge.com/images/badges/built-with-love.svg" alt="Built with Love">
  <img src="https://forthebadge.com/images/badges/powered-by-coffee.svg" alt="Powered by Coffee">
</p>
