"""
Data Ingestion Service
Parses CSV/XLSX files and stores normalized PO data.
"""
import pandas as pd
import uuid
from datetime import datetime, date
from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select


async def ingest_file(db: AsyncSession, file_path: str, file_id: str) -> Dict[str, Any]:
    """Parse and store PO data from CSV or XLSX."""
    from app.models import PurchaseOrder, Vendor, UploadedFile
    
    try:
        print("STARTING FILE READ")

        if file_path.endswith(".xlsx"):
            df = pd.read_excel(file_path)
        else:
            df = pd.read_csv(
                file_path,
                encoding="latin1",
                engine="python",
                on_bad_lines="skip",
                nrows=1000
            )

        print("FILE READ SUCCESS")
        print("ROWS:", len(df))
        print("COLUMNS:", df.columns.tolist())
        print(df.head())

    except Exception as e:
        print("FILE READ ERROR")
        print(str(e))
        raise ValueError(f"Failed to parse file: {e}")

    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    
    # Map common column name variants
    col_map = {
        "po_number": ["po_number", "po_no", "po_id", "purchase_order_number", "order_number"],
        "vendor": ["vendor", "vendor_name", "supplier", "supplier_name"],
        "amount": ["amount", "total_amount", "po_amount", "value", "total_value"],
        "contract_price": ["contract_price", "agreed_price", "baseline_price", "catalog_price"],
        "currency": ["currency", "ccy"],
        "status": ["status", "po_status"],
        "department": ["department", "dept", "cost_center"],
        "description": ["description", "item_description", "goods_description"],
        "created_at": ["created_at", "po_date", "order_date", "date"],
        "ageing_days": ["ageing_days", "ageing", "days_open", "open_days"],
        "goods_received": ["goods_received", "gr_confirmed", "received"],
    }

    def get_col(df, variants):
        for v in variants:
            if v in df.columns:
                return v
        return None

    rows_stored = 0
    errors = []

    for _, row in df.iterrows():
        try:
            vendor_name = str(row.get(get_col(df, col_map["vendor"]) or "vendor", "Unknown")).strip()
            if not vendor_name or vendor_name == "nan":
                vendor_name = "Unknown Vendor"

            # Get or create vendor
            result = await db.execute(select(Vendor).where(Vendor.name == vendor_name))
            vendor = result.scalar_one_or_none()
            if not vendor:
                vendor = Vendor(name=vendor_name, category=str(row.get("category", "General")).strip())
                db.add(vendor)
                await db.flush()

            amount_col = get_col(df, col_map["amount"])
            amount = float(row.get(amount_col, 0)) if amount_col else 0.0

            contract_col = get_col(df, col_map["contract_price"])
            contract_price = float(row.get(contract_col, amount)) if contract_col else amount

            ageing_col = get_col(df, col_map["ageing_days"])
            ageing_days = int(row.get(ageing_col, 0)) if ageing_col else 0

            gr_col = get_col(df, col_map["goods_received"])
            goods_received = bool(row.get(gr_col, False)) if gr_col else False

            po_num_col = get_col(df, col_map["po_number"])
            po_number = str(row.get(po_num_col, str(uuid.uuid4())[:8])).strip() if po_num_col else str(uuid.uuid4())[:8]

            # Check for duplicate PO number
            existing = await db.execute(select(PurchaseOrder).where(PurchaseOrder.po_number == po_number))
            if existing.scalar_one_or_none():
                po_number = f"{po_number}-{str(uuid.uuid4())[:4]}"

            deviation_pct = ((amount - contract_price) / contract_price * 100) if contract_price > 0 else 0

            po = PurchaseOrder(
                po_number=po_number,
                vendor_id=vendor.id,
                amount=amount,
                contract_price=contract_price,
                deviation_pct=round(deviation_pct, 2),
                currency=str(row.get(get_col(df, col_map["currency"]) or "currency", "USD")).strip()[:3],
                status=str(row.get(get_col(df, col_map["status"]) or "status", "open")).strip().lower(),
                ageing_days=ageing_days,
                goods_received=goods_received,
                description=str(row.get(get_col(df, col_map["description"]) or "description", "")).strip(),
                department=str(row.get(get_col(df, col_map["department"]) or "department", "")).strip(),
                file_id=file_id,
            )
            db.add(po)
            
            # Update vendor spend
            vendor.total_spend = float(vendor.total_spend or 0) + amount
            
            rows_stored += 1

        except Exception as e:
            errors.append(str(e))
            continue

    # Update file row count
    result = await db.execute(select(__import__("app.models", fromlist=["UploadedFile"]).UploadedFile).where(
        __import__("app.models", fromlist=["UploadedFile"]).UploadedFile.id == file_id
    ))
    uploaded_file = result.scalar_one_or_none()
    if uploaded_file:
        uploaded_file.row_count = rows_stored

    await db.commit()

    return {"rows_stored": rows_stored, "errors": errors[:5]}
