# Iris AI

A Jarvis-inspired voice assistant that runs entirely on your own machine. It uses free, open-source tools, with no cloud APIs and no API keys.

Speak to Iris, and it transcribes your voice, thinks with a local LLM, uses tools for real-time information, and answers out loud.

## Features

- **Local LLM**: Llama 3.2 (3B) served by Ollama
- **Voice input**: OpenAI Whisper speech-to-text, running locally
- **Voice output**: native macOS speech synthesis
- **Conversation memory**: multi-turn context stored in SQLite
- **Tools**: current date and time, live weather (Open-Meteo), news search (Google News RSS)
- **REST API**: FastAPI with auto-generated docs at `/docs`
- **Web UI**: animated orb, chat, settings, and a female/male voice switch
- **Tests**: pytest suite covering the API, tools, and conversation guard

## Screenshots

<p align="center">
  <img src="docs/images/home.png" width="48%" alt="Iris AI home screen">
  <img src="docs/images/chat.png" width="48%" alt="Chat with memory and tools">
</p>
<p align="center">
  <img src="docs/images/listening.png" width="48%" alt="Listening state">
  <img src="docs/images/settings.png" width="48%" alt="Settings with female and male voice">
</p>

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full system diagram, request flow and design decisions.

```
Audio file --> Whisper (STT) --> FastAPI --> Tool router --> Ollama (Llama 3.2) --> macOS TTS
                                    |
                                 SQLite (conversation memory)
```

## Setup

Requirements: macOS, Python 3.11+, [Ollama](https://ollama.com), ffmpeg (`brew install ffmpeg`)

```bash
git clone https://github.com/joshivivek726-lgtm/Iris-AI.git
cd Iris-AI
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# development tools (pytest, black, flake8, mypy, pip-audit): pip install -r requirements-dev.in
cp .env.example .env
ollama pull llama3.2:3b
uvicorn backend.app.main:app --reload --reload-dir backend
```

Interactive API docs: http://localhost:8000/docs

## Usage

```bash
# Text chat
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What is the weather in Tampa?", "user_id": "me"}'

# Voice chat (audio in, spoken reply out)
curl -X POST http://localhost:8000/api/voice-chat -F "file=@question.m4a"
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | Text chat with memory |
| POST | `/api/voice-chat` | Audio in, Whisper, LLM, spoken reply |
| POST | `/api/transcribe` | Speech-to-text only |
| POST | `/api/speak` | Text-to-speech only |
| GET | `/api/conversations/{id}` | Conversation history |

## Tests

```bash
python3 -m pytest tests -v
```

## Known limitations

- Voice output uses the macOS `say` command, so speech is macOS-only
- The SQLite connection is shared across threads (`check_same_thread=False`), which is fine for one user but needs a lock or per-request connections for concurrent use
- Voice input in the web UI runs locally through Whisper; the browser's speech recognition stays available as an optional fallback and may use a cloud service in Chrome
- Spoken replies use browser voices: macOS system voices are local, but Google voices in Chrome may use a cloud service
- Tool routing uses keyword matching, since small local models are unreliable at choosing tools themselves
- Built for an 8 GB machine, so replies take a few seconds and server-side voice chat 8 to 12 seconds

## Roadmap

- Faster voice replies (shorter spoken answers, non-blocking speech)
- MCP tool layer to replace keyword routing, with permissions and untrusted-output handling
- Semantic memory with embeddings