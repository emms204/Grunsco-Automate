"""Batch processing API routes."""
import logging
import uuid
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from fastapi import APIRouter, HTTPException, status, UploadFile, File, Depends, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from api.services.batch_processing import BatchProcessingService
from api.services.database_service import DatabaseService
from api.core.database import get_db, request_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/batch", tags=["Batch Processing"])
batch_service = BatchProcessingService()


class ProcessBatchResponse(BaseModel):
    """Response model for process-batch endpoint."""
    success: bool
    job_id: str
    message: str
    total_reviews: int


class BatchStatusResponse(BaseModel):
    """Response model for batch-status endpoint."""
    job_id: str
    status: str  # queued, processing, generating_insights, completed, failed
    total: int
    processed: int
    successful: int
    failed: int
    percentage: float
    current_batch: int
    total_batches: int
    stage: str | None = None  # processing_reviews, generating_insights, aggregating_statistics, insights_generated, storing_insights, formatting_message, completed
    result: Dict[str, Any] | None = None


@router.get("/process-batch")
async def process_batch_get():
    """GET handler for endpoint validation."""
    return {
        "endpoint": "/api/v1/batch/process-batch",
        "method": "POST",
        "description": "Process batch of reviews from CSV file in parallel",
        "parameters": {
            "file": "CSV file (multipart/form-data)",
            "batch_size": "Number of reviews per batch (optional, auto-calculated based on total reviews: 10→10, 50→25, 100→50, 1000→200, 10000→1000)",
            "max_workers": "Maximum concurrent workers (default: 20)"
        }
    }


@router.post("/process-batch", response_model=ProcessBatchResponse)
async def process_batch(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    batch_size: Optional[int] = None,  # Auto-calculate if not provided
    max_workers: int = 20,
    db: AsyncSession = Depends(get_db)
):
    """
    Process batch of reviews from CSV file.
    
    Accepts CSV file, parses it, and processes reviews in parallel.
    Returns job_id for tracking progress.
    """
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    job_id = str(uuid.uuid4())
    
    try:
        logger.info("Batch processing request received", extra={
            "request_id": req_id,
            "job_id": job_id,
            "file_name": file.filename,  # Changed from 'filename' to avoid LogRecord conflict
            "batch_size": batch_size,
            "max_workers": max_workers,
            "step": "request_received"
        })
        
        # Validate file type
        if not file.filename or not file.filename.endswith('.csv'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File must be a CSV file"
            )
        
        # Read CSV content
        csv_content = await file.read()
        if not csv_content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CSV file is empty"
            )
        
        # Parse CSV
        try:
            reviews = batch_service.parse_csv(csv_content)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CSV parsing failed: {str(e)}"
            )
        
        if not reviews:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No valid reviews found in CSV"
            )
        
        total_reviews = len(reviews)
        
        # Calculate optimal batch size if not provided
        if batch_size is None:
            batch_size = batch_service.calculate_optimal_batch_size(total_reviews)
            logger.info("Auto-calculated batch size", extra={
                "request_id": req_id,
                "total_reviews": total_reviews,
                "batch_size": batch_size,
                "step": "batch_size_calculated"
            })
        
        # Initialize job status
        batch_service.job_status[job_id] = {
            "status": "queued",
            "total": total_reviews,
            "processed": 0,
            "successful": 0,
            "failed": 0,
            "percentage": 0.0,
            "current_batch": 0,
            "total_batches": (total_reviews + batch_size - 1) // batch_size,
            "stage": "queued",
            "result": None
        }
        
        # Start background processing
        background_tasks.add_task(
            process_batch_background,
            job_id=job_id,
            reviews=reviews,
            batch_size=batch_size,
            max_workers=max_workers,
            db=db,
            request_id=req_id
        )
        
        logger.info("Batch processing started", extra={
            "request_id": req_id,
            "job_id": job_id,
            "total_reviews": total_reviews,
            "step": "processing_started"
        })
        
        return ProcessBatchResponse(
            success=True,
            job_id=job_id,
            message=f"Batch processing started for {total_reviews} reviews",
            total_reviews=total_reviews
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Unexpected error in process_batch", extra={
            "request_id": req_id,
            "job_id": job_id,
            "error": str(e),
            "step": "unexpected_error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Processing failed: {str(e)}"
        )


async def process_batch_background(
    job_id: str,
    reviews: list,
    batch_size: int,
    max_workers: int,
    db: AsyncSession,
    request_id: str
):
    """
    Background task to process batch of reviews.
    
    This runs asynchronously and updates job status as it progresses.
    """
    try:
        logger.info("Starting background batch processing", extra={
            "request_id": request_id,
            "job_id": job_id,
            "total_reviews": len(reviews),
            "step": "background_start"
        })
        
        # Update status to processing
        batch_service.job_status[job_id]["status"] = "processing"
        
        # Process reviews in parallel
        processing_result = await batch_service.process_batch_parallel(
            session=db,
            reviews=reviews,
            job_id=job_id,
            batch_size=batch_size,
            max_workers=max_workers
        )
        
        # Update status: Reviews done (60%), now generating insights (60-80%)
        batch_service.job_status[job_id].update({
            "status": "generating_insights",
            "processed": processing_result["processed"],
            "successful": processing_result["successful"],
            "failed": processing_result["failed"],
            "percentage": 60.0,
            "stage": "generating_insights"
        })
        
        # Aggregate statistics
        summary = batch_service.aggregate_statistics(processing_result["taxonomies"])
        
        # Update progress: Aggregating (65%)
        batch_service.job_status[job_id].update({
            "percentage": 65.0,
            "stage": "aggregating_statistics"
        })
        
        # Generate insights (simplified for now)
        insights = await batch_service.generate_insights(
            processing_result["taxonomies"],
            summary
        )
        
        # Update progress: Insights generated (80%)
        batch_service.job_status[job_id].update({
            "percentage": 80.0,
            "stage": "insights_generated"
        })
        
        # Store BatchInsight (80-90% of progress)
        batch_date = datetime.now(timezone.utc).date().isoformat()
        batch_insight_id = None
        try:
            batch_service.job_status[job_id].update({
                "percentage": 85.0,
                "stage": "storing_insights"
            })
            
            db_service = DatabaseService()
            batch_insight_id = await db_service.store_batch_insight(
                session=db,
                batch_data={
                    "batch_date": batch_date,
                    "total_reviews": summary["total_reviews"],
                    "sentiment_distribution": summary["sentiment_distribution"],
                    "topic_distribution": summary["topic_distribution"],
                    "severity_distribution": summary["severity_distribution"],
                    "intent_distribution": summary["intent_distribution"],
                    "top_topics": summary["top_topics"],
                    "top_emotional_triggers": summary["top_emotional_triggers"],
                    "clusters": insights.get("clusters"),
                    "prioritized_actions": insights.get("prioritized_actions"),
                    "generated_hooks": insights.get("generated_hooks")
                },
                request_id=request_id
            )
            await db.commit()
            logger.info("BatchInsight stored", extra={
                "request_id": request_id,
                "job_id": job_id,
                "batch_insight_id": batch_insight_id,
                "step": "batch_insight_stored"
            })
        except Exception as e:
            await db.rollback()
            logger.error("Failed to store BatchInsight", extra={
                "request_id": request_id,
                "job_id": job_id,
                "error": str(e),
                "step": "batch_insight_storage_failed"
            }, exc_info=True)
        
        # Format Slack message (90-95%)
        batch_service.job_status[job_id].update({
            "percentage": 90.0,
            "stage": "formatting_message"
        })
        
        slack_message = batch_service.format_slack_message(
            batch_date=batch_date,
            summary=summary,
            insights=insights,
            batch_insight_id=batch_insight_id
        )
        
        # Update job status with final result (100% - completed)
        batch_service.job_status[job_id].update({
            "status": "completed",
            "percentage": 100.0,
            "stage": "completed",
            "result": {
                "summary": summary,
                "insights": insights,
                "slack_message": slack_message,
                "batch_insight_id": batch_insight_id,
                "processing_result": processing_result
            }
        })
        
        logger.info("Batch processing completed", extra={
            "request_id": request_id,
            "job_id": job_id,
            "total_processed": processing_result["processed"],
            "successful": processing_result["successful"],
            "failed": processing_result["failed"],
            "step": "background_complete"
        })
        
    except Exception as e:
        logger.error("Background batch processing failed", extra={
            "request_id": request_id,
            "job_id": job_id,
            "error": str(e),
            "step": "background_error"
        }, exc_info=True)
        batch_service.job_status[job_id].update({
            "status": "failed",
            "stage": "failed",
            "result": {
                "error": str(e)
            }
        })


@router.get("/batch-status/{job_id}", response_model=BatchStatusResponse)
async def get_batch_status(job_id: str):
    """
    Get real-time status of batch processing job.
    
    Args:
        job_id: Job ID returned from process-batch endpoint
        
    Returns:
        Current status and progress information
    """
    try:
        if job_id not in batch_service.job_status:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found"
            )
        
        status_data = batch_service.job_status[job_id]
        
        return BatchStatusResponse(
            job_id=job_id,
            status=status_data.get("status", "unknown"),
            total=status_data.get("total", 0),
            processed=status_data.get("processed", 0),
            successful=status_data.get("successful", 0),
            failed=status_data.get("failed", 0),
            percentage=status_data.get("percentage", 0.0),
            current_batch=status_data.get("current_batch", 0),
            total_batches=status_data.get("total_batches", 0),
            stage=status_data.get("stage"),
            result=status_data.get("result")
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error getting batch status", extra={
            "job_id": job_id,
            "error": str(e),
            "step": "status_error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get status: {str(e)}"
        )

