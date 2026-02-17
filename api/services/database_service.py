"""Database service for storing review data."""
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from api.models.database import (
    ReviewIngestion,
    ReviewClassification,
    ReviewResponse,
    Escalation,
    WorkflowExecution,
    BatchInsight
)

logger = logging.getLogger(__name__)


class DatabaseService:
    """Service for database operations."""
    
    async def store_review(
        self,
        session: AsyncSession,
        review_data: Dict[str, Any],
        taxonomy: Dict[str, Any],
        guardrail_check: Dict[str, Any],
        routing: Dict[str, Any],
        request_id: str,
        commit: bool = True
    ) -> tuple[Optional[int], Optional[int]]:
        """
        Store review data in ReviewIngestion and ReviewClassification tables.
        
        Args:
            session: Database session
            review_data: Normalized review data
            taxonomy: Taxonomy classification results
            guardrail_check: Guardrail check results
            routing: Routing decision
            request_id: Request ID for logging
        
        Returns:
            Tuple of (review_ingestion_id, review_classification_id)
        
        Raises:
            SQLAlchemyError: If database operation fails
        """
        review_ingestion_id = None
        review_classification_id = None
        
        try:
            # Step 1: Insert into ReviewIngestion
            logger.info("Storing ReviewIngestion", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "step": "review_ingestion"
            })
            
            # Parse review_date safely
            review_date_obj = None
            if review_data.get("review_date"):
                try:
                    review_date_obj = datetime.strptime(review_data["review_date"], "%Y-%m-%d").date()
                except (ValueError, TypeError):
                    logger.warning("Invalid review_date format", extra={
                        "request_id": request_id,
                        "review_date": review_data.get("review_date"),
                        "step": "date_parsing"
                    })
                    review_date_obj = None
            
            review_ingestion = ReviewIngestion(
                review_id=review_data["review_id"],
                source=review_data.get("source", "webhook"),
                review_text=review_data["review_text"],
                rating=review_data.get("rating"),
                product=review_data.get("product"),
                reviewer_id=review_data.get("reviewer_id"),
                review_date=review_date_obj,
                ingested_at=datetime.now(timezone.utc)
            )
            
            session.add(review_ingestion)
            await session.flush()  # Get the ID without committing
            review_ingestion_id = review_ingestion.id
            
            logger.info("ReviewIngestion stored", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "review_ingestion_id": review_ingestion_id,
                "step": "review_ingestion_complete"
            })
            
            # Step 2: Insert into ReviewClassification
            logger.info("Storing ReviewClassification", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "review_ingestion_id": review_ingestion_id,
                "step": "review_classification"
            })
            
            review_classification = ReviewClassification(
                review_fk=review_ingestion_id,
                sentiment=taxonomy.get("sentiment", "neutral"),
                sentiment_confidence=taxonomy.get("sentiment_confidence", 0.5),
                topics=taxonomy.get("topic", []),
                severity=taxonomy.get("severity", "medium"),
                severity_rationale=taxonomy.get("severity_rationale", ""),
                intent=taxonomy.get("intent", "question"),
                action=taxonomy.get("action", "escalate"),
                key_phrases=taxonomy.get("key_phrases", []),
                emotional_triggers=taxonomy.get("emotional_triggers", []),
                guardrail_hit=guardrail_check.get("hit", False),
                guardrail_reason=guardrail_check.get("reason"),
                routing_escalate=routing.get("escalate", False),
                routing_respond=routing.get("respond", False),
                routing_log_only=routing.get("log_only", False),
                classified_at=datetime.now(timezone.utc)
            )
            
            session.add(review_classification)
            await session.flush()  # Get the ID without committing
            review_classification_id = review_classification.id
            
            logger.info("ReviewClassification stored", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "review_ingestion_id": review_ingestion_id,
                "review_classification_id": review_classification_id,
                "step": "review_classification_complete"
            })
            
            # Commit transaction only if requested (default True for backward compatibility)
            if commit:
                await session.commit()
                logger.info("Review data stored successfully", extra={
                    "request_id": request_id,
                    "review_id": review_data.get("review_id"),
                    "review_ingestion_id": review_ingestion_id,
                    "review_classification_id": review_classification_id,
                    "step": "complete"
                })
            else:
                logger.debug("Review data staged (commit deferred)", extra={
                    "request_id": request_id,
                    "review_id": review_data.get("review_id"),
                    "review_ingestion_id": review_ingestion_id,
                    "review_classification_id": review_classification_id,
                    "step": "staged"
                })
            
            return review_ingestion_id, review_classification_id
            
        except SQLAlchemyError as e:
            await session.rollback()
            logger.error("Database error storing review", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "error": str(e),
                "error_type": type(e).__name__,
                "step": "database_error"
            }, exc_info=True)
            raise
        except Exception as e:
            await session.rollback()
            logger.error("Unexpected error storing review", extra={
                "request_id": request_id,
                "review_id": review_data.get("review_id"),
                "error": str(e),
                "error_type": type(e).__name__,
                "step": "unexpected_error"
            }, exc_info=True)
            raise
    
    async def store_review_response(
        self,
        session: AsyncSession,
        review_id: str,
        response_data: Dict[str, Any],
        request_id: str
    ) -> Optional[int]:
        """
        Store review response in ReviewResponse table.
        
        Args:
            session: Database session
            review_id: Review ID to lookup review_fk
            response_data: Response data (action, response, tone, next_steps, reason)
            request_id: Request ID for logging
        
        Returns:
            ReviewResponse ID if successful, None otherwise
        """
        try:
            # Lookup review_fk by review_id
            result = await session.execute(
                select(ReviewIngestion.id).where(ReviewIngestion.review_id == review_id)
            )
            review_fk = result.scalar_one_or_none()
            
            if not review_fk:
                logger.warning("Review not found for storing response", extra={
                    "request_id": request_id,
                    "review_id": review_id,
                    "step": "review_not_found"
                })
                return None
            
            logger.info("Storing ReviewResponse", extra={
                "request_id": request_id,
                "review_id": review_id,
                "review_fk": review_fk,
                "step": "review_response"
            })
            
            review_response = ReviewResponse(
                review_fk=review_fk,
                action=response_data.get("action", "escalate"),
                response_text=response_data.get("response"),
                tone=response_data.get("tone", "friendly"),
                next_steps=response_data.get("next_steps", "support@gruns.co"),
                escalation_reason=response_data.get("reason"),
                status="draft",
                generated_at=datetime.now(timezone.utc)
            )
            
            session.add(review_response)
            await session.flush()
            response_id = review_response.id
            
            logger.info("ReviewResponse stored", extra={
                "request_id": request_id,
                "review_id": review_id,
                "response_id": response_id,
                "step": "review_response_complete"
            })
            
            return response_id
            
        except SQLAlchemyError as e:
            logger.error("Database error storing review response", extra={
                "request_id": request_id,
                "review_id": review_id,
                "error": str(e),
                "step": "database_error"
            }, exc_info=True)
            raise
        except Exception as e:
            logger.error("Unexpected error storing review response", extra={
                "request_id": request_id,
                "review_id": review_id,
                "error": str(e),
                "step": "unexpected_error"
            }, exc_info=True)
            raise
    
    async def store_escalation(
        self,
        session: AsyncSession,
        review_id: str,
        escalation_data: Dict[str, Any],
        request_id: str
    ) -> Optional[int]:
        """
        Store escalation record.
        
        Args:
            session: Database session
            review_id: Review ID to lookup review_fk
            escalation_data: Escalation data (reason, priority, status)
            request_id: Request ID for logging
        
        Returns:
            Escalation ID if successful, None otherwise
        """
        try:
            # Lookup review_fk by review_id
            result = await session.execute(
                select(ReviewIngestion.id).where(ReviewIngestion.review_id == review_id)
            )
            review_fk = result.scalar_one_or_none()
            
            if not review_fk:
                logger.warning("Review not found for storing escalation", extra={
                    "request_id": request_id,
                    "review_id": review_id,
                    "step": "review_not_found"
                })
                return None
            
            logger.info("Storing Escalation", extra={
                "request_id": request_id,
                "review_id": review_id,
                "review_fk": review_fk,
                "step": "escalation"
            })
            
            escalation = Escalation(
                review_fk=review_fk,
                reason=escalation_data.get("reason", "High severity review"),
                priority=escalation_data.get("priority", "high"),
                status="open",
                created_at=datetime.now(timezone.utc)
            )
            
            session.add(escalation)
            await session.flush()
            escalation_id = escalation.id
            
            logger.info("Escalation stored", extra={
                "request_id": request_id,
                "review_id": review_id,
                "escalation_id": escalation_id,
                "step": "escalation_complete"
            })
            
            return escalation_id
            
        except SQLAlchemyError as e:
            logger.error("Database error storing escalation", extra={
                "request_id": request_id,
                "review_id": review_id,
                "error": str(e),
                "step": "database_error"
            }, exc_info=True)
            raise
        except Exception as e:
            logger.error("Unexpected error storing escalation", extra={
                "request_id": request_id,
                "review_id": review_id,
                "error": str(e),
                "step": "unexpected_error"
            }, exc_info=True)
            raise
    
    async def store_workflow_execution(
        self,
        session: AsyncSession,
        workflow_data: Dict[str, Any],
        request_id: str
    ) -> Optional[int]:
        """
        Store workflow execution record.
        
        Args:
            session: Database session
            workflow_data: Workflow execution data (workflow_name, execution_id, status, timestamps, etc.)
            request_id: Request ID for logging
        
        Returns:
            WorkflowExecution ID if successful, None otherwise
        """
        try:
            review_fk = None
            if workflow_data.get("review_id"):
                # Lookup review_fk by review_id
                result = await session.execute(
                    select(ReviewIngestion.id).where(ReviewIngestion.review_id == workflow_data["review_id"])
                )
                review_fk = result.scalar_one_or_none()
            
            logger.info("Storing WorkflowExecution", extra={
                "request_id": request_id,
                "workflow_name": workflow_data.get("workflow_name"),
                "execution_id": workflow_data.get("execution_id"),
                "step": "workflow_execution"
            })
            
            # Parse timestamps - ensure both are timezone-aware
            started_at = workflow_data.get("started_at")
            if isinstance(started_at, str):
                started_at = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                # Ensure timezone-aware
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=timezone.utc)
            elif not started_at:
                started_at = datetime.now(timezone.utc)
            elif isinstance(started_at, datetime):
                # If already a datetime, ensure it's timezone-aware
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=timezone.utc)
            
            finished_at = workflow_data.get("finished_at")
            if isinstance(finished_at, str):
                finished_at = datetime.fromisoformat(finished_at.replace("Z", "+00:00"))
                # Ensure timezone-aware
                if finished_at.tzinfo is None:
                    finished_at = finished_at.replace(tzinfo=timezone.utc)
            elif isinstance(finished_at, datetime):
                # If already a datetime, ensure it's timezone-aware
                if finished_at.tzinfo is None:
                    finished_at = finished_at.replace(tzinfo=timezone.utc)
            
            # Calculate duration (both must be timezone-aware now)
            duration_ms = None
            if started_at and finished_at:
                # Ensure both are timezone-aware before subtraction
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=timezone.utc)
                if finished_at.tzinfo is None:
                    finished_at = finished_at.replace(tzinfo=timezone.utc)
                duration_ms = int((finished_at - started_at).total_seconds() * 1000)
            
            workflow_execution = WorkflowExecution(
                review_fk=review_fk,
                workflow_name=workflow_data.get("workflow_name", "unknown"),
                execution_id=workflow_data.get("execution_id", ""),
                status=workflow_data.get("status", "success"),
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
                error_message=workflow_data.get("error_message"),
                error_node=workflow_data.get("error_node"),
                metadata_json=workflow_data.get("metadata", {})
            )
            
            session.add(workflow_execution)
            await session.flush()
            execution_id = workflow_execution.id
            
            logger.info("WorkflowExecution stored", extra={
                "request_id": request_id,
                "workflow_name": workflow_data.get("workflow_name"),
                "execution_id": workflow_data.get("execution_id"),
                "workflow_execution_id": execution_id,
                "step": "workflow_execution_complete"
            })
            
            return execution_id
            
        except SQLAlchemyError as e:
            logger.error("Database error storing workflow execution", extra={
                "request_id": request_id,
                "error": str(e),
                "step": "database_error"
            }, exc_info=True)
            raise
        except Exception as e:
            logger.error("Unexpected error storing workflow execution", extra={
                "request_id": request_id,
                "error": str(e),
                "step": "unexpected_error"
            }, exc_info=True)
            raise
    
    async def store_batch_insight(
        self,
        session: AsyncSession,
        batch_data: Dict[str, Any],
        request_id: str
    ) -> Optional[int]:
        """
        Store batch insight data in BatchInsight table.
        
        Args:
            session: Database session
            batch_data: Batch insight data including:
                - batch_date: date string (YYYY-MM-DD)
                - total_reviews: int
                - sentiment_distribution: dict
                - topic_distribution: dict
                - severity_distribution: dict
                - intent_distribution: dict
                - top_topics: list[dict]
                - top_emotional_triggers: list[dict]
                - clusters: list[dict] (optional)
                - prioritized_actions: list[dict] (optional)
                - generated_hooks: dict (optional)
            request_id: Request ID for logging
        
        Returns:
            BatchInsight ID if successful, None otherwise
        
        Raises:
            SQLAlchemyError: If database operation fails
        """
        batch_insight_id = None
        
        try:
            logger.info("Storing batch insight", extra={
                "request_id": request_id,
                "batch_date": batch_data.get("batch_date"),
                "total_reviews": batch_data.get("total_reviews"),
                "step": "batch_insight_start"
            })
            
            # Parse batch_date
            from datetime import date
            batch_date_str = batch_data.get("batch_date")
            if isinstance(batch_date_str, str):
                batch_date = datetime.strptime(batch_date_str, "%Y-%m-%d").date()
            elif isinstance(batch_date_str, date):
                batch_date = batch_date_str
            else:
                batch_date = datetime.now(timezone.utc).date()
            
            # Create BatchInsight record
            batch_insight = BatchInsight(
                batch_date=batch_date,
                total_reviews=batch_data.get("total_reviews", 0),
                sentiment_distribution=batch_data.get("sentiment_distribution", {}),
                topic_distribution=batch_data.get("topic_distribution", {}),
                severity_distribution=batch_data.get("severity_distribution", {}),
                intent_distribution=batch_data.get("intent_distribution", {}),
                top_topics=batch_data.get("top_topics", []),
                top_emotional_triggers=batch_data.get("top_emotional_triggers", []),
                clusters=batch_data.get("clusters"),
                prioritized_actions=batch_data.get("prioritized_actions"),
                generated_hooks=batch_data.get("generated_hooks")
            )
            
            session.add(batch_insight)
            await session.flush()
            batch_insight_id = batch_insight.id
            
            logger.info("BatchInsight stored", extra={
                "request_id": request_id,
                "batch_insight_id": batch_insight_id,
                "batch_date": str(batch_date),
                "step": "batch_insight_complete"
            })
            
            return batch_insight_id
            
        except SQLAlchemyError as e:
            logger.error("Database error storing batch insight", extra={
                "request_id": request_id,
                "error": str(e),
                "step": "database_error"
            }, exc_info=True)
            raise
        except Exception as e:
            logger.error("Unexpected error storing batch insight", extra={
                "request_id": request_id,
                "error": str(e),
                "step": "unexpected_error"
            }, exc_info=True)
            raise

