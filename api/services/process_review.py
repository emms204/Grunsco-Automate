"""Service for processing reviews end-to-end (ingest, classify, guardrails, routing, storage)."""
import logging
import uuid
import re
from datetime import datetime
from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession

from api.services.classification import ClassificationService
from api.services.database_service import DatabaseService
from api.models.schemas import ReviewTaxonomy
from api.core.database import request_id

logger = logging.getLogger(__name__)


class ProcessReviewService:
    """Service for processing reviews with all preprocessing logic."""
    
    # Guardrail keywords for safety checks
    GUARDRAIL_KEYWORDS = {
        "medical": [
            "allergic reaction", "allergy", "hives", "rash", "swelling",
            "emergency room", "hospital", "doctor", "pregnancy",
            "pregnant", "breastfeeding", "medication", "prescription",
            "drug interaction", "side effect", "adverse reaction"
        ],
        "legal": [
            "lawsuit", "sue", "suing", "legal action", "attorney",
            "lawyer", "fraud", "false advertising"
        ],
        "safety": [
            "unsafe", "dangerous", "harmful", "toxic", "contaminated",
            "expired", "mold", "recall", "injury", "injured"
        ]
    }
    
    def __init__(self):
        self.classification_service = ClassificationService()
        self.database_service = DatabaseService()
    
    def normalize_review_data(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize and extract review data from webhook body.
        
        Handles various field name variations and sets defaults.
        """
        # Extract with fallbacks for different field names
        review_data = {
            "review_text": (
                body.get("review_text") or 
                body.get("text") or 
                body.get("review") or 
                ""
            ),
            "rating": (
                body.get("rating") or 
                body.get("stars") or 
                None
            ),
            "product": (
                body.get("product") or 
                body.get("product_name") or 
                "Unknown"
            ),
            "date": (
                body.get("date") or 
                body.get("review_date") or 
                datetime.now().strftime("%Y-%m-%d")
            ),
            "reviewer_id": (
                body.get("reviewer_id") or 
                body.get("user_id") or 
                body.get("customer_id") or 
                "unknown"
            ),
            "source": body.get("source") or "webhook",
            "received_at": datetime.now().isoformat()
        }
        
        # Preserve review_id if it exists (e.g., from batch processing)
        if "review_id" in body:
            review_data["review_id"] = body["review_id"]
        
        # Validate required field
        if not review_data["review_text"]:
            raise ValueError("Missing required field: review_text")
        
        return review_data
    
    def check_guardrails(self, review_text: str) -> Dict[str, Any]:
        """
        Check review text for guardrail keywords using whole-word matching.
        
        Returns dict with 'hit' (bool) and 'reason' (str or None).
        """
        review_text_lower = review_text.lower()
        
        for category, keywords in self.GUARDRAIL_KEYWORDS.items():
            for keyword in keywords:
                keyword_lower = keyword.lower()
                # Use word boundaries for whole-word matching
                # Escape special regex characters in the keyword
                keyword_escaped = re.escape(keyword_lower)
                # Match whole words (word boundaries on both sides)
                pattern = r'\b' + keyword_escaped + r'\b'
                if re.search(pattern, review_text_lower):
                    return {
                        "hit": True,
                        "reason": f"{category} keyword: {keyword}"
                    }
        
        return {
            "hit": False,
            "reason": None
        }
    
    def determine_routing(
        self,
        taxonomy: ReviewTaxonomy,
        guardrail_hit: bool
    ) -> Dict[str, bool]:
        """
        Determine routing decision based on taxonomy and guardrails.
        
        Returns dict with 'escalate', 'respond', 'log_only' flags.
        
        Priority order:
        1. Guardrail hit → always escalate
        2. High severity → always escalate
        3. Refund/cancellation intent → always escalate
        4. LLM action recommendation → respect it
        """
        # Escalate if:
        # - Guardrail hit (safety override)
        # - High severity (safety override)
        # - Refund request or cancellation risk (business override)
        # - Taxonomy action is escalate (LLM recommendation)
        should_escalate = (
            guardrail_hit or
            taxonomy.severity == "high" or
            taxonomy.intent in ["refund_request", "cancellation_risk"] or
            taxonomy.action == "escalate"
        )
        
        # If escalated, don't respond or log only
        if should_escalate:
            return {
                "escalate": True,
                "respond": False,
                "log_only": False
            }
        
        # Respect LLM's action recommendation
        # If LLM says "respond" → respond
        # If LLM says "log_only" → log only
        # If LLM says "tag_for_marketing" → log only (marketing handles it)
        if taxonomy.action == "respond":
            should_respond = True
            log_only = False
        elif taxonomy.action == "log_only":
            should_respond = False
            log_only = True
        elif taxonomy.action == "tag_for_marketing":
            should_respond = False
            log_only = True
        else:
            # Fallback: if action is "escalate" but we didn't escalate above,
            # treat as log_only (shouldn't happen, but safety fallback)
            should_respond = False
            log_only = True
        
        return {
            "escalate": False,
            "respond": should_respond,
            "log_only": log_only
        }
    
    async def process_review(
        self,
        session: AsyncSession,
        body: Dict[str, Any],
        generate_review_id: bool = True
    ) -> Dict[str, Any]:
        """
        Process a review end-to-end: ingest, classify, guardrails, routing, storage.
        
        Args:
            session: Database session
            body: Raw webhook body data
            generate_review_id: Whether to generate a unique review_id
        
        Returns:
            Dict with all processed data ready for n8n workflow
        """
        req_id = request_id.get()
        
        try:
            logger.info("Starting review processing", extra={
                "request_id": req_id,
                "step": "start",
                "reviewer_id": body.get("reviewer_id", "unknown")
            })
            
            # Step 1: Normalize review data
            logger.debug("Normalizing review data", extra={
                "request_id": req_id,
                "step": "normalize"
            })
            review_data = self.normalize_review_data(body)
            
            # Step 2: Generate unique review_id if needed
            if generate_review_id or "review_id" not in review_data:
                review_id = f"{review_data['reviewer_id']}_{int(datetime.now().timestamp() * 1000)}"
                review_data["review_id"] = review_id
                logger.debug("Generated review_id", extra={
                    "request_id": req_id,
                    "review_id": review_id,
                    "step": "generate_id"
                })
            
            # Step 3: Classify review
            logger.info("Classifying review", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "classification"
            })
            try:
                taxonomy = await self.classification_service.classify_review_async(
                    review_text=review_data["review_text"],
                    rating=review_data["rating"],
                    product=review_data["product"],
                    date=review_data["date"]
                )
                logger.info("Classification completed", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "sentiment": taxonomy.sentiment,
                    "severity": taxonomy.severity,
                    "step": "classification_complete"
                })
            except Exception as e:
                # Fallback taxonomy on classification failure
                logger.warning("Classification failed, using fallback", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "error": str(e),
                    "step": "classification_fallback"
                }, exc_info=True)
                taxonomy = ReviewTaxonomy(
                    sentiment="neutral",
                    sentiment_confidence=0.5,
                    topic=["other"],
                    severity="medium",
                    severity_rationale=f"Classification failed: {str(e)}",
                    intent="question",
                    action="escalate",
                    key_phrases=[],
                    emotional_triggers=[]
                )
            
            # Step 4: Check guardrails
            logger.debug("Checking guardrails", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "guardrails"
            })
            guardrail_check = self.check_guardrails(review_data["review_text"])
            if guardrail_check["hit"]:
                logger.warning("Guardrail hit detected", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "reason": guardrail_check["reason"],
                    "step": "guardrail_hit"
                })
            
            # Step 5: Determine routing
            logger.debug("Determining routing", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "routing"
            })
            routing = self.determine_routing(
                taxonomy=taxonomy,
                guardrail_hit=guardrail_check["hit"]
            )
            logger.info("Routing determined", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "escalate": routing["escalate"],
                "respond": routing["respond"],
                "log_only": routing["log_only"],
                "step": "routing_complete"
            })
            
            # Step 6: Format review_date for database (YYYY-MM-DD)
            review_date = None
            if review_data.get("date"):
                try:
                    # Try parsing ISO format or other common formats
                    date_obj = datetime.fromisoformat(review_data["date"].replace("Z", "+00:00"))
                    review_date = date_obj.strftime("%Y-%m-%d")
                except:
                    try:
                        # Try parsing as date string
                        date_obj = datetime.strptime(review_data["date"], "%Y-%m-%d")
                        review_date = review_data["date"]
                    except:
                        review_date = None
            
            # Step 7: Store in database
            logger.info("Storing review in database", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "database_storage"
            })
            try:
                # Ensure review_id exists (should always be set by now, but safety check)
                if "review_id" not in review_data:
                    review_data["review_id"] = f"{review_data['reviewer_id']}_{int(datetime.now().timestamp() * 1000)}"
                    logger.warning("review_id was missing, generated one", extra={
                        "request_id": req_id,
                        "review_id": review_data["review_id"],
                        "step": "review_id_fallback"
                    })
                
                review_ingestion_id, review_classification_id = await self.database_service.store_review(
                    session=session,
                    review_data={
                        "review_id": review_data["review_id"],
                        "source": review_data["source"],
                        "review_text": review_data["review_text"],
                        "rating": review_data["rating"],
                        "product": review_data["product"],
                        "reviewer_id": review_data["reviewer_id"],
                        "review_date": review_date
                    },
                    taxonomy={
                        "sentiment": taxonomy.sentiment,
                        "sentiment_confidence": taxonomy.sentiment_confidence,
                        "topic": taxonomy.topic,
                        "severity": taxonomy.severity,
                        "severity_rationale": taxonomy.severity_rationale,
                        "intent": taxonomy.intent,
                        "action": taxonomy.action,
                        "key_phrases": taxonomy.key_phrases,
                        "emotional_triggers": taxonomy.emotional_triggers
                    },
                    guardrail_check=guardrail_check,
                    routing=routing,
                    request_id=req_id
                )
                logger.info("Review stored successfully", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "review_ingestion_id": review_ingestion_id,
                    "review_classification_id": review_classification_id,
                    "step": "database_storage_complete"
                })
            except Exception as e:
                # Log error but don't fail the request
                # Data processing succeeded, only storage failed
                logger.error("Database storage failed", extra={
                    "request_id": req_id,
                    "review_id": review_data.get("review_id"),
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "step": "database_storage_failed"
                }, exc_info=True)
                # Continue processing - data is still returned to n8n
                # Can be retried later if needed
            
            # Return structured response
            result = {
                # Review data (normalized)
                "review_id": review_data.get("review_id"),
                "review_text": review_data["review_text"],
                "rating": review_data["rating"],
                "product": review_data["product"],
                "reviewer_id": review_data["reviewer_id"],
                "source": review_data["source"],
                "review_date": review_date,
                "received_at": review_data["received_at"],
                
                # Taxonomy (from classification)
                "taxonomy": {
                    "sentiment": taxonomy.sentiment,
                    "sentiment_confidence": taxonomy.sentiment_confidence,
                    "topic": taxonomy.topic,
                    "severity": taxonomy.severity,
                    "severity_rationale": taxonomy.severity_rationale,
                    "intent": taxonomy.intent,
                    "action": taxonomy.action,
                    "key_phrases": taxonomy.key_phrases,
                    "emotional_triggers": taxonomy.emotional_triggers
                },
                
                # Guardrail check
                "guardrail_check": guardrail_check,
                
                # Routing decision
                "routing": routing,
                
                # Metadata
                "classified_at": datetime.now().isoformat(),
                "processed": True
            }
            
            logger.info("Review processing completed successfully", extra={
                "request_id": req_id,
                "review_id": review_data.get("review_id"),
                "step": "complete"
            })
            
            return result
            
        except ValueError as e:
            # Validation errors
            logger.error("Validation error in review processing", extra={
                "request_id": req_id,
                "error": str(e),
                "error_type": "ValidationError",
                "step": "validation_error"
            })
            raise
        except Exception as e:
            # Unexpected errors
            logger.error("Unexpected error in review processing", extra={
                "request_id": req_id,
                "error": str(e),
                "error_type": type(e).__name__,
                "step": "unexpected_error"
            }, exc_info=True)
            raise
