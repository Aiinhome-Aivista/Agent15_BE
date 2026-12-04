from app.core.database import SessionLocal
from app.models import models

def print_details():
    db = SessionLocal()
    try:
        print("VENDORS:")
        vendors = db.query(models.Vendor).limit(5).all()
        for v in vendors:
            print(v.id, v.vname, v.vcity)
        print("\nALERTS:")
        alerts = db.query(models.Alert).limit(5).all()
        for a in alerts:
            print(a.id, a.type, a.description[:50], a.status)
    except Exception as e:
        print("Error:", e)
    finally:
        db.close()

if __name__ == "__main__":
    print_details()
