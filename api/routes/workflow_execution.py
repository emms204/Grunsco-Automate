"""Workflow execution tracking API route."""
import logging
import uuid
from typing import Optional, Dict, Any
from fastapi import APIRouter, HTTPException, status, Request, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api.services.workflow_execution import WorkflowExecutionService
from api.models.schemas import WorkflowExecutionRequest, WorkflowExecutionResponse
from api.core.database import get_db, request_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workflow-execution", tags=["Workflow Execution"])
execution_service = WorkflowExecutionService()


@router.post("", response_model=WorkflowExecutionResponse)
async def store_workflow_execution(
    request: Request,
    execution_request: WorkflowExecutionRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Store workflow execution metadata.
    
    This endpoint is called from n8n after workflow completion to track execution.
    Stores minimal metadata: workflow name, execution ID, status, review_id, timestamp.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Workflow execution tracking request received", extra={
            "request_id": req_id,
            "endpoint": "/workflow-execution",
            "method": "POST",
            "workflow_name": execution_request.workflow_name,
            "execution_id": execution_request.execution_id,
            "status": execution_request.status,
            "step": "request_received"
        })
        
        # Store execution metadata
        execution_record_id = await execution_service.store_execution(
            session=db,
            workflow_name=execution_request.workflow_name,
            execution_id=execution_request.execution_id,
            status=execution_request.status,
            review_id=execution_request.review_id,
            error_message=execution_request.error_message,
            error_node=execution_request.error_node,
            metadata=execution_request.metadata,
            request_id=req_id
        )
        
        logger.info("Workflow execution tracked successfully", extra={
            "request_id": req_id,
            "execution_record_id": execution_record_id,
            "workflow_name": execution_request.workflow_name,
            "execution_id": execution_request.execution_id,
            "step": "complete"
        })
        
        return WorkflowExecutionResponse(
            execution_record_id=execution_record_id,
            workflow_name=execution_request.workflow_name,
            execution_id=execution_request.execution_id,
            status=execution_request.status,
            stored=True
        )
        
    except Exception as e:
        logger.error("Failed to store workflow execution", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": type(e).__name__,
            "step": "error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to store workflow execution: {str(e)}"
        )

