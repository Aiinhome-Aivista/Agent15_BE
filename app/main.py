from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer

from app.core.database import engine, Base, test_mysql_connection
from app.routers import auth, upload, dashboard, alerts, chat, rulebook

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

# Test raw MySQL connection on startup
test_mysql_connection()

# Create tables
Base.metadata.create_all(bind=engine)

# Run schema migration for periods column type
from sqlalchemy import text
try:
    with engine.connect() as conn:
        conn.execute(text("ALTER TABLE vendor_insights MODIFY COLUMN periods TEXT;"))
        conn.commit()
    print("[MIGRATION SUCCESS] Altered periods column type to TEXT in vendor_insights table.")
except Exception as e:
    print(f"[MIGRATION WARNING] Failed to alter periods column type: {e}")

app = FastAPI(title="SpendGuard AI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(dashboard.router)
app.include_router(alerts.router)
app.include_router(chat.router)
app.include_router(rulebook.router)

@app.get("/")
def read_root():
    return {"message": "Welcome to SpendGuard AI API"}
