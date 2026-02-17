"""Store analytics API route - stores Escalation and WorkflowExecution."""
import logging
import uuid
from typing import Dict, Any
from fastapi import APIRouter, HTTPException, status, Request, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from api.services.database_service import DatabaseService
from api.models.database import ReviewClassification
from pydantic import BaseModel
from api.core.database import request_id, get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/store-analytics", tags=["Store Analytics"])


@router.get("")
async def store_analytics_get():
    """GET handler for endpoint validation - returns endpoint info."""
    return {
        "endpoint": "/api/v1/store-analytics",
        "method": "POST",
        "description": "Store analytics data (Escalation and WorkflowExecution) for a review workflow"
    }


class StoreAnalyticsRequest(BaseModel):
    """Request model for store-analytics endpoint."""
    review_id: str
    workflow_name: str = "03 - Ops Monitoring (Real-Time)"
    execution_id: str
    status: str = "success"  # success, error, stopped
    started_at: str  # ISO timestamp
    finished_at: str  # ISO timestamp
    error_message: str | None = None
    error_node: str | None = None
    metadata: Dict[str, Any] = {}


class StoreAnalyticsResponse(BaseModel):
    """Response model for store-analytics endpoint."""
    success: bool
    escalation_stored: bool = False
    escalation_id: int | None = None
    workflow_execution_stored: bool = False
    workflow_execution_id: int | None = None
    message: str


@router.post("", response_model=StoreAnalyticsResponse)
async def store_analytics(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Store analytics data (Escalation and WorkflowExecution) for a review workflow.
    
    This endpoint:
    - Checks if escalation is needed (from ReviewClassification)
    - Stores Escalation record if needed
    - Stores WorkflowExecution record
    
    Accepts workflow execution metadata and stores appropriate analytics records.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Store analytics request received", extra={
            "request_id": req_id,
            "endpoint": "/store-analytics",
            "method": "POST",
            "step": "request_received"
        })
        
        # Get request body
        body = await request.json()
        review_id = body.get("review_id")
        workflow_name = body.get("workflow_name", "03 - Ops Monitoring (Real-Time)")
        execution_id = body.get("execution_id")
        
        if not review_id or not execution_id:
            raise ValueError("review_id and execution_id are required")
        
        logger.debug("Request body parsed", extra={
            "request_id": req_id,
            "review_id": review_id,
            "workflow_name": workflow_name,
            "execution_id": execution_id,
            "step": "body_parsed"
        })
        
        db_service = DatabaseService()
        escalation_stored = False
        escalation_id = None
        
        # Check if escalation is needed by querying ReviewClassification
        try:
            # First, get review_fk
            from api.models.database import ReviewIngestion
            review_result = await db.execute(
                select(ReviewIngestion.id).where(ReviewIngestion.review_id == review_id)
            )
            review_fk = review_result.scalar_one_or_none()
            
            if review_fk:
                # Check if escalation is needed
                classification_result = await db.execute(
                    select(ReviewClassification.routing_escalate, ReviewClassification.severity_rationale)
                    .where(ReviewClassification.review_fk == review_fk)
                )
                classification = classification_result.first()
                
                if classification and classification.routing_escalate:
                    # Store escalation
                    escalation_data = {
                        "reason": classification.severity_rationale or "High severity review",
                        "priority": "high"
                    }
                    escalation_id = await db_service.store_escalation(
                        session=db,
                        review_id=review_id,
                        escalation_data=escalation_data,
                        request_id=req_id
                    )
                    escalation_stored = True
                    await db.commit()
                    logger.info("Escalation stored", extra={
                        "request_id": req_id,
                        "review_id": review_id,
                        "escalation_id": escalation_id,
                        "step": "escalation_stored"
                    })
        except Exception as e:
            logger.warning("Failed to store escalation (non-critical)", extra={
                "request_id": req_id,
                "review_id": review_id,
                "error": str(e),
                "step": "escalation_storage_failed"
            }, exc_info=True)
            await db.rollback()
        
        # Store workflow execution
        workflow_execution_id = None
        try:
            workflow_data = {
                "review_id": review_id,
                "workflow_name": workflow_name,
                "execution_id": execution_id,
                "status": body.get("status", "success"),
                "started_at": body.get("started_at"),
                "finished_at": body.get("finished_at"),
                "error_message": body.get("error_message"),
                "error_node": body.get("error_node"),
                "metadata": body.get("metadata", {})
            }
            
            workflow_execution_id = await db_service.store_workflow_execution(
                session=db,
                workflow_data=workflow_data,
                request_id=req_id
            )
            await db.commit()
            
            logger.info("WorkflowExecution stored", extra={
                "request_id": req_id,
                "review_id": review_id,
                "workflow_execution_id": workflow_execution_id,
                "step": "workflow_execution_stored"
            })
        except Exception as e:
            await db.rollback()
            logger.error("Failed to store workflow execution", extra={
                "request_id": req_id,
                "review_id": review_id,
                "error": str(e),
                "step": "workflow_execution_storage_failed"
            }, exc_info=True)
            raise
        
        response = StoreAnalyticsResponse(
            success=True,
            escalation_stored=escalation_stored,
            escalation_id=escalation_id,
            workflow_execution_stored=True,
            workflow_execution_id=workflow_execution_id,
            message="Analytics data stored successfully"
        )
        
        logger.info("Store analytics completed", extra={
            "request_id": req_id,
            "review_id": review_id,
            "escalation_stored": escalation_stored,
            "workflow_execution_stored": True,
            "step": "complete"
        })
        
        return response
        
    except ValueError as e:
        logger.warning("Invalid request for store analytics", extra={
            "request_id": req_id,
            "error": str(e),
            "step": "validation_error"
        })
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid request: {str(e)}"
        )
    except Exception as e:
        logger.error("Processing failed for store analytics", extra={
            "request_id": req_id,
            "error": str(e),
            "step": "processing_failed"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Processing failed: {str(e)}"
        )

