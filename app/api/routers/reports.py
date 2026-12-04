from fastapi import APIRouter

router = APIRouter()

@router.get("/")
async def list_reports():
    return []

@router.post("/generate")
async def generate_report(body: dict):
    return {"report_id": "mock", "status": "generating"}
