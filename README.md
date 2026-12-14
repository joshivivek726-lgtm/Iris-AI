# Iris AI

A Jarvis-inspired voice assistant that runs entirely on your own machine. It uses free, open-source tools, with no cloud APIs and no API keys.

Speak to Iris, and it transcribes your voice, thinks with a local LLM, uses tools for real-time information, and answers out loud.

## Features

- **Local LLM**: Llama 3.2 (3B) served by Ollama
- **Voice input**: OpenAI Whisper speech-to-text, running locally
- **Voice output**: native macOS speech synthesis
- **Conversation memory**: multi-turn context stored in SQLite
- **Tools**: date and time (including other time zones), current weather and 3-day forecast (Open-Meteo), news search (Google News RSS), Wikipedia lookups
- **Per-user auth**: bearer tokens, ownership checks on every conversation, per-IP rate limit and Origin check
- **MCP tool layer (optional)**: set `USE_MCP=true` to run tools through a local MCP server with an allow-list, input validation and a local fallback; off by default
- **REST API**: FastAPI with auto-generated docs at `/docs`
- **Web UI**: animated orb, chat, settings, and a female/male voice switch
- **Tests**: 162 pytest tests covering the API, auth, tools, security and voice, run on a temporary database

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

Web UI: http://localhost:8000/ui/

Interactive API docs: http://localhost:8000/docs

## Usage

```bash
# Register once: returns a user_id and a token
TOKEN=$(curl -s -X POST http://localhost:8000/api/register | python -c "import sys,json;print(json.load(sys.stdin)['token'])")

# Text chat
curl -X POST http://localhost:8000/api/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message": "What is the weather in Tampa?"}'

# Voice chat (audio in, spoken reply out)
curl -X POST http://localhost:8000/api/voice-chat \
  -H "Authorization: Bearer $TOKEN" -F "file=@question.m4a"
```

## Endpoints

All endpoints need `Authorization: Bearer <token>` except those marked public.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/register` | Create a user and get a token (public) |
| POST | `/api/chat` | Text chat with memory |
| POST | `/api/voice-chat` | Audio in, Whisper, LLM, spoken reply |
| POST | `/api/transcribe` | Speech-to-text only |
| POST | `/api/speak` | Text-to-speech only |
| GET | `/api/conversations/{id}` | Conversation history (your own only) |
| DELETE | `/api/conversations/{id}` | Delete a conversation |
| GET | `/api/users/{id}/conversations` | List your conversations |
| GET, POST | `/api/preferences/{id}` | Read or save your preferences |
| GET | `/health`, `/api/info` | Status and version (public) |

## Tests

```bash
python -m pytest tests -q   # 162 tests
```

## Security

Per-user bearer-token auth with server-side ownership checks, an Origin check and per-IP rate limit, fenced and sanitised tool text, links stripped from replies, and a threat model with test results in [docs/SECURITY.md](docs/SECURITY.md). As of Dec 13, 2026: pip-audit reports no known vulnerabilities in the runtime dependencies, and an authenticated OWASP ZAP scan found 0 High alerts. The model can still invent answers to free-form questions, and registration is open, so this is built for local single-user use.

## Known limitations

- Voice output uses the macOS `say` command, so speech is macOS-only
- The SQLite connection is shared across threads (`check_same_thread=False`), which is fine for one user but needs a lock or per-request connections for concurrent use
- Voice input in the web UI runs locally through Whisper; the browser's speech recognition stays available as an optional fallback and may use a cloud service in Chrome
- Spoken replies use browser voices: macOS system voices are local, but Google voices in Chrome may use a cloud service
- Tool routing uses keyword matching, since small local models are unreliable at choosing tools themselves
- Built for an 8 GB machine, so replies take a few seconds and server-side voice chat 8 to 12 seconds
- Registration is open and the rate limit is in memory, per IP; plain HTTP only, so use a TLS proxy for any remote use
- The small model can fabricate answers to free-form questions; time, weather and Wikipedia lookups never let it guess
- The optional MCP layer adds about 0.9 s per tool call because each call starts a server subprocess

## Roadmap

- Faster voice replies (shorter spoken answers, non-blocking speech)
- A long-lived MCP session and LLM-driven tool selection (keyword routing is still the default)
- Semantic memory with embeddings