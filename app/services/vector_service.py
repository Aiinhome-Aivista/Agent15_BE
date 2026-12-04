import os
import chromadb
from chromadb.config import Settings
import uuid

# Use a persistent local directory for ChromaDB
CHROMA_PERSIST_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chroma_data")

# Initialize ChromaDB client
try:
    chroma_client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
except Exception as e:
    print(f"Error initializing ChromaDB: {e}")
    chroma_client = None

def get_chroma_collection(name="procurement_docs"):
    if not chroma_client:
        return None
    try:
        # get_or_create_collection uses default sentence-transformers model (all-MiniLM-L6-v2)
        collection = chroma_client.get_or_create_collection(name=name)
        return collection
    except Exception as e:
        print(f"Error getting Chroma collection: {e}")
        return None

def ingest_to_vector_db(text_content, metadata=None):
    collection = get_chroma_collection()
    if not collection:
        return "ChromaDB not initialized"
    
    doc_id = str(uuid.uuid4())
    try:
        collection.add(
            documents=[text_content],
            metadatas=[metadata or {}],
            ids=[doc_id]
        )
        return doc_id
    except Exception as e:
        print(f"Error ingesting to VectorDB: {e}")
        return None

def generate_vector_summary():
    collection = get_chroma_collection()
    if not collection:
        return "VectorDB unavailable."
    count = collection.count()
    return f"Vector Database holds {count} document chunks."

def query_vector_db(query_text, n_results=3):
    collection = get_chroma_collection()
    if not collection:
        return []
    try:
        results = collection.query(
            query_texts=[query_text],
            n_results=n_results
        )
        if results and results.get("documents") and len(results["documents"]) > 0:
            return results["documents"][0]
        return []
    except Exception as e:
        print(f"Error querying VectorDB: {e}")
        return []

def delete_from_vector_db(doc_ids: list):
    collection = get_chroma_collection()
    if not collection:
        return False
    try:
        collection.delete(ids=doc_ids)
        return True
    except Exception as e:
        print(f"Error deleting from VectorDB: {e}")
        return False

