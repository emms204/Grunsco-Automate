"""Service for storing workflow execution metadata."""
import logging
from datetime import datetime
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from api.models.database import WorkflowExecution

logger = logging.getLogger(__name__)


class WorkflowExecutionService:
    """Service for workflow execution tracking."""
    
    async def store_execution(
        self,
        session: AsyncSession,
        workflow_name: str,
        execution_id: str,
        status: str,
        review_id: Optional[str] = None,
        error_message: Optional[str] = None,
        error_node: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        request_id: str = "unknown"
    ) -> int:
        """
        Store workflow execution metadata.
        
        Args:
            session: Database session
            workflow_name: Name of the workflow
            execution_id: Unique execution ID from n8n
            status: Execution status (running, success, error, stopped)
            review_id: Associated review ID (if available)
            error_message: Error message (if status is error)
            error_node: Node where error occurred (if status is error)
            metadata: Additional metadata as JSON
            request_id: Request ID for logging
        
        Returns:
            Workflow execution record ID
        
        Raises:
            SQLAlchemyError: If database operation fails
        """
        try:
            logger.info("Storing workflow execution metadata", extra={
                "request_id": request_id,
                "workflow_name": workflow_name,
                "execution_id": execution_id,
                "status": status,
                "step": "workflow_execution_storage"
            })
            
            # Get review_fk if review_id is provided
            review_fk = None
            if review_id:
                from sqlalchemy import select
                from api.models.database import ReviewIngestion
                
                result = await session.execute(
                    select(ReviewIngestion.id).where(ReviewIngestion.review_id == review_id)
                )
                review_row = result.scalar_one_or_none()
                if review_row:
                    review_fk = review_row
            
            # Calculate duration if we have start time in metadata
            duration_ms = None
            if metadata and "started_at" in metadata:
                try:
                    started_at = datetime.fromisoformat(metadata["started_at"].replace("Z", "+00:00"))
                    duration_ms = int((datetime.utcnow() - started_at.replace(tzinfo=None)).total_seconds() * 1000)
                except:
                    pass
            
            workflow_execution = WorkflowExecution(
                review_fk=review_fk,
                workflow_name=workflow_name,
                execution_id=execution_id,
                status=status,
                started_at=datetime.utcnow(),  # Could be improved to get actual start time
                finished_at=datetime.utcnow() if status in ["success", "error", "stopped"] else None,
                duration_ms=duration_ms,
                error_message=error_message,
                error_node=error_node,
                metadata_json=metadata or {}
            )
            
            session.add(workflow_execution)
            await session.flush()
            execution_record_id = workflow_execution.id
            
            logger.info("Workflow execution metadata stored", extra={
                "request_id": request_id,
                "workflow_name": workflow_name,
                "execution_id": execution_id,
                "execution_record_id": execution_record_id,
                "status": status,
                "step": "workflow_execution_storage_complete"
            })
            
            return execution_record_id
            
        except SQLAlchemyError as e:
            await session.rollback()
            logger.error("Database error storing workflow execution", extra={
                "request_id": request_id,
                "workflow_name": workflow_name,
                "execution_id": execution_id,
                "error": str(e),
                "error_type": type(e).__name__,
                "step": "workflow_execution_storage_error"
            }, exc_info=True)
            raise
        except Exception as e:
            await session.rollback()
            logger.error("Unexpected error storing workflow execution", extra={
                "request_id": request_id,
                "workflow_name": workflow_name,
                "execution_id": execution_id,
                "error": str(e),
                "error_type": type(e).__name__,
                "step": "workflow_execution_storage_unexpected_error"
            }, exc_info=True)
            raise

