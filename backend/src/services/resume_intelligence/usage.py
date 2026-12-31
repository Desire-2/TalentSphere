"""Resume Intelligence usage ledger and entitlement enforcement.

The ledger is separate from Career Studio's package generation entitlements:
active paid subscribers (via the existing Career subscription table) are
unlimited, free accounts have monthly allowances, and purely deterministic
actions (accept/reject, manual edits, recalculation, exports, versions) never
consume quota.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy.exc import IntegrityError

from src.config.resume_intelligence import RI_FREE_LIMITS
from src.models.resume_intelligence import ResumeUsage
from src.models.user import db
from src.services.career_agent.entitlements import CareerEntitlementService

FEATURES = ("match_report", "optimization_ai", "cover_letter")
FEATURE_LABELS = {
    "match_report": "Match reports",
    "optimization_ai": "AI optimization enrichments",
    "cover_letter": "Cover letters",
}


class ResumeEntitlementError(PermissionError):
    def __init__(self, message: str, *, code: str = "RI_ENTITLEMENT_REQUIRED", usage: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.usage = usage or {}


class ResumeUsageService:
    @staticmethod
    def period_key(now: Optional[datetime] = None) -> str:
        now = now or datetime.utcnow()
        return f"{now.year:04d}-{now.month:02d}"

    @staticmethod
    def active_subscription(user_id: int):
        try:
            return CareerEntitlementService._active_subscription(user_id)
        except Exception:
            db.session.rollback()
            return None

    @classmethod
    def _used_map(cls, user_id: int, period: str) -> Dict[str, int]:
        rows = ResumeUsage.query.filter_by(user_id=user_id, period_key=period).all()
        return {row.feature: int(row.used or 0) for row in rows}

    @classmethod
    def summary(cls, user_id: int) -> Dict[str, Any]:
        period = cls.period_key()
        subscription = cls.active_subscription(user_id)
        unlimited = subscription is not None
        used_map = cls._used_map(user_id, period)
        usage: Dict[str, Dict[str, Any]] = {}
        for feature in FEATURES:
            limit = RI_FREE_LIMITS[feature]
            used = used_map.get(feature, 0)
            usage[feature] = {
                "label": FEATURE_LABELS[feature],
                "used": used,
                "limit": None if unlimited else limit,
                "remaining": None if unlimited else max(0, limit - used),
                "unlimited": unlimited,
            }
        sub_payload = subscription.to_dict() if subscription and hasattr(subscription, "to_dict") else None
        return {
            "period_key": period,
            "plan_tier": "PREMIUM" if unlimited else "FREE",
            "unlimited": unlimited,
            "active_subscription": sub_payload,
            "limits": dict(RI_FREE_LIMITS),
            "usage": usage,
            "notes": [
                "Matching and live recalculation are deterministic and never call an AI provider.",
                "Accepting or rejecting suggestions, manual edits, saving versions and exporting documents never consume quota.",
                "AI optimization enrichments only count when an AI provider is actually configured and returns suggestions.",
            ],
        }

    @classmethod
    def check(cls, user_id: int, feature: str, *, consume: bool = True) -> Dict[str, Any]:
        if feature not in RI_FREE_LIMITS:
            raise ValueError(f"Unknown Resume Intelligence feature: {feature}")
        period = cls.period_key()
        subscription = cls.active_subscription(user_id)
        unlimited = subscription is not None
        limit = RI_FREE_LIMITS[feature]
        row: Optional[ResumeUsage] = ResumeUsage.query.filter_by(
            user_id=user_id, feature=feature, period_key=period
        ).first()
        used = int(row.used or 0) if row else 0
        if not unlimited and used >= limit:
            summary = cls.summary(user_id)
            raise ResumeEntitlementError(
                f"You have used all {limit} free {FEATURE_LABELS[feature].lower()} this month. "
                "Upgrade to a paid plan for unlimited access, or continue with the deterministic tools that do not use quota.",
                code="RI_ENTITLEMENT_REQUIRED",
                usage=summary,
            )
        if consume and not unlimited:
            if row is None:
                row = ResumeUsage(user_id=user_id, feature=feature, period_key=period, used=0)
                db.session.add(row)
            row.used = int(row.used or 0) + 1
            try:
                db.session.commit()
            except IntegrityError:
                # Concurrent request created the row first: retry the increment atomically.
                db.session.rollback()
                row = ResumeUsage.query.filter_by(user_id=user_id, feature=feature, period_key=period).first()
                if row is None:
                    row = ResumeUsage(user_id=user_id, feature=feature, period_key=period, used=0)
                    db.session.add(row)
                row.used = int(row.used or 0) + 1
                db.session.commit()
            used += 1
        return {
            "feature": feature,
            "period_key": period,
            "unlimited": unlimited,
            "limit": None if unlimited else limit,
            "used": used,
            "remaining": None if unlimited else max(0, limit - used),
        }

    @classmethod
    def refund(cls, user_id: int, feature: str) -> None:
        """Give back a consumed unit when the guarded operation failed."""
        period = cls.period_key()
        if cls.active_subscription(user_id) is not None:
            return
        row = ResumeUsage.query.filter_by(user_id=user_id, feature=feature, period_key=period).first()
        if row and int(row.used or 0) > 0:
            row.used = int(row.used or 0) - 1
            db.session.commit()
