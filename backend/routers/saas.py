"""
Commercial SaaS API Router (YTBER Phase 10).

Endpoints:
- POST /api/v1/saas/auth/register
- POST /api/v1/saas/auth/login
- POST /api/v1/saas/auth/password-reset/request
- POST /api/v1/saas/auth/password-reset/confirm
- GET  /api/v1/saas/plans
- GET  /api/v1/saas/subscription
- POST /api/v1/saas/subscription/cancel
- GET  /api/v1/saas/usage
- GET  /api/v1/saas/invoices
- POST /api/v1/saas/billing/webhook (HMAC-SHA256 verified)
- GET  /api/v1/saas/observability/metrics
"""

from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import get_db
from backend.core.security import get_current_user_id
from backend.models.db_models import InvoiceModel
from backend.services.saas_service import (
    PLAN_CATALOG,
    SaaSPlatformService,
    ObservabilityTracker,
)

router = APIRouter(prefix="/api/v1/saas", tags=["Commercial SaaS, Billing & Quotas"])


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=8)
    display_name: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class PasswordResetRequest(BaseModel):
    email: str


class PasswordResetConfirmRequest(BaseModel):
    email: str
    reset_token: str
    new_password: str = Field(..., min_length=8)


class CancelSubscriptionRequest(BaseModel):
    immediate: bool = False


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
async def register_account(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, sub = await SaaSPlatformService.register_user(db, req.email, req.password, req.display_name)
        return {
            "user_id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "plan_tier": sub.plan_tier,
            "status": sub.status,
        }
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/auth/login")
async def login_account(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, access_token = await SaaSPlatformService.authenticate_user(db, req.email, req.password)
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user_id": user.id,
            "email": user.email,
            "display_name": user.display_name,
        }
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))


@router.post("/auth/password-reset/request")
async def request_password_reset(req: PasswordResetRequest, db: AsyncSession = Depends(get_db)):
    # Always return generic 200 to prevent email enumeration
    await SaaSPlatformService.create_password_reset_token(db, req.email)
    return {"status": "accepted", "message": "If an account exists for this email, a password reset link has been issued."}


@router.post("/auth/password-reset/confirm")
async def confirm_password_reset(req: PasswordResetConfirmRequest, db: AsyncSession = Depends(get_db)):
    try:
        ok = await SaaSPlatformService.complete_password_reset(db, req.email, req.reset_token, req.new_password)
        if not ok:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired password reset token.")
        return {"status": "password_updated"}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/plans")
async def list_plans():
    return {"plans": list(PLAN_CATALOG.values())}


@router.get("/subscription")
async def get_my_subscription(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    sub = await SaaSPlatformService.get_or_create_subscription(db, user_id)
    effective = SaaSPlatformService.get_effective_plan(sub)
    return {
        "subscription_id": sub.id,
        "user_id": sub.user_id,
        "plan_tier": sub.plan_tier,
        "effective_plan": effective,
        "status": sub.status,
        "current_period_start": sub.current_period_start,
        "current_period_end": sub.current_period_end,
        "cancel_at_period_end": sub.cancel_at_period_end,
    }


@router.post("/subscription/cancel")
async def cancel_my_subscription(
    req: CancelSubscriptionRequest,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    sub = await SaaSPlatformService.cancel_subscription(db, user_id, immediate=req.immediate)
    return {
        "subscription_id": sub.id,
        "status": sub.status,
        "cancel_at_period_end": sub.cancel_at_period_end,
        "current_period_end": sub.current_period_end,
    }


@router.get("/usage")
async def get_my_usage(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    sub = await SaaSPlatformService.get_or_create_subscription(db, user_id)
    plan = SaaSPlatformService.get_effective_plan(sub)
    usage = await SaaSPlatformService.get_or_create_usage(db, user_id)
    return {
        "user_id": user_id,
        "billing_period": usage.billing_period,
        "plan_tier": plan["tier"],
        "generations_used": usage.generations_used,
        "generations_limit": plan["monthly_generations_limit"],
        "render_seconds_used": round(usage.render_seconds_used, 1),
        "render_seconds_limit": plan["monthly_render_seconds_limit"],
        "storage_bytes_used": usage.storage_bytes_used,
        "storage_limit_bytes": plan["storage_limit_bytes"],
    }


@router.get("/invoices")
async def list_my_invoices(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(
        select(InvoiceModel).where(InvoiceModel.user_id == user_id).order_by(InvoiceModel.created_at.desc())
    )).scalars().all()
    return {
        "invoices": [
            {
                "id": inv.id,
                "external_invoice_id": inv.external_invoice_id,
                "amount_cents": inv.amount_cents,
                "currency": inv.currency,
                "status": inv.status,
                "plan_tier": inv.plan_tier,
                "created_at": inv.created_at,
            }
            for inv in rows
        ]
    }


@router.post("/billing/webhook")
async def payment_webhook(
    request: Request,
    x_webhook_signature: Optional[str] = Header(None, alias="X-Webhook-Signature"),
    db: AsyncSession = Depends(get_db)
):
    raw_body = await request.body()
    try:
        return await SaaSPlatformService.process_verified_payment_webhook(db, raw_body, x_webhook_signature)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/observability/metrics")
async def get_observability_metrics(user_id: str = Depends(get_current_user_id)):
    return {
        "metrics": ObservabilityTracker.snapshot(),
    }
