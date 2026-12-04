from fastapi import APIRouter, File, UploadFile, Depends, HTTPException
from typing import List
import pandas as pd
import io
import json
from sqlalchemy.orm import Session
from datetime import datetime

from app.core.database import get_db
from app.models import models
from app.services.mistral_service import classify_csv_schema
from app.services.insights_service import update_all_vendor_analytics
from app.rule_engine.detector import run_all_rules

from app.services.graph_service import init_graph_db, add_vendor_node, add_po_node, add_invoice_node, generate_graph_summary, export_graph_to_html
from app.services.vector_service import ingest_to_vector_db

router = APIRouter(
    prefix="/api/upload",
    tags=["upload"]
)

@router.get("/")
def get_uploaded_files(db: Session = Depends(get_db)):
    files = db.query(models.UploadedFile).order_by(models.UploadedFile.id.desc()).all()
    result = []
    for f in files:
        result.append({
            "name": f.filename,
            "type": f.status or "CSV Upload",
            "time": f.upload_date.strftime("%Y-%m-%d %H:%M:%S") if f.upload_date else "Unknown",
            "status": "Active"
        })
    return result

@router.post("/")
async def upload_csvs(
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    print("\n" + "="*50)
    print(f"[INFO] RECEIVED MULTIPLE UPLOAD REQUEST: {len(files)} files")
    print("="*50)

    results = []
    
    # Initialize GraphDB
    try:
        graph_db = init_graph_db()
    except Exception as e:
        print(f"Error initializing GraphDB: {e}")
        graph_db = None

    for file in files:
        if not file.filename.endswith('.csv'):
            results.append({
                "filename": file.filename,
                "status": "error",
                "message": "Only CSV files are allowed."
            })
            continue

        try:
            # Read the file content
            contents = await file.read()
            
            # Parse CSV sample for Mistral
            df_sample = pd.read_csv(io.BytesIO(contents), encoding="latin1", nrows=5)
            headers = df_sample.columns.tolist()
            sample_rows = df_sample.where(pd.notnull(df_sample), None).to_dict(orient="records")

            # Call AI for Classification & Mapping
            print(f"[INFO] Classifying {file.filename} using Mistral AI...")
            ai_classification = await classify_csv_schema(headers, sample_rows)
            table_type = ai_classification.get("table_type")
            column_mapping = ai_classification.get("column_mapping", {})

            print(f"[INFO] AI Classified {file.filename} as: {table_type}")
            print(f"[INFO] Column Mapping: {column_mapping}")

            # Read full dataframe
            df = pd.read_csv(io.BytesIO(contents), encoding="latin1")
            df = df.where(pd.notnull(df), None)

            records_inserted = 0

            if table_type == "vendor_master":
                for _, row in df.iterrows():
                    v_name = row.get(column_mapping.get("vname"))
                    if not v_name:
                        continue
                    
                    # Check duplicate
                    existing = db.query(models.Vendor).filter_by(vname=v_name).first()
                    if existing:
                        continue

                    vendor = models.Vendor(
                        vname=v_name,
                        vaddress=row.get(column_mapping.get("vaddress")),
                        vcity=row.get(column_mapping.get("vcity")),
                        vstate=row.get(column_mapping.get("vstate")),
                        vPAN=row.get(column_mapping.get("vPAN")),
                        vGST=row.get(column_mapping.get("vGST"))
                    )
                    db.add(vendor)
                    records_inserted += 1
                    
                    if graph_db:
                        add_vendor_node(graph_db, v_name, {
                            "vaddress": row.get(column_mapping.get("vaddress")),
                            "vcity": row.get(column_mapping.get("vcity"))
                        })

            elif table_type == "requisitions":
                for _, row in df.iterrows():
                    mat = row.get(column_mapping.get("material"))
                    if not mat:
                        continue
                    
                    qty_val = row.get(column_mapping.get("qty"), 0)
                    try:
                        qty_val = int(qty_val) if qty_val is not None else 0
                    except:
                        qty_val = 0

                    req = models.Requisition(
                        material=mat,
                        materialtype=row.get(column_mapping.get("materialtype")),
                        qty=qty_val,
                        make=row.get(column_mapping.get("make"))
                    )
                    db.add(req)
                    records_inserted += 1

            elif table_type == "purchase_orders":
                for _, row in df.iterrows():
                    po_num = row.get(column_mapping.get("po_number"))
                    if not po_num:
                        continue
                    
                    # Check duplicate PO
                    existing = db.query(models.PurchaseOrder).filter_by(po_number=str(po_num)).first()
                    if existing:
                        continue

                    qty_val = row.get(column_mapping.get("qty"))
                    try:
                        qty_val = int(qty_val) if qty_val is not None and not pd.isna(qty_val) else 1
                    except:
                        qty_val = 1
                    
                    if qty_val <= 0:
                        qty_val = 1

                    try:
                        del_date = pd.to_datetime(row.get(column_mapping.get("delivery_date"))).date() if row.get(column_mapping.get("delivery_date")) else None
                    except:
                        del_date = None

                    po = models.PurchaseOrder(
                        po_number=str(po_num),
                        vendor_name=row.get(column_mapping.get("vendor_name")),
                        qty=qty_val,
                        delivery_date=del_date
                    )
                    db.add(po)
                    records_inserted += 1

                    if graph_db:
                        add_po_node(graph_db, str(po_num), {
                            "qty": qty_val
                        }, vendor_key=row.get(column_mapping.get("vendor_name")))

            elif table_type == "purchase_invoices":
                for _, row in df.iterrows():
                    inv_num = row.get(column_mapping.get("master"))
                    
                    # Robust vendor name extraction to avoid None or empty values
                    raw_vname = row.get(column_mapping.get("vname"))
                    vname = str(raw_vname).strip() if raw_vname and not pd.isna(raw_vname) else "Unknown Vendor"
                    
                    if not inv_num or pd.isna(inv_num):
                        continue

                    # Check or create vendor
                    vendor = db.query(models.Vendor).filter_by(vname=vname).first()
                    if not vendor:
                        vendor = models.Vendor(vname=vname)
                        db.add(vendor)
                        db.flush()

                    # Invoices master
                    invoice = db.query(models.PurchaseInvoice).filter_by(master=str(inv_num)).first()
                    
                    total_amt = row.get(column_mapping.get("total_amount"), 0)
                    try:
                        total_amt = float(total_amt) if total_amt is not None and not pd.isna(total_amt) else 0.0
                    except:
                        total_amt = 0.0

                    try:
                        inv_date = pd.to_datetime(row.get(column_mapping.get("invoice_date"))).date() if row.get(column_mapping.get("invoice_date")) else None
                    except:
                        inv_date = None

                    if not invoice:
                        invoice = models.PurchaseInvoice(
                            master=str(inv_num),
                            vname=vname,
                            invoice_date=inv_date,
                            total_amount=total_amt,
                            address=row.get(column_mapping.get("address"))
                        )
                        db.add(invoice)

                    # Invoice item transaction
                    qty_val = row.get(column_mapping.get("qty"))
                    try:
                        qty_val = int(qty_val) if qty_val is not None and not pd.isna(qty_val) else 1
                    except:
                        qty_val = 1
                    
                    if qty_val <= 0:
                        qty_val = 1

                    rate_val = row.get(column_mapping.get("rate"), 0.0)
                    try:
                        rate_val = float(rate_val) if rate_val is not None and not pd.isna(rate_val) else 0.0
                    except:
                        rate_val = 0.0

                    amount_val = row.get(column_mapping.get("amount"))
                    try:
                        amount_val = float(amount_val) if amount_val is not None and not pd.isna(amount_val) else 0.0
                    except:
                        amount_val = 0.0
                        
                    # Fallback to total invoice amount if item amount is 0.0/missing
                    if amount_val == 0.0 and total_amt > 0.0:
                        amount_val = total_amt

                    gst_val = row.get(column_mapping.get("gst"), 0.0)
                    try:
                        gst_val = float(gst_val) if gst_val is not None and not pd.isna(gst_val) else 0.0
                    except:
                        gst_val = 0.0

                    # Robust materials extraction to avoid None or empty values
                    material_val = row.get(column_mapping.get("materials"))
                    material_name = str(material_val).strip() if material_val and not pd.isna(material_val) else "General Goods"

                    tx = models.Transaction(
                        vname_id=vendor.id,
                        materials=material_name,
                        qty=qty_val,
                        rate=rate_val,
                        amount=amount_val,
                        gst=gst_val
                    )
                    db.add(tx)
                    records_inserted += 1

                    if graph_db:
                        add_invoice_node(graph_db, str(inv_num), {
                            "total_amount": total_amt,
                            "invoice_date": str(inv_date) if inv_date else None
                        }, vendor_key=vname, materials=row.get(column_mapping.get("materials")))

            # Save uploaded file record
            uploaded_file = models.UploadedFile(
                filename=file.filename,
                status=table_type or "Unclassified"
            )
            db.add(uploaded_file)
            db.commit()

            results.append({
                "filename": file.filename,
                "status": "success",
                "table_type": table_type,
                "records_inserted": records_inserted
            })

        except Exception as e:
            db.rollback()
            print(f"[ERROR] Error importing file {file.filename}: {e}")
            results.append({
                "filename": file.filename,
                "status": "error",
                "message": str(e)
            })

    # Generate Graph Summary and Ingest to VectorDB
    if graph_db:
        try:
            print("\n[INFO] Generating Graph Summary...")
            g_summary = generate_graph_summary(graph_db)
            print(g_summary)
            
            print("[INFO] Ingesting Summary to VectorDB (Chroma)...")
            ingest_to_vector_db(g_summary, metadata={"source": "graph_summary", "timestamp": datetime.now().isoformat()})
            
            print("[INFO] Exporting Relation Graph as HTML...")
            export_graph_to_html(graph_db)
        except Exception as e:
            print(f"[WARNING] Error generating graph/vector summary or exporting HTML: {e}")

    # Trigger anomaly engine and recompute vendor insights
    try:
        print("\n[INFO] Triggering Anomaly Detection Engine...")
        run_all_rules(db)
        
        print("\n[INFO] Recomputing Vendor Analytics & Insights...")
        await update_all_vendor_analytics(db)
    except Exception as e:
        print(f"[ERROR] Error after ingestion during updates: {e}")

    return {
        "status": "completed",
        "files": results
    }
