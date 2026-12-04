from app.core.database import SessionLocal, engine
from sqlalchemy import text

def truncate_tables():
    db = SessionLocal()
    try:
        print("Cleaning database...")
        # Disable foreign key checks to allow truncation
        db.execute(text("SET FOREIGN_KEY_CHECKS=0;"))
        
        tables_to_truncate = [
            "uploaded_files",
            "vendors",
            "purchase_orders",
            "purchase_invoices",
            "transactions",
            "alerts",
            "requisitions",
            "analytics_summary"
        ]
        
        for table in tables_to_truncate:
            db.execute(text(f"TRUNCATE TABLE {table};"))
            print(f"Truncated {table}")
            
        db.execute(text("SET FOREIGN_KEY_CHECKS=1;"))
        db.commit()
        print("Database successfully wiped and ready for fresh start!")
    except Exception as e:
        print(f"Error: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    truncate_tables()
