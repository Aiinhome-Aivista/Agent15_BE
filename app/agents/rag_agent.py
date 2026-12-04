"""
RAG Pipeline
Handles policy document ingestion, embedding, and retrieval
for justification validation and chat assistant.
"""
import hashlib
import httpx
import json
from typing import List, Dict
from pathlib import Path

from app.core.config import settings


CHROMA_COLLECTION = "procurement_policies"
EMBED_MODEL = "nomic-embed-text"


async def get_embedding(text: str) -> List[float]:
    """Get embedding from Ollama."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.OLLAMA_URL}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text}
            )
            response.raise_for_status()
            return response.json().get("embedding", [])
    except Exception as e:
        print(f"Embedding error: {e}")
        return []


async def ensure_collection():
    """Create ChromaDB collection if it doesn't exist."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.CHROMA_URL}/api/v1/collections",
                json={"name": CHROMA_COLLECTION, "get_or_create": True}
            )
            return response.json()
    except Exception as e:
        print(f"ChromaDB collection error: {e}")
        return None


async def ingest_policy_document(content: str, filename: str, doc_id: str = None):
    """Chunk and embed a policy document into ChromaDB."""
    await ensure_collection()
    
    # Chunk the document
    chunks = _chunk_text(content, chunk_size=512, overlap=64)
    
    embeddings = []
    documents = []
    ids = []
    metadatas = []
    
    for i, chunk in enumerate(chunks):
        embedding = await get_embedding(chunk)
        if not embedding:
            continue
        chunk_id = f"{doc_id or hashlib.md5(filename.encode()).hexdigest()}_chunk_{i}"
        embeddings.append(embedding)
        documents.append(chunk)
        ids.append(chunk_id)
        metadatas.append({"source": filename, "chunk_index": i})

    if not embeddings:
        return {"chunks": 0}

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.CHROMA_URL}/api/v1/collections/{CHROMA_COLLECTION}/upsert",
                json={
                    "ids": ids,
                    "embeddings": embeddings,
                    "documents": documents,
                    "metadatas": metadatas,
                }
            )
            response.raise_for_status()
    except Exception as e:
        print(f"ChromaDB upsert error: {e}")

    return {"chunks": len(chunks), "embedded": len(embeddings)}


async def retrieve_policy_context(query: str, n_results: int = 3) -> List[Dict]:
    """Retrieve relevant policy chunks for a query."""
    await ensure_collection()
    
    query_embedding = await get_embedding(query)
    if not query_embedding:
        return []

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.CHROMA_URL}/api/v1/collections/{CHROMA_COLLECTION}/query",
                json={
                    "query_embeddings": [query_embedding],
                    "n_results": n_results,
                    "include": ["documents", "metadatas", "distances"],
                }
            )
            response.raise_for_status()
            data = response.json()
            
            results = []
            docs = data.get("documents", [[]])[0]
            metas = data.get("metadatas", [[]])[0]
            distances = data.get("distances", [[]])[0]
            
            for doc, meta, dist in zip(docs, metas, distances):
                results.append({
                    "content": doc,
                    "source": meta.get("source", "unknown"),
                    "relevance": round(1 - float(dist), 3),
                })
            return results
    except Exception as e:
        print(f"ChromaDB query error: {e}")
        return []


async def validate_justification_with_rag(justification: str, case_context: str) -> Dict:
    """Use RAG + LLM to validate buyer justification against policy."""
    policy_chunks = await retrieve_policy_context(
        f"{case_context} {justification}", n_results=3
    )
    
    policy_context = "\n\n".join([c["content"] for c in policy_chunks])
    
    system = """You are a procurement policy compliance agent. 
    Given a buyer's justification and relevant policy sections, determine if the justification is valid.
    Respond with JSON only: {"valid": true/false, "reasoning": "...", "policy_reference": "..."}"""
    
    prompt = f"""Policy context:\n{policy_context}\n\nBuyer justification:\n{justification}\n\nCase context:\n{case_context}"""

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={
                    "model": "llama3",
                    "prompt": prompt,
                    "system": system,
                    "stream": False,
                    "format": "json",
                }
            )
            result = json.loads(response.json().get("response", "{}"))
            return {
                "valid": result.get("valid", False),
                "reasoning": result.get("reasoning", ""),
                "policy_reference": result.get("policy_reference", ""),
                "policy_chunks": policy_chunks,
            }
    except Exception as e:
        return {"valid": False, "reasoning": f"Validation error: {e}", "policy_chunks": []}


async def chat_with_rag(question: str, history: list = None) -> str:
    """Answer procurement questions using RAG over cases and policies."""
    context_chunks = await retrieve_policy_context(question, n_results=4)
    context = "\n\n".join([c["content"] for c in context_chunks])
    
    system = """You are the Procurement Intelligence Assistant for an enterprise spend governance platform.
You have access to procurement policies and exception case data.
Answer questions clearly and concisely. Cite policy when relevant.
If you don't know something, say so rather than guessing."""

    prompt = f"Policy & Case Context:\n{context}\n\nQuestion: {question}" if context else question

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={
                    "model": "llama3",
                    "prompt": prompt,
                    "system": system,
                    "stream": False,
                }
            )
            return response.json().get("response", "I'm unable to answer that right now.")
    except Exception as e:
        return f"Chat service unavailable: {str(e)}"


def _chunk_text(text: str, chunk_size: int = 512, overlap: int = 64) -> List[str]:
    """Split text into overlapping chunks by word count."""
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i:i + chunk_size])
        chunks.append(chunk)
        i += chunk_size - overlap
    return chunks
