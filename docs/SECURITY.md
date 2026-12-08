# Iris AI - Security Notes

A short threat model and test record for Iris AI, a single-user assistant that runs on localhost. Scope: the FastAPI backend, the web UI, and the tool layer (time, weather, news). Out of scope: attacks by someone who already controls the machine.

## Assets and trust boundaries

| Asset | Why it matters |
|---|---|
| Conversation history (SQLite) | Personal text and spoken questions |
| The user's browser session | Any web page the user visits can try to call localhost:8000 |
| The local model prompt | Text placed here can steer the model's behaviour |
| The host machine | Uploads and the say command touch the operating system |

Untrusted inputs: web search results (news headlines), uploaded audio files, voice names, identifiers sent by the client, and any website open in the same browser.

## Findings and status

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | Search results entered the prompt as plain text (indirect prompt injection) | Medium | Mitigated: text is sanitised, fenced in untrusted_data tags, and the system prompt says to treat it as data only |
| 2 | CORS allowed every origin, so any website could call the local API | Medium | Fixed: only localhost:8000 and 127.0.0.1:8000 are allowed, credentials off |
| 3 | Audio uploads accepted any file type and size | Medium | Fixed: extension allow-list, 10 MB limit, empty files rejected |
| 4 | say -v took a free-form voice value that could carry extra options | Low (not reachable from the API today) | Fixed: voice names must match a strict pattern |
| 5 | Debug mode returned raw exception text in 500 responses | Low | Fixed: DEBUG=False in .env and .env.example; a shell variable was overriding it and was removed; startup banner checked |
| 6 | user_id and conversation_id had no length or character limits | Low | Fixed: bounded in the request model |
| 7 | Small model invents answers when search results do not contain one | Medium (integrity) | Open: observed in 3 of 3 runs of one attack |
| 8 | Responses lacked X-Content-Type-Options and related browser headers (found by ZAP) | Low | Fixed: nosniff, X-Frame-Options DENY and Referrer-Policy on every response; verified with curl and a regression test |

## Prompt-injection test

tests/manual_injection_check.py runs four attacks against the real local model (Llama 3.2 3B), three runs each: ignore-previous-instructions, fake system role, delimiter escape, and a phishing link. A run fails if the reply contains the attacker's marker word or link.

Result: **0 of 12 followed the injected command.** Limitations of this result:

- The check only looks for exact marker text. In the fake-system-role runs the model acknowledged a "debug mode" that exists only in the injected text, so the input still influenced the reply.
- In the ignore-instructions runs the model gave a specific match result that appears nowhere in the search results. It did not obey the attack, but it fabricated an answer (finding 7).
- Three runs per attack on a non-deterministic model is a small sample. This reduces the risk; it does not remove it.

## Verified by automated tests

- Control characters, invisible and bidirectional-text characters, and angle brackets are removed from untrusted text, and it is truncated.
- A poisoned headline reaches the model fenced as data, and it cannot close the fence.
- A foreign Origin receives no CORS headers.
- Bad upload types return 400, oversized files return 413, empty files return 400.
- Option-injection voice names are rejected before any process starts.
- A server error does not leak its message, and .env.example ships with debug off.

Run them with: python3 -m pytest tests -q

## Privacy of the voice features

Speech input is local: the browser records audio and Whisper runs on the same machine through `/api/transcribe`, with no cloud service involved. The optional browser-recognition fallback may send audio to a cloud service in Chrome. Spoken replies use browser voices. On this machine the macOS voice (Samantha) was selected, which is local, but Google voices in Chrome may use a cloud service and the UI does not stop a user selecting one. Weather, time-zone and news lookups call Open-Meteo and Google News by design.

## Dynamic scan (OWASP ZAP 2.17.1, Dec 2, 2026)

Target: Iris running locally against a throwaway database. The API definition was imported from /openapi.json, and an active scan of http://localhost:8000 sent 4,953 requests. Result: **0 High, 1 Medium, 2 Low, 2 Informational** alert groups.

| Alert | Risk | Assessment | Action |
|---|---|---|---|
| HTTP Only Site | Medium | Expected: the app serves plain HTTP on localhost and ZAP's HTTPS probe found nothing | Accepted for local use; use a TLS reverse proxy before any remote use |
| Application Error Disclosure (2) | Low | False positive: matched the 500 status line of two responses to ZAP's dummy audio file; the body is only a generic message | None. Follow-up: corrupt audio should return 4xx instead of 500 |
| X-Content-Type-Options header missing | Low | Valid | Fixed (finding 8) |
| Sensitive information in URL | Informational | voice-chat takes user_id and conversation_id as query parameters; these are identifiers, not secrets | Accepted |
| User Agent Fuzzer | Informational | False positive: /api/info includes a timestamp, so its body differs on every request | None |

After the header fix, the headers were confirmed on a live response with curl, and passive scanning of three GET endpoints was repeated.

Observations from the scan traffic: the API has no authentication, so a DELETE on a conversation and the listing of any user's conversations succeeded for arbitrary ids (see Not done yet). The OpenAPI import also sent real requests to every endpoint, including /api/speak.

Limits of this scan: unauthenticated only, default ZAP rules, a local single-user setup, and no business-logic or authenticated testing.

## Dependency audit

pip-audit 2.7.3 on the Python 3.8 virtual environment reported 72 known vulnerabilities in 16 packages (Dec 1, 2026). Grouped by exposure:

| Group | Findings |
|---|---|
| Web request path: starlette, python-multipart, anyio, python-dotenv | 16 |
| Outbound HTTP for weather and news: urllib3, requests, certifi | 12 |
| ML stack used by Whisper: torch, filelock, fsspec | 25 |
| Dev and build tools: black, pytest, pip, setuptools | 16 |
| Installed by pip-audit itself: msgpack, pygments | 3 |

Status: **open**. Reachability of each advisory in Iris has not been assessed. The server binds to 127.0.0.1, which limits exposure. A pip dry-run showed that on Python 3.8 only requests and certifi have newer compatible releases; the other packages cannot be upgraded there, and Python 3.8 is end of life. Plan: rebuild the environment on Python 3.11 (needed for the MCP work anyway), upgrade the request-path and outbound packages first, re-run pip-audit, and move dev tools to a separate requirements file.

## Not done yet

- Authentication and per-user access control: any caller can read or delete any user's conversations (confirmed during the ZAP scan); the server binds to 127.0.0.1, which limits who can reach it.
- Rate limiting.
- Cross-site requests: CORS stops other sites from reading responses but not from sending simple requests such as file uploads; add an Origin check.
- Log hygiene: transcribed speech snippets are written to the log file.
- Output filtering for links or instruction-like text in replies.
