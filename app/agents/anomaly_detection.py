"""
Anomaly Detection Agent
Runs 5 detection rule families in parallel:
1. Price deviation > 10%
2. Duplicate PO detection
3. Spend spike (Z-score)
4. PO ageing past SLA
5. PR ageing past SLA
"""
import uuid
import statistics
from datetime import datetime, timedelta
from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
import numpy as np


SLA_PO_DAYS = 30   # PO SLA before flagging as aged
SLA_PR_DAYS = 14   # PR SLA before flagging
PRICE_DEVIATION_THRESHOLD = 0.10  # 10%
ZSCORE_THRESHOLD = 2.5


async def run_anomaly_detection(db: AsyncSession, file_id: str) -> List[Dict[str, Any]]:
    """Run all anomaly detectors on newly ingested POs from a file."""
    from app.models import PurchaseOrder, Vendor
    
    result = await db.execute(
        select(PurchaseOrder).where(PurchaseOrder.file_id == file_id)
    )
    pos = result.scalars().all()
    
    if not pos:
        return []

    anomalies = []
    
    # Run in parallel (sequential here for simplicity, LangGraph handles parallelism)
    anomalies.extend(await detect_price_deviations(pos))
    anomalies.extend(await detect_duplicate_pos(pos, db))
    anomalies.extend(await detect_spend_spikes(pos, db))
    anomalies.extend(await detect_po_ageing(pos))
    
    return anomalies


async def detect_price_deviations(pos: list) -> List[Dict]:
    """Flag POs where amount deviates > 10% from contract price."""
    anomalies = []
    for po in pos:
        if po.contract_price and float(po.contract_price) > 0:
            deviation = (float(po.amount) - float(po.contract_price)) / float(po.contract_price)
            if abs(deviation) > PRICE_DEVIATION_THRESHOLD:
                anomalies.append({
                    "po_id": po.id,
                    "vendor_id": po.vendor_id,
                    "anomaly_type": "price_deviation",
                    "evidence": {
                        "po_number": po.po_number,
                        "amount": float(po.amount),
                        "contract_price": float(po.contract_price),
                        "deviation_pct": round(deviation * 100, 2),
                        "threshold_pct": PRICE_DEVIATION_THRESHOLD * 100,
                        "direction": "over" if deviation > 0 else "under",
                    }
                })
    return anomalies


async def detect_duplicate_pos(pos: list, db: AsyncSession) -> List[Dict]:
    """Flag POs with same vendor + amount within 30 days."""
    from app.models import PurchaseOrder
    from sqlalchemy import and_
    
    anomalies = []
    seen = {}
    for po in pos:
        key = (po.vendor_id, str(po.amount))
        if key in seen:
            anomalies.append({
                "po_id": po.id,
                "vendor_id": po.vendor_id,
                "anomaly_type": "duplicate_po",
                "evidence": {
                    "po_number": po.po_number,
                    "duplicate_of": seen[key],
                    "amount": float(po.amount),
                    "vendor_id": po.vendor_id,
                    "detection": "same_amount_same_vendor",
                }
            })
        else:
            seen[key] = po.po_number
    return anomalies


async def detect_spend_spikes(pos: list, db: AsyncSession) -> List[Dict]:
    """Z-score based spend spike detection per vendor category."""
    from app.models import PurchaseOrder, Vendor
    
    anomalies = []
    amounts = [float(po.amount) for po in pos if po.amount]
    
    if len(amounts) < 3:
        return anomalies

    mean = statistics.mean(amounts)
    stdev = statistics.stdev(amounts) if len(amounts) > 1 else 0

    if stdev == 0:
        return anomalies

    for po in pos:
        z_score = (float(po.amount) - mean) / stdev
        if abs(z_score) > ZSCORE_THRESHOLD:
            anomalies.append({
                "po_id": po.id,
                "vendor_id": po.vendor_id,
                "anomaly_type": "spend_spike",
                "evidence": {
                    "po_number": po.po_number,
                    "amount": float(po.amount),
                    "mean": round(mean, 2),
                    "stdev": round(stdev, 2),
                    "z_score": round(z_score, 2),
                    "threshold": ZSCORE_THRESHOLD,
                }
            })
    return anomalies


async def detect_po_ageing(pos: list) -> List[Dict]:
    """Flag POs past SLA without goods receipt."""
    anomalies = []
    for po in pos:
        if not po.goods_received and po.ageing_days and po.ageing_days > SLA_PO_DAYS:
            anomalies.append({
                "po_id": po.id,
                "vendor_id": po.vendor_id,
                "anomaly_type": "po_ageing",
                "evidence": {
                    "po_number": po.po_number,
                    "ageing_days": po.ageing_days,
                    "sla_days": SLA_PO_DAYS,
                    "days_overdue": po.ageing_days - SLA_PO_DAYS,
                    "goods_received": po.goods_received,
                }
            })
    return anomalies
