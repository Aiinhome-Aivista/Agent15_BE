"""
Triage & Classification Agent
Uses Ollama (Llama 3) to classify anomalies into severity levels
and generate root cause + recommended action.
"""
import json
import httpx
from typing import Dict, Any
from app.core.config import settings


TRIAGE_SYSTEM_PROMPT = """You are a procurement governance AI agent for a large enterprise.
Your task is to classify spend anomalies by severity and provide actionable recommendations.

SEVERITY LEVELS:
- critical: >30% price deviation, or financial exposure >$100k, or clear policy violation
- high: 15-30% deviation, or exposure $50k-$100k, or repeated vendor issue
- medium: 10-15% deviation, or exposure $10k-$50k, or first occurrence
- low: borderline threshold breach, exposure <$10k, or easily explainable

Always respond with valid JSON only. No markdown, no explanation outside the JSON.
"""

TRIAGE_USER_TEMPLATE = """Analyze this procurement anomaly and classify it.

Anomaly Type: {anomaly_type}
Evidence: {evidence}

Respond with this exact JSON structure:
{{
  "severity": "critical|high|medium|low",
  "root_cause": "2-3 sentence explanation of likely root cause",
  "recommended_action": "specific action for the procurement buyer",
  "materiality": true|false,
  "confidence": 0.0-1.0
}}"""


async def triage_anomaly(anomaly: Dict[str, Any]) -> Dict[str, Any]:
    """Call Ollama to classify severity and generate reasoning."""
    prompt = TRIAGE_USER_TEMPLATE.format(
        anomaly_type=anomaly["anomaly_type"],
        evidence=json.dumps(anomaly["evidence"], indent=2)
    )

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                settings.MISTRAL_URL,
                headers={
                    "Authorization": f"Bearer {settings.MISTRAL_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.MODEL_NAME,
                    "messages": [
                        {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.2
                }
            )
            response.raise_for_status()
            result = response.json()
            raw_text = result["choices"][0]["message"]["content"]
            
            try:
                parsed = json.loads(raw_text)
                return {
                    "severity": parsed.get("severity", "medium"),
                    "root_cause": parsed.get("root_cause", "Unable to determine root cause."),
                    "recommended_action": parsed.get("recommended_action", "Review and provide justification."),
                    "materiality": parsed.get("materiality", True),
                    "confidence": parsed.get("confidence", 0.7),
                    "ai_reasoning": raw_text,
                }
            except json.JSONDecodeError:
                return _fallback_triage(anomaly)

    except Exception as e:
        print(f"Ollama triage error: {e}")
        return _fallback_triage(anomaly)


def _fallback_triage(anomaly: Dict) -> Dict:
    """Rule-based fallback when LLM is unavailable."""
    evidence = anomaly.get("evidence", {})
    anomaly_type = anomaly.get("anomaly_type", "")
    
    severity = "medium"
    if anomaly_type == "price_deviation":
        dev = abs(evidence.get("deviation_pct", 0))
        if dev > 30:
            severity = "critical"
        elif dev > 20:
            severity = "high"
        elif dev > 10:
            severity = "medium"
        else:
            severity = "low"
    elif anomaly_type == "duplicate_po":
        severity = "high"
    elif anomaly_type == "spend_spike":
        z = abs(evidence.get("z_score", 0))
        severity = "critical" if z > 4 else "high" if z > 3 else "medium"
    elif anomaly_type in ("po_ageing", "pr_ageing"):
        days_overdue = evidence.get("days_overdue", 0)
        severity = "high" if days_overdue > 30 else "medium"

    root_causes = {
        "price_deviation": "The purchase order amount deviates from the contracted price, indicating possible unauthorized pricing, contract non-compliance, or market price change.",
        "duplicate_po": "Multiple purchase orders detected with the same vendor and amount, indicating possible duplicate submission or split-PO to avoid approval thresholds.",
        "spend_spike": "Statistical analysis shows this PO amount is significantly above the expected spending pattern, indicating a potential spend spike.",
        "po_ageing": "Purchase order has exceeded the SLA without goods receipt confirmation, indicating delivery delay or receiving issue.",
        "pr_ageing": "Purchase requisition has not been converted to a PO within the SLA window, indicating procurement process delay.",
    }

    actions = {
        "price_deviation": "Request vendor to provide justification for price variance. Review contract terms and obtain revised invoice if unauthorized.",
        "duplicate_po": "Verify with requisitioner whether both POs are required. Cancel duplicate if confirmed. Investigate split-PO intent.",
        "spend_spike": "Request buyer justification for high-value purchase. Verify against budget allocation and approved vendor list.",
        "po_ageing": "Contact vendor to confirm delivery status. Update GR confirmation or escalate to logistics if delivery overdue.",
        "pr_ageing": "Review with procurement team why PO conversion is delayed. Escalate to category manager if blocked.",
    }

    return {
        "severity": severity,
        "root_cause": root_causes.get(anomaly_type, "Anomaly detected via automated procurement monitoring."),
        "recommended_action": actions.get(anomaly_type, "Review and provide justification."),
        "materiality": severity in ("critical", "high"),
        "confidence": 0.75,
        "ai_reasoning": f"Rule-based classification: {anomaly_type} → {severity}",
    }
