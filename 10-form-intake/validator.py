"""Local intake contract. A dispatch flag denotes simulation, with no external requests."""

import threading
import re
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Tuple, List, Optional

try:
    from idempotency_service import IdempotencyEngine, DEFAULT_DB_PATH
except ImportError:
    from .idempotency_service import IdempotencyEngine, DEFAULT_DB_PATH


class WordPressFormProcessor:
    """Deterministic processor for WordPress form webhook events with atomic SQLite idempotency."""

    EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    engine = None
    _lock = threading.Lock()

    @classmethod
    def _store(cls):
        with cls._lock:
            if cls.engine is None:
                cls.engine = IdempotencyEngine(db_path=DEFAULT_DB_PATH)
            return cls.engine

    @classmethod
    def reset_idempotency_store(cls) -> None:
        """Reset the SQLite idempotency database."""
        cls._store().reset()

    @classmethod
    def validate_payload(cls, raw_payload: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Validate inbound webhook payload, extract headers, and check honeypot."""
        invalid = dict(is_valid=False, is_bot=False, submission_id=None,
                       validation_errors=["Invalid form structure"])
        if not isinstance(raw_payload, dict) or (headers is not None and not isinstance(headers, dict)):
            return invalid
        headers = headers or {}
        raw = raw_payload.get("body", raw_payload) if isinstance(raw_payload.get("body"), dict) else raw_payload
        fields = raw.get("fields", raw)
        meta = raw.get("meta", raw_payload.get("meta", {}))
        submission_id = raw_payload.get("submission_id", raw.get("submission_id", f"gen_{int(datetime.now().timestamp())}"))

        if not isinstance(fields, dict) or not isinstance(meta, dict):
            return invalid
        for field in ("full_name", "company", "message", "email", "work_email", "phone",
                      "inquiry_type", "estimated_budget"):
            if field in fields and (not isinstance(fields[field], str) or len(fields[field]) > 4096):
                return invalid
        errors: List[str] = []
        is_bot = False

        # 1. Honeypot check
        honeypot_val = fields.get("_hp_fax_number", "")
        if honeypot_val and str(honeypot_val).strip():
            is_bot = True
            errors.append("Bot detected via honeypot trap")

        # 2. Mandatory Full Name
        full_name = str(fields.get("full_name", "")).strip()
        if not full_name:
            errors.append("Field 'full_name' is required")

        # 3. Mandatory Email with validation
        email = str(fields.get("work_email") or fields.get("email") or "").strip().lower()
        if not email:
            errors.append("Field 'work_email' is required")
        elif not cls.EMAIL_REGEX.match(email):
            errors.append("Field 'work_email' contains an invalid email format")

        # 4. Mandatory Message
        message = str(fields.get("message", "")).strip()
        if not message:
            errors.append("Field 'message' is required")

        identity = [email, full_name, message] + [
            fields.get(k, "").strip() for k in ("phone", "company", "inquiry_type", "estimated_budget")
        ]
        fingerprint_input = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        submission_hash = hashlib.sha256(fingerprint_input.encode("utf-8")).hexdigest()
        explicit_key = (headers.get("idempotency-key") or headers.get("Idempotency-Key")
                        or fields.get("idempotency_key") or raw.get("idempotency_key")
                        or raw_payload.get("idempotency_key"))
        if explicit_key is not None and (not isinstance(explicit_key, str)
                                         or not 1 <= len(explicit_key.strip()) <= 128):
            return invalid
        idempotency_key = explicit_key.strip() if explicit_key else submission_hash

        is_valid = (len(errors) == 0 and not is_bot)

        return {
            "is_valid": is_valid,
            "is_bot": is_bot,
            "validation_errors": errors,
            "submission_id": submission_id,
            "submission_hash": submission_hash,
            "idempotency_key": idempotency_key,
            "raw_fields": fields,
            "raw_meta": meta
        }

    @classmethod
    def normalize_lead(cls, validated_item: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize fields, standardize formats, and assign priority."""
        if not validated_item.get("is_valid"):
            raise ValueError(f"Cannot normalize invalid payload: {validated_item.get('validation_errors')}")

        fields = validated_item["raw_fields"]
        meta = validated_item["raw_meta"]
        submission_hash = validated_item["submission_hash"]
        idempotency_key = validated_item["idempotency_key"]

        # Clean Name
        raw_name = str(fields.get("full_name", "")).strip()
        clean_name = " ".join([word.capitalize() for word in raw_name.split()])

        # Clean Phone
        phone_raw = str(fields.get("phone", "")).strip()
        digits = re.sub(r"[^0-9+]", "", phone_raw)
        if len(digits) == 10 and not digits.startswith("+"):
            clean_phone = "+1" + digits
        else:
            clean_phone = digits

        # Priority Classification
        msg = str(fields.get("message", "")).lower()
        amount = re.search(r"\d+(?:\.\d+)?", fields.get("estimated_budget", "").replace(",", ""))
        budget_val = float(amount.group()) if amount else 0
        priority = "NORMAL"
        if budget_val >= 5000 or any(kw in msg for kw in ["urgent", "immediate", "asap", "critical"]):
            priority = "HIGH"

        tracking_id = "LEAD-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:24].upper()

        return {
            "tracking_id": tracking_id,
            "submission_id": validated_item["submission_id"],
            "fingerprint": submission_hash,
            "idempotency_key": idempotency_key,
            "payload_hash": submission_hash,
            "contact": {
                "full_name": clean_name,
                "email": str(fields.get("work_email") or fields.get("email", "")).strip().lower(),
                "phone": clean_phone,
                "company": str(fields.get("company", "Not specified")).strip()
            },
            "inquiry": {
                "type": fields.get("inquiry_type", "General"),
                "message": str(fields.get("message", "")).strip(),
                "priority": priority,
                "estimated_budget": fields.get("estimated_budget", "Unspecified")
            },
            "attribution": {
                "page_url": meta.get("page_url", "Unknown"),
                "utm_source": meta.get("utm_source", "direct"),
                "utm_medium": meta.get("utm_medium", "none"),
                "utm_campaign": meta.get("utm_campaign", "none"),
                "client_ip": meta.get("user_ip", "0.0.0.0"),
                "processed_at": datetime.now(timezone.utc).isoformat()
            }
        }

    @classmethod
    def process(
        cls,
        raw_payload: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None
    ) -> Tuple[int, Dict[str, Any]]:
        """Process payload through full pipeline and return (status_code, response_json)."""
        val_result = cls.validate_payload(raw_payload, headers=headers)

        if not val_result["is_valid"]:
            return 400, {
                "status": "error",
                "status_code": 400,
                "message": "Validation failed",
                "submission_id": val_result["submission_id"],
                "errors": val_result["validation_errors"]
            }

        normalized = cls.normalize_lead(val_result)
        idempotency_key = normalized["idempotency_key"]
        payload_hash = normalized["payload_hash"]
        tracking_id = normalized["tracking_id"]

        # Atomic claim via Idempotency Engine
        engine = cls._store()
        code, claim_res = engine.claim(
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            tracking_id=tracking_id,
            ttl_seconds=30
        )

        # Handle Conflict
        if code == 409 or claim_res.get("status") == "CONFLICT":
            return 409, {
                "status": "error",
                "status_code": 409,
                "error": claim_res.get("error", "Payload conflict"),
                "idempotency_key": idempotency_key
            }

        if code != 200 or claim_res.get("action") not in {"PROCEED", "IN_PROGRESS", "RETURN_EXISTING"}:
            return 503, {"status": "unavailable", "dispatched_to_crm": False}
        if claim_res["action"] == "IN_PROGRESS":
            return 202, {"status": "processing", "duplicate": True, "dispatched_to_crm": False,
                         "tracking_id": claim_res["tracking_id"], "status_code": 202}
        # Duplicate with committed result
        if claim_res.get("action") in ("RETURN_EXISTING", "IN_PROGRESS"):
            return 200, {
                "status": "success",
                "status_code": 200,
                "duplicate": True,
                "message": claim_res.get("message", "Duplicate submission acknowledged; existing record retained"),
                "tracking_id": claim_res.get("tracking_id", tracking_id),
                "priority": normalized["inquiry"]["priority"],
                "dispatched_to_crm": False,
                "lead_data": normalized
            }

        # Action is PROCEED: New submission
        owner_token = claim_res["owner_token"]
        
        # Complete idempotency record
        status, _ = engine.complete(
            idempotency_key=idempotency_key,
            owner_token=owner_token,
            response_payload={
                "status": "success",
                "tracking_id": tracking_id,
                "priority": normalized["inquiry"]["priority"]
            }
        )

        if status != 200:
            return 409 if status == 403 else 503, {"status": "unconfirmed", "dispatched_to_crm": False}
        return 200, {
            "status": "success",
            "status_code": 200,
            "duplicate": False,
            "message": "WordPress form submission successfully ingested and normalized",
            "tracking_id": tracking_id,
            "priority": normalized["inquiry"]["priority"],
            "dispatched_to_crm": True,
            "lead_data": normalized
        }
