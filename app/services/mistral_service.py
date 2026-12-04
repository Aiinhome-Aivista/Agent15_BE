import requests
import json
from app.core.config import settings

MISTRAL_API_KEY = settings.MISTRAL_API_KEY
MISTRAL_URL = settings.MISTRAL_URL
MODEL_NAME = settings.MODEL_NAME

async def analyze_anomaly(anomaly_data):
    prompt = f"""
    Analyze this procurement anomaly.

    Data:
    {anomaly_data}

    Give:
    1. Risk Summary
    2. Root Cause
    3. Severity
    4. Recommendation
    """

    payload = {
        "model": MODEL_NAME,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2
    }
    headers = {
        "Authorization": f"Bearer {MISTRAL_API_KEY}",
        "Content-Type": "application/json"
    }

    try:
        response = requests.post(MISTRAL_URL, headers=headers, json=payload, timeout=20)
        return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"Error in analyze_anomaly: {e}")
        return "Failed to analyze anomaly via AI."

def fallback_classify(headers):
    h_lower = [h.lower() for h in headers]
    
    # 1. vendor_master
    if any(k in h_lower for k in ["pan", "gst", "vpan", "vgst", "vaddress"]):
        mapping = {}
        for db_c in ["vname", "vaddress", "vcity", "vstate", "vPAN", "vGST"]:
            for h in headers:
                if h.lower() in [db_c.lower(), f"vendor_{db_c.lower()}", db_c.lower().replace("v", ""), "address" if db_c == "vaddress" else ""]:
                    mapping[db_c] = h
        return {"table_type": "vendor_master", "confidence": 0.5, "column_mapping": mapping}
        
    # 2. purchase_invoices
    if any(k in h_lower for k in ["invoice", "billed", "rate", "amount", "total_amount"]):
        mapping = {}
        for db_c in ["master", "vname", "invoice_date", "total_amount", "address", "materials", "qty", "rate", "amount", "gst"]:
            for h in headers:
                norm_h = h.lower().replace("_", "").replace(" ", "")
                norm_db = db_c.lower().replace("_", "").replace(" ", "")
                if norm_h in [
                    norm_db, 
                    "vendorname" if db_c == "vname" else "", 
                    "invoicenumber" if db_c == "master" else "", 
                    "invoicedate" if db_c == "invoice_date" else "", 
                    "billedamount" if db_c == "total_amount" else "",
                    "description" if db_c == "materials" else "",
                    "item" if db_c == "materials" else "",
                    "product" if db_c == "materials" else "",
                    "itemdescription" if db_c == "materials" else "",
                    "quantity" if db_c == "qty" else "",
                    "volume" if db_c == "qty" else "",
                    "qnty" if db_c == "qty" else "",
                    "count" if db_c == "qty" else ""
                ]:
                    mapping[db_c] = h
        return {"table_type": "purchase_invoices", "confidence": 0.5, "column_mapping": mapping}
        
    # 3. purchase_orders
    if any(k in h_lower for k in ["po_number", "po_no", "purchase_order"]):
        mapping = {}
        for db_c in ["po_number", "vendor_name", "qty", "delivery_date"]:
            for h in headers:
                norm_h = h.lower().replace("_", "")
                norm_db = db_c.lower().replace("_", "")
                if norm_h in [
                    norm_db, 
                    "vendor" if db_c == "vendor_name" else "", 
                    "quantity" if db_c == "qty" else "",
                    "volume" if db_c == "qty" else "",
                    "qnty" if db_c == "qty" else "",
                    "orderedqty" if db_c == "qty" else "",
                    "count" if db_c == "qty" else ""
                ]:
                    mapping[db_c] = h
        return {"table_type": "purchase_orders", "confidence": 0.5, "column_mapping": mapping}
        
    # 4. requisitions
    mapping = {}
    for db_c in ["material", "materialtype", "qty", "make"]:
        for h in headers:
            if h.lower() in [db_c.lower(), "quantity" if db_c == "qty" else ""]:
                mapping[db_c] = h
    return {"table_type": "requisitions", "confidence": 0.5, "column_mapping": mapping}

async def classify_csv_schema(headers, sample_rows):
    prompt = f"""
You are a database classification AI. Analyze the following CSV column headers and a sample of rows from an uploaded file.
Determine which of the following 4 schemas it matches best:

1. "vendor_master": Stores supplier profiles.
   Expected fields: vendor name (vname), address (vaddress), city (vcity), state (vstate), PAN (vPAN), GST (vGST).
2. "requisitions": Stores material requisitions.
   Expected fields: material description (material), type (materialtype), quantity (qty), manufacturer/make (make).
3. "purchase_orders": Stores purchase orders.
   Expected fields: PO number (po_number), vendor name (vendor_name), quantity (qty), expected delivery date (delivery_date).
4. "purchase_invoices": Stores purchase invoices and transactions.
   Expected fields: invoice number/id (master), vendor name (vname), invoice date (date/invoice_date), total amount (total_amount), vendor address (address), materials description (materials/material), quantity (qty), rate/price (rate), amount (amount), gst (gst).

Here are the CSV headers:
{headers}

Here is a sample of rows:
{sample_rows}

Respond ONLY with a valid JSON object containing:
{{
  "table_type": "vendor_master" | "requisitions" | "purchase_orders" | "purchase_invoices",
  "confidence": 0.0 to 1.0,
  "column_mapping": {{
      "db_column": "csv_column"
  }}
}}

Rules:
1. ONLY return the JSON object. Do not include markdown code block syntax (like ```json) or explanation text.
2. In the column_mapping, map the database column names (listed below) to the exact case-sensitive CSV header names.
- DB columns for "vendor_master": vname, vaddress, vcity, vstate, vPAN, vGST
- DB columns for "requisitions": material, materialtype, qty, make
- DB columns for "purchase_orders": po_number, vendor_name, qty, delivery_date
- DB columns for "purchase_invoices": master, vname, invoice_date, total_amount, address, materials, qty, rate, amount, gst
"""
    payload = {
        "model": MODEL_NAME,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2
    }
    req_headers = {
        "Authorization": f"Bearer {MISTRAL_API_KEY}",
        "Content-Type": "application/json"
    }
    try:
        response = requests.post(MISTRAL_URL, headers=req_headers, json=payload, timeout=25)
        response_text = response.json()["choices"][0]["message"]["content"].strip()
        print("Mistral raw classification response:", response_text)
        
        # Clean response if LLM added markdown formatting
        if response_text.startswith("```"):
            lines = response_text.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines[-1].startswith("```"):
                lines = lines[:-1]
            response_text = "\n".join(lines).strip()
            
        data = json.loads(response_text)
        # Verify it has required keys
        if "table_type" in data and "column_mapping" in data:
            return data
        raise ValueError("Missing keys in LLM output")
    except Exception as e:
        print(f"Error classifying schema with Mistral: {e}. Falling back to rule-based classification.")
        return fallback_classify(headers)