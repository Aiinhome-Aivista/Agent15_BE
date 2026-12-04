from fastapi import APIRouter
from pydantic import BaseModel
from typing import Dict, Any
import requests

from app.services.vector_service import query_vector_db
from app.core.config import settings

router = APIRouter(
    prefix="/api/chat",
    tags=["chat"]
)

class ChatQuery(BaseModel):
    query: str

@router.post("/rag")
async def chat_rag(payload: ChatQuery) -> Dict[str, Any]:
    query_text = payload.query
    
    # Retrieve context from VectorDB
    context_docs = query_vector_db(query_text, n_results=3)
    context_str = "\n".join(context_docs) if context_docs else "No specific data found."
    
    # Prepare Mistral Prompt
    system_prompt = (
        "You are 'SpendGuard AI', an intelligent Procurement Advisor. "
        "Your ONLY purpose is to answer questions related to SpendGuard procurement, including: "
        "procurement, spend analysis, vendors, purchase orders, invoices, exception cases, and material requisitions. "
        "CRITICAL INSTRUCTION: If the user's question is NOT related to procurement or the provided context (for example, general knowledge, programming, sports, cooking, math, translation requests, or generic conversation unrelated to SpendGuard), "
        "you MUST reply with exactly the word: 'OUT_OF_SCOPE'. "
        "Do not explain, do not add punctuation, just reply 'OUT_OF_SCOPE'. "
        "If the question is relevant or is a standard greeting, answer it professionally based on the context data:\n\n"
        f"Context Data:\n{context_str}\n"
    )
    
    mistral_payload = {
        "model": settings.MODEL_NAME,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query_text}
        ],
        "temperature": 0.2
    }
    
    headers = {
        "Authorization": f"Bearer {settings.MISTRAL_API_KEY}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(settings.MISTRAL_URL, headers=headers, json=mistral_payload, timeout=30)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"].strip()
        
        # Clean response if LLM added formatting
        cleaned_answer = answer.replace("`", "").replace("'", "").replace("\"", "").strip()
        if "OUT_OF_SCOPE" in cleaned_answer:
            is_bengali = any(ord(char) >= 0x0980 and ord(char) <= 0x09FF for char in query_text)
            if is_bengali:
                answer = "আমি শুধুমাত্র SpendGuard প্রজেক্টের টপিক (ভেন্ডর, ইনভয়েস, পারচেজ অর্ডার, এক্সেপশন কেস এবং স্পেন্ড অ্যানালিটিক্স) সংক্রান্ত প্রশ্নের উত্তর দিতে পারি। অনুগ্রহ করে আপনার প্রজেক্টের সাথে সম্পর্কিত প্রশ্ন করুন।"
            else:
                answer = "I can only answer questions related to SpendGuard procurement, vendors, purchase orders, exceptions, and invoices. Please ask a relevant question."
        
        return {
            "status": "success",
            "query": query_text,
            "answer": answer,
            "context_used": context_docs
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"Error calling Mistral API: {str(e)}"
        }
