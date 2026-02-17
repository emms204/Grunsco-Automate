"""Service for preparing Slack messages from processed review data."""
import logging
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from api.services.response_generation import ResponseGenerationService
from api.services.database_service import DatabaseService
from api.core.database import request_id

logger = logging.getLogger(__name__)


class PrepareSlackService:
    """Service for preparing Slack notification messages."""
    
    def __init__(self, db_session: Optional[AsyncSession] = None):
        self.response_service = ResponseGenerationService()
        self.db_session = db_session
        self.db_service = DatabaseService() if db_session else None
    
    async def format_escalation_alert(self, review_data: Dict[str, Any]) -> Dict[str, Any]:
        """Format escalation alert for Slack."""
        req_id = request_id.get()
        
        taxonomy = review_data.get("taxonomy", {})
        guardrail = review_data.get("guardrail_check", {})
        
        logger.debug("Formatting escalation alert", extra={
            "request_id": req_id,
            "review_id": review_data.get("review_id"),
            "step": "format_escalation"
        })
        
        return {
            "review_id": review_data.get("review_id", ""),
            "alert_type": "escalation",
            "priority": "high",
            "review_text": review_data.get("review_text", ""),
            "rating": review_data.get("rating"),
            "product": review_data.get("product", "Unknown"),
            "taxonomy": taxonomy,
            "guardrail_reason": guardrail.get("reason"),
            "escalation_reason": taxonomy.get("severity_rationale", "High severity"),
            "action_required": "Human review needed - sensitive content or high severity",
            "timestamp": review_data.get("classified_at", "")
        }
    
    async def format_response_approval(
        self,
        review_data: Dict[str, Any],
        response_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Format response approval message for Slack."""
        req_id = request_id.get()
        
        taxonomy = review_data.get("taxonomy", {})
        
        logger.debug("Formatting response approval", extra={
            "request_id": req_id,
            "review_id": review_data.get("review_id"),
            "step": "format_response_approval"
        })
        
        # Build taxonomy summary
        topics = taxonomy.get("topic", [])
        topic_str = ", ".join(topics) if topics else "other"
        taxonomy_summary = (
            f"{taxonomy.get('sentiment', 'unknown')} - "
            f"{topic_str} - "
            f"{taxonomy.get('severity', 'medium')} severity"
        )
        
        return {
            "review_id": review_data.get("review_id", ""),
            "alert_type": "response_approval",
            "priority": "high" if taxonomy.get("severity") == "high" else "medium",
            "review_text": review_data.get("review_text", ""),
            "rating": review_data.get("rating"),
            "product": review_data.get("product", "Unknown"),
            "taxonomy_summary": taxonomy_summary,
            "draft_response": response_data.get("response"),
            "response_tone": response_data.get("tone", "friendly"),
            "next_steps": response_data.get("next_steps", "support@gruns.co"),
            "escalation_reason": response_data.get("reason"),
            "approval_needed": response_data.get("action") == "respond",
            "timestamp": review_data.get("classified_at", "")
        }
    
    async def prepare_slack_message(self, review_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Prepare Slack message from processed review data.
        
        If escalated: formats escalation alert
        If not escalated: generates response and formats approval message
        
        Args:
            review_data: Processed review data from process-review endpoint
        
        Returns:
            Formatted data ready for Slack notification
        """
        req_id = request_id.get()
        
        logger.info("Preparing Slack message", extra={
            "request_id": req_id,
            "review_id": review_data.get("review_id"),
            "step": "prepare_slack_start"
        })
        
        routing = review_data.get("routing", {})
        is_escalated = routing.get("escalate", False)
        
        if is_escalated:
            # Format escalation alert
            logger.info("Preparing escalation alert", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "escalation_alert"
            })
            result = await self.format_escalation_alert(review_data)
            logger.info("Escalation alert prepared", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "escalation_alert_complete"
            })
            return result
        else:
            # Generate response first
            logger.info("Generating response for Slack", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "response_generation"
            })
            try:
                response_output = await self.response_service.generate_response_async(
                    review_text=review_data.get("review_text", ""),
                    taxonomy=review_data.get("taxonomy", {}),
                    rating=review_data.get("rating"),
                    product=review_data.get("product")
                )
                
                # Convert Pydantic model to dict
                response_data = {
                    "action": response_output.action,
                    "response": response_output.response,
                    "tone": response_output.tone,
                    "next_steps": response_output.next_steps,
                    "reason": response_output.reason
                }
                
                logger.info("Response generated successfully", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "action": response_output.action,
                    "step": "response_generation_complete"
                })
                
                # Store ReviewResponse in database if action is "respond"
                if self.db_service and self.db_session and response_output.action == "respond":
                    try:
                        await self.db_service.store_review_response(
                            session=self.db_session,
                            review_id=review_data.get("review_id", ""),
                            response_data=response_data,
                            request_id=req_id
                        )
                        await self.db_session.commit()
                        logger.info("ReviewResponse stored in database", extra={
                            "request_id": req_id,
                            "review_id": review_data.get("review_id"),
                            "step": "review_response_stored"
                        })
                    except Exception as e:
                        # Don't fail the request if storage fails
                        await self.db_session.rollback()
                        logger.error("Failed to store ReviewResponse", extra={
                            "request_id": req_id,
                            "review_id": review_data.get("review_id"),
                            "error": str(e),
                            "step": "review_response_storage_failed"
                        }, exc_info=True)
                
            except Exception as e:
                # Fallback if response generation fails
                logger.error("Response generation failed, using fallback", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "error": str(e),
                    "step": "response_generation_fallback"
                }, exc_info=True)
                response_data = {
                    "action": "escalate",
                    "response": None,
                    "tone": "friendly",
                    "next_steps": "support@gruns.co",
                    "reason": f"Response generation failed: {str(e)}"
                }
            
            # Format response approval message
            logger.info("Formatting response approval message", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "format_response_approval"
            })
            result = await self.format_response_approval(review_data, response_data)
            logger.info("Response approval message prepared", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "format_response_approval_complete"
            })
            return result
