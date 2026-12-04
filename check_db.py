from app.core.database import SessionLocal, seed_database
from app.models import models

def check_db():
    print("Running seed_database() manually...")
    seed_database()
    
    db = SessionLocal()
    try:
        roles = db.query(models.Role).all()
        print("--- ROLES ---")
        for r in roles:
            print(f"ID: {r.id}, Name: {r.name}")
            
        users = db.query(models.User).all()
        print("\n--- USERS ---")
        for u in users:
            print(f"ID: {u.id}, Username: {u.username}, Role ID: {u.role_id}")
    except Exception as e:
        print("Error checking db:", e)
    finally:
        db.close()

if __name__ == "__main__":
    check_db()
