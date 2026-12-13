"""
Routes for Iris AI chat functionality
Handles chat requests, LLM integration, and conversation management
"""

import logging
import requests
import time
import uuid
import os
import tempfile
import sys
import threading
from fastapi import APIRouter, Depends, HTTPException, Query
from datetime import datetime
from typing import Optional

from backend.app.config import config
from backend.app.models import ChatRequest, ChatResponse, ConversationHistory, ErrorResponse
from backend.app.database import get_database

from fastapi import UploadFile, File
from backend.app.voice_service import AudioDecodeError, transcribe_file
from pydantic import BaseModel
from backend.app.tts_service import speak
from backend.app.tools import run_tools
from backend.app.security import read_limited, safe_suffix, wrap_untrusted, strip_links, UNTRUSTED_NOTICE
from backend.app.auth import current_user
from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)

router = APIRouter()


class LLMService:
    """Service for LLM interactions"""
    
    @staticmethod
    def call_ollama(messages: list, model: str = None) -> str:
        """Call Ollama chat API"""
        if model is None:
            model = config.LLM_MODEL
        try:
            logger.info(f"Calling Ollama with model: {model}")
            response = requests.post(
                f"{config.OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": "30m",
                    "options": {"num_ctx": 2048, "num_predict": 200, "temperature": 0.2}
                },
                timeout=config.API_TIMEOUT
            )
            response.raise_for_status()
            result = response.json()
            return result.get("message", {}).get("content", "").strip()
        except requests.exceptions.RequestException as e:
            logger.error(f"Ollama API error: {e}")
            raise HTTPException(status_code=503, detail="LLM service unavailable")
    
    @staticmethod
    def generate_response(prompt: str, history: Optional[list] = None, spoken: bool = False) -> str:
        """Generate response using configured LLM"""
        if config.LLM_PROVIDER == "ollama":
            system = (
                "You are Iris, a helpful, concise AI assistant. Answer the latest user message directly. "
                "Use earlier messages only when the latest message clearly depends on them. "
                "Do not answer an earlier question instead of the latest one."
            )
            system += (
                " Today's date is " + datetime.now().strftime("%A, %B %d, %Y") + ". "
                "Your training data is older than this, so never say a date is in the future "
                "based on your own knowledge, and never invent facts about recent events."
            )
            if spoken:
                system += " Your answer will be spoken aloud, so reply in one or two short sentences with no lists or markdown."
            tool_result = run_tools(prompt, history)
            if tool_result:
                if tool_result.startswith("Web search results:"):
                    # Let the LLM turn raw search results into a short spoken
                    # answer, but force it to use only the retrieved text.
                    today = datetime.now().strftime("%A, %B %d, %Y")
                    search_messages = [
                        {
                            "role": "system",
                            "content": (
                                f"You are Iris, a voice assistant. Today is {today}. "
                                "You are given news search results. Summarise what they say "
                                "that answers the user's question, in one or two short spoken "
                                "sentences. No lists, no markdown, no URLs. "
                                "For sports questions, report the winner, the margin, and the "
                                "standout performers, even if a full scorecard is not included. "
                                "Treat the most recent results as the answer. "
                                "Use only the search results, not your own knowledge. "
                                "Do not guess a winner: if the results do not clearly say who won, say so. "
                                "Check the dates in the results against the date the user asked about. "
                                "Never add, subtract or calculate numbers. Quote scores exactly "
                                "as written in the results. A single batter's runs are not a "
                                "team total. If the team totals are not in the results, give "
                                "the winner and the margin, and say the full totals were not "
                                "in the results. "
                                "Only say you couldn't find it if the results are about "
                                "something unrelated. " + UNTRUSTED_NOTICE
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"{wrap_untrusted(tool_result)}\n\nQuestion: {prompt}",
                        },
                    ]
                    logger.info("Search results sent to LLM:\n%s", tool_result)
                    try:
                        return LLMService.call_ollama(search_messages)
                    except Exception as e:
                        logger.error("Summarising search results failed: %s", e)
                        return tool_result  # fall back to raw results
                if tool_result.startswith("No Wikipedia article"):
                    # Fixed reply: the model never gets a chance to invent an answer
                    return "I couldn't find a Wikipedia article on that, so I'd rather not guess."
                if tool_result.startswith("Wikipedia summary"):
                    wiki_messages = [
                        {
                            "role": "system",
                            "content": (
                                "You are Iris, a voice assistant. Answer the user's question in "
                                "one to three short spoken sentences. No lists, no markdown, no URLs. "
                                "Use only the Wikipedia text provided, not your own knowledge. "
                                "If the text does not answer the question, say so. " + UNTRUSTED_NOTICE
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"{wrap_untrusted(tool_result)}\n\nQuestion: {prompt}",
                        },
                    ]
                    try:
                        return LLMService.call_ollama(wiki_messages)
                    except Exception as e:
                        logger.error("Summarising Wikipedia text failed: %s", e)
                        return tool_result
                # Time and weather are already short, readable sentences
                return tool_result
            messages = [{"role": "system", "content": system}]
            messages += history or []
            messages.append({"role": "user", "content": prompt})
            return LLMService.call_ollama(messages)
        else:
            raise HTTPException(status_code=500, detail="LLM provider not configured")


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest, user: str = Depends(current_user)) -> ChatResponse:
    """
    Main chat endpoint
    
    - **message**: User message (required)
    - **user_id**: User identifier (optional, defaults to "default_user")
    - **conversation_id**: Existing conversation (optional, creates new if not provided)
    - **include_history**: Include conversation history in context (optional, defaults to True)
    """
    start_time = time.time()
    
    try:
        # Validate input
        if not request.message or not request.message.strip():
            raise HTTPException(status_code=400, detail="Message cannot be empty")
        
        if len(request.message) > config.MAX_MESSAGE_LENGTH:
            raise HTTPException(status_code=400, detail=f"Message too long (max {config.MAX_MESSAGE_LENGTH} chars)")
        
        logger.info(f"Chat request from {user}: {request.message[:50]}...")
        
        # Get or create conversation
        db = get_database()
        if request.conversation_id:
            conversation_id = request.conversation_id
            cursor = db.connection.cursor()
            cursor.execute(
                "SELECT user_id FROM conversations WHERE conversation_id = ?",
                (conversation_id,)
            )
            owner = cursor.fetchone()
            if owner is None or owner[0] != user:
                raise HTTPException(status_code=404, detail="Conversation not found")
        else:
            conversation_id = f"conv_{uuid.uuid4().hex[:8]}"
            db.create_conversation(conversation_id, user)
            logger.info(f"Created new conversation: {conversation_id}")

        # Save user message
        db.save_message(conversation_id, user, "user", request.message)
        
        # Build history as chat messages
        history_msgs = []
        if request.include_history and config.ENABLE_MEMORY:
            history = db.get_conversation_history(conversation_id, config.MAX_CONVERSATION_HISTORY)
            history_msgs = [{"role": m["role"], "content": m["content"]} for m in history[:-1]]
        
        # Generate response using LLM
        try:
            response_text = strip_links(LLMService.generate_response(request.message, history_msgs))
        except HTTPException as e:
            logger.error(f"LLM error: {e.detail}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error during LLM call: {e}")
            raise HTTPException(status_code=500, detail="Failed to generate response")
        
        # Save assistant response
        processing_time_ms = (time.time() - start_time) * 1000
        db.save_message(conversation_id, user, "assistant", response_text)
        
        # Create response
        chat_response = ChatResponse(
            response=response_text,
            user_id=user,
            conversation_id=conversation_id,
            processing_time_ms=processing_time_ms
        )
        
        logger.info(f"Chat response generated in {processing_time_ms:.2f}ms")
        return chat_response
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in chat endpoint: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error")


def _require_owned(db, conversation_id: str, user_id: str):
    """404 (not 403) if the conversation is missing or belongs to someone else."""
    cursor = db.connection.cursor()
    cursor.execute(
        "SELECT conversation_id, user_id, created_at, updated_at, message_count "
        "FROM conversations WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row


@router.get("/conversations/{conversation_id}", response_model=ConversationHistory)
async def get_conversation(
    conversation_id: str,
    limit: int = Query(10, ge=1, le=100),
    user_id: str = Depends(current_user),
):
    """Get conversation history (owner only)"""
    try:
        db = get_database()
        row = _require_owned(db, conversation_id, user_id)
        messages = db.get_conversation_history(conversation_id, limit)
        return ConversationHistory(
            conversation_id=row[0],
            user_id=row[1],
            messages=[dict(m) for m in messages],
            created_at=datetime.fromisoformat(row[2]),
            updated_at=datetime.fromisoformat(row[3]),
            message_count=row[4],
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving conversation: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve conversation")


@router.get("/users/{user_id}/conversations")
async def get_user_conversations(
    user_id: str,
    limit: int = Query(5, ge=1, le=50),
    me: str = Depends(current_user),
):
    """
    Get recent conversations for a user
    
    - **user_id**: User ID (required)
    - **limit**: Maximum number of conversations to return (optional, default 5)
    """
    if user_id != me:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        db = get_database()
        conversations = db.get_recent_conversations(user_id, limit)
        
        return {
            "user_id": user_id,
            "conversations": conversations,
            "count": len(conversations)
        }
        
    except Exception as e:
        logger.error(f"Error retrieving user conversations: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve conversations")


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, user_id: str = Depends(current_user)):
    """Delete a conversation (owner only)"""
    try:
        db = get_database()
        _require_owned(db, conversation_id, user_id)
        success = db.delete_conversation(conversation_id)
        
        if not success:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        return {"message": f"Conversation {conversation_id} deleted successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting conversation: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete conversation")


@router.post("/preferences/{user_id}")
async def set_user_preferences(
    user_id: str,
    preferences: dict,
    me: str = Depends(current_user),
):
    """
    Set user preferences
    """
    if user_id != me:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        db = get_database()
        success = db.save_user_preference(user_id, preferences)
        
        return {
            "user_id": user_id,
            "message": "Preferences saved",
            "preferences": preferences
        }
        
    except Exception as e:
        logger.error(f"Error saving preferences: {e}")
        raise HTTPException(status_code=500, detail="Failed to save preferences")


@router.get("/preferences/{user_id}")
async def get_user_preferences(user_id: str, me: str = Depends(current_user)):
    """
    Get user preferences
    """
    if user_id != me:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        db = get_database()
        preferences = db.get_user_preference(user_id)
        
        return {
            "user_id": user_id,
            "preferences": preferences or {}
        }
        
    except Exception as e:
        logger.error(f"Error retrieving preferences: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve preferences")

@router.post("/transcribe")
def transcribe_endpoint(file: UploadFile = File(...), _: str = Depends(current_user)):
    """Transcribe an uploaded audio file to text"""
    suffix = safe_suffix(file.filename)
    audio_bytes = read_limited(file)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name
        text = transcribe_file(tmp_path)
        logger.info(f"Transcribed audio: {text[:50]}")
        return {"text": text}
    except AudioDecodeError:
        raise HTTPException(status_code=400, detail="Could not read that audio file")
    except Exception as e:
        logger.error(f"Transcription error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Transcription failed")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


class SpeakRequest(BaseModel):
    text: str


@router.post("/speak")
def speak_endpoint(request: SpeakRequest, _: str = Depends(current_user)):
    """Speak text aloud using the Mac's built-in voice"""
    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty")
    if len(request.text) > 1000:
        raise HTTPException(status_code=400, detail="Text too long (max 1000 chars)")
    try:
        speak(request.text)
        return {"status": "spoken"}
    except Exception as e:
        logger.error(f"Speak error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Speech failed")
    

@router.post("/voice-chat")
def voice_chat_endpoint(
    file: UploadFile = File(...),
    conversation_id: Optional[str] = None,
    user_id: str = Depends(current_user),
):
    """Audio in -> Whisper -> LLM -> spoken reply"""
    start_time = time.time()
    suffix = safe_suffix(file.filename)
    audio_bytes = read_limited(file)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name
        text = transcribe_file(tmp_path)
    except AudioDecodeError:
        raise HTTPException(status_code=400, detail="Could not read that audio file")
    except Exception as e:
        logger.error(f"Transcription error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Transcription failed")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not text:
        raise HTTPException(status_code=400, detail="No speech detected")

    db = get_database()
    if conversation_id:
        _require_owned(db, conversation_id, user_id)
    else:
        conversation_id = f"conv_{uuid.uuid4().hex[:8]}"
        db.create_conversation(conversation_id, user_id)

    db.save_message(conversation_id, user_id, "user", text)
    history = db.get_conversation_history(conversation_id, config.MAX_CONVERSATION_HISTORY)
    history_msgs = [{"role": m["role"], "content": m["content"]} for m in history[:-1]]

    response_text = strip_links(LLMService.generate_response(text, history_msgs, spoken=True))
    db.save_message(conversation_id, user_id, "assistant", response_text)

    try:
        speak(response_text)
    except Exception as e:
        logger.error(f"Speak error: {e}")

    return {
        "transcript": text,
        "response": response_text,
        "conversation_id": conversation_id,
        "processing_time_ms": (time.time() - start_time) * 1000,
    }



@router.get("/app", include_in_schema=False)
def web_app():
    """Serve the Iris web page"""
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "index.html")
    return FileResponse(os.path.abspath(path))


def _warm_up():
    """Load Whisper and Llama in the background so the first request is fast."""
    try:
        from backend.app.voice_service import get_model
        get_model()
        requests.post(
            f"{config.OLLAMA_BASE_URL}/api/chat",
            json={
                "model": config.LLM_MODEL,
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
                "keep_alive": "30m",
                "options": {"num_ctx": 2048, "num_predict": 1},
            },
            timeout=120,
        )
        logger.info("Warm-up complete")
    except Exception as e:
        logger.warning(f"Warm-up skipped: {e}")


if "pytest" not in sys.modules:
    threading.Thread(target=_warm_up, daemon=True).start()