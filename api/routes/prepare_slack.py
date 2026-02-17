"""Prepare Slack message API route - consolidates escalation formatting and response generation."""
import logging
import uuid
from typing import Dict, Any
from fastapi import APIRouter, HTTPException, status, Request, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.services.prepare_slack import PrepareSlackService
from api.models.schemas import PrepareSlackResponse
from api.core.database import request_id, get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/prepare-slack", tags=["Prepare Slack"])


@router.get("")
async def prepare_slack_get():
    """GET handler for endpoint validation - returns endpoint info."""
    return {
        "endpoint": "/api/v1/prepare-slack",
        "method": "POST",
        "description": "Prepare Slack notification message from processed review data"
    }


@router.post("", response_model=PrepareSlackResponse)
async def prepare_slack_message(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Prepare Slack notification message from processed review data.
    
    This endpoint consolidates:
    - Escalation alert formatting
    - Response generation (if not escalated)
    - Slack message formatting
    - ReviewResponse storage (if response generated)
    
    Accepts processed review data (from process-review endpoint) and returns
    formatted data ready for Slack notification.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Prepare Slack message request received", extra={
            "request_id": req_id,
            "endpoint": "/prepare-slack",
            "method": "POST",
            "step": "request_received"
        })
        
        # Get request body (processed review data)
        body = await request.json()
        
        logger.debug("Request body parsed", extra={
            "request_id": req_id,
            "review_id": body.get("review_id"),
            "is_escalated": body.get("routing", {}).get("escalate", False),
            "step": "body_parsed"
        })
        
        # Prepare Slack message (with database session for storing ReviewResponse)
        slack_service = PrepareSlackService(db_session=db)
        slack_data = await slack_service.prepare_slack_message(body)
        
        logger.info("Slack message prepared successfully", extra={
            "request_id": req_id,
            "review_id": body.get("review_id"),
            "alert_type": slack_data.get("alert_type"),
            "step": "complete"
        })
        
        return PrepareSlackResponse(**slack_data)
        
    except ValueError as e:
        # Validation errors
        logger.error("Validation error in prepare Slack message", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": "ValidationError",
            "step": "validation_error"
        })
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid request: {str(e)}"
        )
    except Exception as e:
        # Unexpected errors
        logger.error("Unexpected error in prepare Slack message", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": type(e).__name__,
            "step": "unexpected_error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to prepare Slack message: {str(e)}"
        )
