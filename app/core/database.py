from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

# Raw MySQL Connector logic for direct database tests/connections
def test_mysql_connection():
    try:
        connection = mysql.connector.connect(
            host=os.getenv("MYSQL_HOST", "localhost"),
            port=int(os.getenv("MYSQL_PORT", 3306)),
            user=os.getenv("MYSQL_USER", "root"),
            password=os.getenv("MYSQL_PASSWORD", "password"),
            database=os.getenv("MYSQL_NAME", "spend_exception_db")
        )
        if connection.is_connected():
            print(f"[SUCCESS] Connected to MySQL database: {os.getenv('MYSQL_NAME')} via mysql-connector")
            connection.close()
    except Exception as e:
        print(f"[ERROR] Error connecting to MySQL: {e}")

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", "mysql+pymysql://root:password@localhost/spend_exception_db")

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def seed_database():
    from app.models import models
    from passlib.context import CryptContext
    
    db = SessionLocal()
    try:
        print("[SEEDING] Checking roles...")
        roles_data = [
            "Procurement Buyer",
            "Category Manager",
            "Procurement Controller / CPO",
            "Finance / Internal Audit"
        ]
        
        db_roles = {}
        for r_name in roles_data:
            role = db.query(models.Role).filter(models.Role.name == r_name).first()
            if not role:
                role = models.Role(name=r_name)
                db.add(role)
                db.flush()
                print(f"[SEEDING] Created role: {r_name}")
            db_roles[r_name] = role.id
            
        print("[SEEDING] Checking users...")
        pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        users_data = [
            {"username": "buyer@spend.ai", "password": "password", "role": "Procurement Buyer"},
            {"username": "manager@spend.ai", "password": "password", "role": "Category Manager"},
            {"username": "cpo@spend.ai", "password": "password", "role": "Procurement Controller / CPO"},
            {"username": "finance@spend.ai", "password": "password", "role": "Finance / Internal Audit"}
        ]
        
        for u_data in users_data:
            user = db.query(models.User).filter(models.User.username == u_data["username"]).first()
            if not user:
                hashed_pw = pwd_context.hash(u_data["password"])
                user = models.User(
                    username=u_data["username"],
                    password_hash=hashed_pw,
                    role_id=db_roles[u_data["role"]]
                )
                db.add(user)
                print(f"[SEEDING] Created user: {u_data['username']}")
                
        db.commit()
        print("[SEEDING] Completed seeding roles and users.")
    except Exception as e:
        db.rollback()
        print(f"[SEEDING ERROR] Database seeding failed: {e}")
    finally:
        db.close()

