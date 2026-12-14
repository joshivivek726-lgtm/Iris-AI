# Iris AI - Architecture

Iris AI is a local, voice-enabled AI assistant. A web UI captures text or speech, a FastAPI backend routes the request through small tools, a local Llama model (served by Ollama) writes the reply, and SQLite stores the conversation. No paid APIs are required. Requests are authenticated per user, and tool text is treated as untrusted (see [SECURITY.md](SECURITY.md)).

## System overview

```mermaid
flowchart TD
    subgraph Client
        UI["Web UI (frontend/index.html)<br/>chat, mic, orb, female/male voice"]
        DOCS["Swagger docs (/docs)"]
    end

    subgraph API["FastAPI (port 8000)"]
        GUARDS["guards.py<br/>Origin check, per-IP rate limit"]
        MAIN["main.py<br/>app, CORS, /health, /ui static mount"]
        AUTH["auth.py<br/>/register, bearer token to user"]
        ROUTES["routes.py (/api)<br/>/chat /voice-chat /transcribe /speak<br/>/conversations /preferences"]
    end

    subgraph Services["Services (backend/app)"]
        TOOLS["tools.py<br/>time, weather, forecast, news, Wikipedia"]
        MCP["mcp_client / mcp_server<br/>optional, allow-listed"]
        SEC["security.py<br/>sanitise and fence tool text, strip links"]
        LLM["LLMService<br/>prompt + history"]
        STT["voice_service.py<br/>Whisper (base)"]
        TTS["tts_service.py<br/>macOS say"]
        DB["database.py<br/>SQLite access"]
    end

    subgraph Runtime["Runtimes and storage"]
        OLLAMA["Ollama :11434<br/>llama3.2:3b"]
        SQLITE[("iris.db")]
        WHISPER["Whisper model + ffmpeg"]
        WEB["Open-Meteo<br/>Google News RSS<br/>Wikipedia"]
    end

    UI --> GUARDS
    DOCS --> GUARDS
    GUARDS --> MAIN
    MAIN --> ROUTES
    ROUTES --> AUTH
    AUTH --> DB
    ROUTES --> SEC
    ROUTES --> TOOLS
    ROUTES --> LLM
    ROUTES --> STT
    ROUTES --> TTS
    ROUTES --> DB
    TOOLS --> WEB
    TOOLS -.->|optional| MCP
    MCP --> WEB
    LLM --> OLLAMA
    STT --> WHISPER
    DB --> SQLITE
```

## Request flow: text chat (`POST /api/chat`)

1. The UI sends `message` and `conversation_id` as JSON with an `Authorization: Bearer` token. Before the route runs, the guard middleware rejects a foreign Origin (403) and rate-limits by client IP (429). The route then takes the user from the token, never from the request body.
2. The server loads the conversation (an unknown id, or one owned by another user, returns 404) and its 10 most recent messages from SQLite.
3. The tool router checks whether the message needs the clock, weather or forecast, a Wikipedia lookup, or fresh news. Common typos of "weather" are corrected first, so the model is never asked to guess a forecast. Tool text is sanitised and fenced as untrusted data before the model sees it. Questions about the conversation itself (for example "what did I just ask?") skip the tools and are answered from the saved history.
4. `LLMService` builds the prompt: system prompt (including today's date), conversation history, and any tool results.
5. The prompt is sent to Ollama's chat endpoint and `llama3.2:3b` generates the reply. URLs are then stripped from it (`strip_links`).
6. The user message and the reply are saved to SQLite.
7. The JSON response returns to the UI, which displays it and speaks it using the selected female or male voice.

## Request flow: server-side voice (`POST /api/voice-chat`)

Audio file in, Whisper transcribes it to text, then steps 2 to 6 above, then macOS `say` speaks the reply in the background. The endpoint needs a token, and audio that ffmpeg cannot decode returns 400 with a fixed message.

## Request flow: voice input in the web UI

The browser records audio with MediaRecorder (webm or mp4) and posts it to `POST /api/transcribe`. The endpoint requires a token, checks the file extension and size, and returns 400 with a fixed message if ffmpeg cannot decode the file. Whisper returns text, and the text then follows the normal text-chat flow above. A recording is capped at 30 seconds in the UI and 10 MB on the server. The earlier browser speech recognition remains as a fallback in Settings.

## Components

| Component | Responsibility |
|---|---|
| `frontend/index.html` | Single-file UI: home orb, chat, settings, status pill, local Whisper voice input (browser recognition as fallback), browser speech synthesis, female/male voice switch |
| `backend/app/main.py` | App creation, CORS (localhost only), lifespan startup and shutdown, health check, static UI mount at `/ui`, registers the guard middleware |
| `backend/app/routes.py` | Chat, voice, conversation and preference endpoints under `/api` |
| `backend/app/tools.py` | Time (including other time zones), weather and 3-day forecast (Open-Meteo, with one retry), Wikipedia lookup (1-hour cache), news search (Google News RSS, 5-minute cache), typo-tolerant weather routing, and the optional MCP call path with local fallback |
| `backend/app/voice_service.py` | Speech-to-text with Whisper; raises `AudioDecodeError` for files ffmpeg cannot decode |
| `backend/app/database.py` | SQLite connection, schema, conversations, messages, preferences |
| `backend/app/config.py` | Settings loaded from `.env` |
| `backend/app/models.py` | Pydantic request and response models |
| `backend/app/auth.py` | `POST /api/register`, bearer-token dependency (`current_user`); only SHA-256 token hashes are stored |
| `backend/app/guards.py` | Middleware: Origin check on state-changing requests, in-memory per-IP rate limit (`RATE_LIMIT_PER_MIN`) |
| `backend/app/security.py` | Sanitising and fencing of untrusted text, link stripping, upload and identifier validation |
| `backend/app/mcp_policy.py`, `mcp_server.py`, `mcp_client.py` | Optional MCP tool layer (`USE_MCP=true`): allow-list of five tools, input validation, 25 s timeout |

## Design decisions

- **Local LLM through Ollama.** Privacy, zero cost, offline use and full control. The trade-off is a smaller, slower model, so context size is limited and history is trimmed.
- **Small model, small context.** `llama3.2:3b` with a 2048-token context fits comfortably in 8 GB of RAM and brought replies from 20 to 25 seconds down to a few seconds.
- **Keyword tool routing.** Simple, fast and predictable on a small model. Tool output is injected into the prompt and the model is told to answer only from it, which reduces hallucination.
- **Conversation guard.** Questions about the chat itself never go to search. "What did I just ask?" is answered directly from SQLite history, so the small model cannot get it wrong.
- **SQLite for memory.** Zero setup, file-based, enough for a single-user assistant. The newest 10 messages are sent each turn.
- **Identity comes only from the token.** Endpoints ignore any `user_id` in the body. Another user's conversation returns 404, not 403, so ids are not revealed.
- **Tool text is untrusted.** News and Wikipedia text is sanitised, fenced in `untrusted_data` tags and the model is told to treat it as data. URLs are stripped from replies.
- **Never let the model guess where a tool can answer.** Time, weather and Wikipedia misses return tool text or a fixed sentence; the model is not called to invent one.
- **MCP is opt-in.** It runs the same tool functions through a local server with an allow-list and falls back to the local function on any failure. It adds about 0.9 s per call (about 1.9 s on the first), so it is off by default.
- **FastAPI.** Typed request models, automatic API docs and straightforward testing.
- **Browser voices for the UI.** Voice gender is chosen by matching known voice names, because browsers do not expose gender. If no match is installed, pitch is adjusted on the default voice.

## Testing

162 pytest tests cover tools, trigger routing, the conversation guard, auth and ownership, guards, security helpers, the MCP layer, voice endpoints and the API. API tests stub only the model call (`call_ollama`), so the real tool router still runs. `conftest.py` points the tests at a temporary database, so `iris.db` is never touched. A few tests go through the real ffmpeg decoder. `tests/manual_injection_check.py` runs prompt-injection attacks against the real model and is not part of pytest.

```bash
python -m pytest tests -q
```

## Known limitations

- Replies are not streamed; a text reply takes a few seconds and a server-side voice reply about 8 to 12 seconds.
- Voice input in the web UI is local (Whisper through `/api/transcribe`). The optional browser-recognition fallback may use a cloud service in Chrome, and spoken replies use browser voices, some of which (Google voices in Chrome) may use a cloud service.
- Voice gender selection applies to the browser voice only; the server-side voice is separate.
- Tool routing is keyword-based and can miss unusual phrasings.
- Registration is open, the rate limit is in memory per IP, and the Origin check stops browsers only. See [SECURITY.md](SECURITY.md) for the full list.
- The server speaks plain HTTP; use a TLS reverse proxy before any remote use.
- The small model can still fabricate answers to free-form questions and news summaries.
- The SQLite connection is shared across threads, which is fine for one user.
- Conversations saved before auth (`web_user`, `default_user`) are not reachable through the API.

## Roadmap

- Stream replies.
- LLM-driven tool selection on top of the existing MCP layer (keyword routing is still the default), and a long-lived MCP session to cut the per-call overhead.
- Embedding-based long-term memory.
- Per-request database connections.
- An invite code for registration, and log hygiene for transcribed speech.
