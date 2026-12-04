from app.core.database import engine
from app.models import models

print("Creating new tables...")
models.Base.metadata.create_all(bind=engine)
print("Done.")
