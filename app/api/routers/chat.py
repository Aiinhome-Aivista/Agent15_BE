from fastapi import APIRouter, Depends
from app.core.security import get_current_user
from app.models import User

router = APIRouter()

@router.post("/message")
async def chat_message(body: dict, current_user: User = Depends(get_current_user)):
    from app.agents.rag_agent import chat_with_rag
    question = body.get("message", "")
    history = body.get("history", [])
    answer = await chat_with_rag(question, history)
    return {"response": answer, "sources": []}
