# Iris AI - Architecture

Iris AI is a local, voice-enabled AI assistant. A web UI captures text or speech, a FastAPI backend routes the request through small tools, a local Llama model (served by Ollama) writes the reply, and SQLite stores the conversation. No paid APIs are required.

## System overview

```mermaid
flowchart TD
    subgraph Client
        UI["Web UI (frontend/index.html)<br/>chat, mic, orb, female/male voice"]
        DOCS["Swagger docs (/docs)"]
    end

    subgraph API["FastAPI (port 8000)"]
        MAIN["main.py<br/>app, CORS, /health, /ui static mount"]
        ROUTES["routes.py (/api)<br/>/chat /voice-chat /transcribe /speak<br/>/conversations /preferences"]
    end

    subgraph Services["Services (backend/app)"]
        TOOLS["tools.py<br/>time, weather, news search"]
        LLM["LLMService<br/>prompt + history"]
        STT["voice_service.py<br/>Whisper (base)"]
        TTS["tts_service.py<br/>macOS say"]
        DB["database.py<br/>SQLite access"]
    end

    subgraph Runtime["Runtimes and storage"]
        OLLAMA["Ollama :11434<br/>llama3.2:3b"]
        SQLITE[("iris.db")]
        WHISPER["Whisper model + ffmpeg"]
        WEB["Open-Meteo<br/>Google News RSS"]
    end

    UI --> MAIN
    DOCS --> MAIN
    MAIN --> ROUTES
    ROUTES --> TOOLS
    ROUTES --> LLM
    ROUTES --> STT
    ROUTES --> TTS
    ROUTES --> DB
    TOOLS --> WEB
    LLM --> OLLAMA
    STT --> WHISPER
    DB --> SQLITE
```

## Request flow: text chat (`POST /api/chat`)

1. The UI sends `message`, `user_id` and `conversation_id` as JSON.
2. The server loads the conversation (an unknown id returns 404) and its 10 most recent messages from SQLite.
3. The tool router checks whether the message needs the clock, weather, or fresh news. Questions about the conversation itself (for example "what did I just ask?") skip the tools and are answered from the saved history.
4. `LLMService` builds the prompt: system prompt (including today's date), conversation history, and any tool results.
5. The prompt is sent to Ollama's chat endpoint and `llama3.2:3b` generates the reply.
6. The user message and the reply are saved to SQLite.
7. The JSON response returns to the UI, which displays it and speaks it using the selected female or male voice.

## Request flow: server-side voice (`POST /api/voice-chat`)

Audio file in, Whisper transcribes it to text, then steps 2 to 6 above, then macOS `say` speaks the reply in the background.

## Request flow: voice input in the web UI

The browser records audio with MediaRecorder (webm or mp4) and posts it to `POST /api/transcribe`. The endpoint checks the file extension and size, Whisper returns text, and the text then follows the normal text-chat flow above. A recording is capped at 30 seconds in the UI and 10 MB on the server. The earlier browser speech recognition remains as a fallback in Settings.

## Components

| Component | Responsibility |
|---|---|
| `frontend/index.html` | Single-file UI: home orb, chat, settings, status pill, local Whisper voice input (browser recognition as fallback), browser speech synthesis, female/male voice switch |
| `backend/app/main.py` | App creation, CORS, startup and shutdown, health check, static UI mount at `/ui` |
| `backend/app/routes.py` | Chat, voice, conversation and preference endpoints under `/api` |
| `backend/app/tools.py` | Time, weather (Open-Meteo, with one retry) and news search (Google News RSS, 5-minute cache) |
| `backend/app/voice_service.py` | Speech-to-text with Whisper |
| `backend/app/database.py` | SQLite connection, schema, conversations, messages, preferences |
| `backend/app/config.py` | Settings loaded from `.env` |
| `backend/app/models.py` | Pydantic request and response models |

## Design decisions

- **Local LLM through Ollama.** Privacy, zero cost, offline use and full control. The trade-off is a smaller, slower model, so context size is limited and history is trimmed.
- **Small model, small context.** `llama3.2:3b` with a 2048-token context fits comfortably in 8 GB of RAM and brought replies from 20 to 25 seconds down to a few seconds.
- **Keyword tool routing.** Simple, fast and predictable on a small model. Tool output is injected into the prompt and the model is told to answer only from it, which reduces hallucination.
- **Conversation guard.** Questions about the chat itself never go to search. "What did I just ask?" is answered directly from SQLite history, so the small model cannot get it wrong.
- **SQLite for memory.** Zero setup, file-based, enough for a single-user assistant. The newest 10 messages are sent each turn.
- **FastAPI.** Typed request models, automatic API docs and straightforward testing.
- **Browser voices for the UI.** Voice gender is chosen by matching known voice names, because browsers do not expose gender. If no match is installed, pitch is adjusted on the default voice.

## Testing

pytest covers the tools, the conversation guard and the API. The LLM is replaced by a fake in API tests so they are fast and deterministic.

```bash
python3 -m pytest tests -v
```

## Known limitations

- Replies are not streamed; a text reply takes a few seconds and a server-side voice reply about 8 to 12 seconds.
- Voice input in the web UI is local (Whisper through `/api/transcribe`). The optional browser-recognition fallback may use a cloud service in Chrome, and spoken replies use browser voices, some of which (Google voices in Chrome) may use a cloud service.
- Voice gender selection applies to the browser voice only; the server-side voice is separate.
- Tool routing is keyword-based and can miss unusual phrasings.
- CORS allows all origins; restrict it before any deployment.

## Roadmap

- Stream replies.
- Replace keyword routing with LLM-driven tool calling, for example through an MCP tool layer.
- Embedding-based long-term memory.
- Per-request database connections and a temporary database for tests.
