"""Process review API route - consolidated preprocessing endpoint."""
import logging
import uuid
from typing import Dict, Any
from fastapi import APIRouter, HTTPException, status, Request, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.services.process_review import ProcessReviewService
from api.models.schemas import ProcessReviewResponse
from api.core.database import get_db, request_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/process-review", tags=["Process Review"])
process_service = ProcessReviewService()


@router.get("")
async def process_review_get():
    """GET handler for endpoint validation - returns endpoint info."""
    return {
        "endpoint": "/api/v1/process-review",
        "method": "POST",
        "description": "Process review end-to-end: ingest, normalize, classify, check guardrails, determine routing, store in database"
    }


@router.post("", response_model=ProcessReviewResponse)
async def process_review(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Process a review end-to-end: ingest, normalize, classify, check guardrails, determine routing, store in database.
    
    This endpoint consolidates all preprocessing logic that was previously in n8n Code nodes.
    
    Accepts raw webhook body data and returns structured, processed data ready for n8n workflow.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Process review request received", extra={
            "request_id": req_id,
            "endpoint": "/process-review",
            "method": "POST",
            "step": "request_received"
        })
        
        # Get request body (handles both JSON and form data)
        body = await request.json()
        
        logger.debug("Request body parsed", extra={
            "request_id": req_id,
            "has_review_text": bool(body.get("review_text") or body.get("text") or body.get("review")),
            "step": "body_parsed"
        })
        
        # Process review (includes database storage)
        processed_data = await process_service.process_review(
            session=db,
            body=body
        )
        
        logger.info("Process review completed successfully", extra={
            "request_id": req_id,
            "review_id": processed_data.get("review_id"),
            "step": "complete"
        })
        
        return ProcessReviewResponse(**processed_data)
        
    except ValueError as e:
        # Validation errors (e.g., missing required fields)
        logger.error("Validation error in process review", extra={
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
        logger.error("Unexpected error in process review", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": type(e).__name__,
            "step": "unexpected_error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Processing failed: {str(e)}"
        )
