from sqlalchemy.orm import Session
from app.models import models
from sqlalchemy import func
import json
import requests
from datetime import datetime
from app.services.vector_service import query_vector_db
from app.core.config import settings

MISTRAL_API_KEY = settings.MISTRAL_API_KEY
MISTRAL_URL = settings.MISTRAL_URL
MODEL_NAME = settings.MODEL_NAME

def calculate_performance(volume, alerts_count, trend):
    if alerts_count > 2 or trend == "DOWN":
        return "Bad"
    elif alerts_count == 0 and volume > 0 and trend == "UP":
        return "Excellent"
    return "Stable"

async def generate_vendor_insight_ai(vname, category, volume, periods, materials, first_half, second_half, alerts_count):
    # Fetch context from VectorDB for this vendor
    context_docs = query_vector_db(vname, n_results=1)
    vector_context = context_docs[0] if context_docs else "No specific graph context found."

    prompt = f"""
    Analyze the trend for this vendor based on historical data and GraphDB relationship context.
    Vendor Name: {vname}
    Category: {category}
    Total Volume Supplied: {volume}
    Active Period: {periods}
    Materials Supplied: {materials}
    Past Spend: {first_half}
    Recent Spend: {second_half}
    Risk Alerts Count: {alerts_count}
    Graph Context: {vector_context}

    Based on this data, you must determine the sales trend and generate an insight.
    - trend must be exactly one of: "UPWARD", "DOWNWARD", or "STABLE".
    - insight must be a concise 1-2 sentence executive summary integrating the graph context.

    Respond ONLY with a valid JSON object containing exactly these keys: "trend", "insight". Do not include any other text.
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
        response = requests.post(MISTRAL_URL, headers=headers, json=payload, timeout=30)
        content = response.json()["choices"][0]["message"]["content"].strip()
        
        # Clean up potential markdown formatting
        if content.startswith("```json"):
            content = content[7:-3]
        elif content.startswith("```"):
            content = content[3:-3]
            
        data = json.loads(content.strip())
        trend = str(data.get("trend", "STABLE")).strip().upper()
        if trend == "UP":
            trend = "UPWARD"
        elif trend == "DOWN":
            trend = "DOWNWARD"
        elif trend not in ["UPWARD", "DOWNWARD", "STABLE"]:
            trend = "STABLE"
            
        insight = str(data.get("insight", "Active vendor."))
        perf = calculate_performance(volume, alerts_count, trend)
        return trend, perf, insight
    except Exception as e:
        print(f"Error generating insight for {vname}: {e}")
        return "STABLE", "Stable", f"Active vendor supplying {materials or 'materials'}."

async def update_all_vendor_analytics(db: Session):
    print("\n" + "="*50)
    print("[INFO] RECOMPUTING VENDOR ANALYTICS AND AI INSIGHTS...")
    
    vendors = db.query(models.Vendor).all()
    print(f"Found {len(vendors)} vendors to analyze.")
    
    for v in vendors:
        # Get transactions for this vendor
        txs = db.query(models.Transaction).filter(models.Transaction.vname_id == v.id).all()
        # Get POs for this vendor
        pos = db.query(models.PurchaseOrder).filter(models.PurchaseOrder.vendor_name == v.vname).all()
        
        # 1. Category Classification
        materials_list = list(set([tx.materials for tx in txs if tx.materials] + ["General"]))
        materials_str = ", ".join(materials_list[:5])
        
        category = "General Supply"
        m_lower = [m.lower() for m in materials_list]
        if any(x in m_lower for x in ["laptop", "computer", "keyboard", "mouse", "monitor", "software", "printer"]):
            category = "IT & Tech"
        elif any(x in m_lower for x in ["cement", "steel", "brick", "concrete", "pipe"]):
            category = "Raw Materials"
        elif any(x in m_lower for x in ["paper", "pen", "desk", "chair", "stapler"]):
            category = "Office Supplies"
        elif any(x in m_lower for x in ["shipping", "transport", "freight", "delivery"]):
            category = "Logistics"
        elif any(x in m_lower for x in ["food", "beverage", "catering"]):
            category = "Catering"
            
        # 2. Total Volume
        volume = sum([tx.qty for tx in txs if tx.qty] or [0]) + sum([po.qty for po in pos if po.qty] or [0])
        
        # 3. Active Periods
        invoice_dates = []
        for tx in txs:
            inv = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.vname == v.vname).first()
            if inv and inv.invoice_date:
                invoice_dates.append(inv.invoice_date)
        
        po_dates = [po.delivery_date for po in pos if po.delivery_date]
        all_dates = [d for d in (invoice_dates + po_dates) if d]
        
        if all_dates:
            min_date = min(all_dates)
            max_date = max(all_dates)
            start_str = min_date.strftime('%Y-%m-%d')
            end_str = max_date.strftime('%Y-%m-%d')
            
            # Find what was recently supplied
            recent_txs = sorted([tx for tx in txs if tx.materials], key=lambda x: x.id, reverse=True)
            recent_items = list(set([tx.materials for tx in recent_txs[:3]]))
            recent_str = ", ".join(recent_items) if recent_items else supply_history
            
            periods = f"This vendor ({v.vname}) has been supplying from {start_str} to {end_str}. Recent supply updates include {recent_str} as of {end_str}."
        else:
            periods = f"This vendor ({v.vname}) has no active transactions recorded."
            
        # 4. Prepare Historical Spend Data
        txs_sorted = sorted([tx for tx in txs if tx.amount], key=lambda x: x.id) 
        first_half = 0
        second_half = 0
        if len(txs_sorted) >= 2:
            mid = len(txs_sorted) // 2
            first_half = sum([tx.amount for tx in txs_sorted[:mid]])
            second_half = sum([tx.amount for tx in txs_sorted[mid:]])
        else:
            first_half = sum([tx.amount for tx in txs_sorted])
            second_half = first_half
            
        # 5. Get Alert Data
        alerts = db.query(models.Alert).filter(models.Alert.description.like(f"%{v.vname}%")).all()
        alerts_count = len(alerts)
        
        # 6. Supply History
        supply_history = ", ".join(list(set([tx.materials for tx in txs if tx.materials])))
        if not supply_history:
            supply_history = "No items supplied yet"
            
        # 7. Generate AI Insights (Trend, Performance, Insight text)
        print(f"Calling Mistral AI to analyze {v.vname}...")
        trend, performance, insights = await generate_vendor_insight_ai(
            v.vname, category, volume, periods, supply_history, first_half, second_half, alerts_count
        )
        
        # 8. Compile details JSON for modal
        past_supply = []
        present_supply = []
        if len(txs_sorted) >= 2:
            mid = len(txs_sorted) // 2
            past_supply = list(set([tx.materials for tx in txs_sorted[:mid] if tx.materials]))
            present_supply = list(set([tx.materials for tx in txs_sorted[mid:] if tx.materials]))
        else:
            past_supply = list(set([tx.materials for tx in txs_sorted if tx.materials]))
            present_supply = past_supply
            
        # Filter last 1 year data
        from datetime import date, timedelta
        one_year_ago = date.today() - timedelta(days=365)
        
        pos_filtered = [po for po in pos if po.delivery_date and po.delivery_date >= one_year_ago]
        if not pos_filtered:
            pos_filtered = pos
        pos_sorted = sorted(pos_filtered, key=lambda x: x.delivery_date if x.delivery_date else date.min, reverse=True)
        
        invs_query = db.query(models.PurchaseInvoice).filter(models.PurchaseInvoice.vname == v.vname)
        invs_filtered = invs_query.filter(models.PurchaseInvoice.invoice_date >= one_year_ago).all()
        if not invs_filtered:
            invs_filtered = invs_query.all()
        invs_sorted = sorted(invs_filtered, key=lambda x: x.invoice_date if x.invoice_date else date.min, reverse=True)

        # Calculate rate deviation for materials

        material_rates = {}
        for tx in txs:
            if tx.materials and tx.rate is not None:
                material_rates.setdefault(tx.materials, []).append((tx.id, float(tx.rate)))
                
        price_increases = []
        price_decreases = []
        for mat, rates in material_rates.items():
            if len(rates) >= 2:
                sorted_rates = sorted(rates, key=lambda x: x[0])
                past_rate = sorted_rates[0][1]
                recent_rate = sorted_rates[-1][1]
                if past_rate > 0:
                    diff_pct = ((recent_rate - past_rate) / past_rate) * 100
                    if diff_pct > 0:
                        price_increases.append(f"{mat}: +{diff_pct:.1f}% (₹{past_rate:.2f} → ₹{recent_rate:.2f})")
                    elif diff_pct < 0:
                        price_decreases.append(f"{mat}: {diff_pct:.1f}% (₹{past_rate:.2f} → ₹{recent_rate:.2f})")
                        
        deviation_insight = "Price changes analyzed."

        details = {
            "vaddress": v.vaddress or "Not available",
            "vcity": v.vcity or "Not available",
            "vstate": v.vstate or "Not available",
            "vPAN": v.vPAN or "Not available",
            "vGST": v.vGST or "Not available",
            "price_increases": price_increases,
            "price_decreases": price_decreases,
            "past_supply": past_supply or ["None"],
            "present_supply": present_supply or ["None"],
            "sales_trend_pct": 10 if trend == "UPWARD" else (-10 if trend == "DOWNWARD" else 0),
            "alerts_count": alerts_count,
            "deviation": deviation_insight,
            "recent_orders": [
                {"po_number": po.po_number, "qty": po.qty, "date": po.delivery_date.strftime("%Y-%m-%d") if po.delivery_date else "N/A"}
                for po in pos_sorted[:50]
            ],
            "recent_invoices": [
                {"invoice_no": inv.master, "amount": float(inv.total_amount or 0), "date": inv.invoice_date.strftime("%Y-%m-%d") if inv.invoice_date else "N/A"}
                for inv in invs_sorted[:50]
            ]
        }
        
        # Upsert VendorInsight record
        insight_record = db.query(models.VendorInsight).filter(models.VendorInsight.vname == v.vname).first()
        if not insight_record:
            insight_record = models.VendorInsight(vname=v.vname)
            db.add(insight_record)
            
        insight_record.category = category
        insight_record.supply_history = supply_history
        insight_record.volume = volume
        insight_record.periods = periods
        insight_record.trend = trend
        insight_record.performance = performance
        insight_record.insights = insights
        insight_record.details_json = json.dumps(details)
        
        db.commit() # Commit inside the loop so records save incrementally!
        
    print("[INFO] Vendor analytics recomputed successfully.")
    print("="*50 + "\n")
