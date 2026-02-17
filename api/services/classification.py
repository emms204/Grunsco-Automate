"""Classification service for review taxonomy."""
import logging
import sys
from typing import Optional
from openai import OpenAI

from api.models.schemas import ReviewTaxonomy
from api.config.settings import settings
from api.core.database import request_id

logger = logging.getLogger(__name__)


class ClassificationService:
    """Service for classifying reviews using OpenAI."""
    
    def __init__(self):
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model
    
    async def classify_review_async(
        self,
        review_text: str,
        rating: Optional[int] = None,
        product: Optional[str] = None,
        date: Optional[str] = None,
        max_retries: int = 3
    ) -> ReviewTaxonomy:
        """
        Classify a review using OpenAI with Pydantic validation (async).
        
        Note: OpenAI SDK is synchronous, but we run it in executor to avoid blocking.
        
        Args:
            review_text: The review content
            rating: Star rating (1-5)
            product: Product name/ID
            date: Review date
            max_retries: Maximum retry attempts on validation failure
        
        Returns:
            ReviewTaxonomy: Validated taxonomy object
        """
        import asyncio
        
        req_id = request_id.get()
        
        # Run synchronous OpenAI call in executor to avoid blocking
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.classify_review(
                review_text=review_text,
                rating=rating,
                product=product,
                date=date,
                max_retries=max_retries
            )
        )
    
    def classify_review(
        self,
        review_text: str,
        rating: Optional[int] = None,
        product: Optional[str] = None,
        date: Optional[str] = None,
        max_retries: int = 3
    ) -> ReviewTaxonomy:
        """
        Classify a review using OpenAI with Pydantic validation (synchronous).
        
        Args:
            review_text: The review content
            rating: Star rating (1-5)
            product: Product name/ID
            date: Review date
            max_retries: Maximum retry attempts on validation failure
        
        Returns:
            ReviewTaxonomy: Validated taxonomy object
        """
        req_id = request_id.get()
        
        # Build prompt
        rating_str = f"{rating} stars" if rating else "No rating"
        product_str = product or "Unknown product"
        date_str = date or "Unknown date"
        
        system_prompt = """You are an expert at analyzing customer reviews for supplement and wellness products. 
Your task is to classify reviews using a structured taxonomy schema.
Be precise and consistent in your classification."""

        user_prompt = f"""Review the following customer review:

Review Text: {review_text}
Rating: {rating_str}
Product: {product_str}
Date: {date_str}

Classify this review according to the taxonomy schema.

Guidelines:
- sentiment: Overall sentiment (positive/neutral/negative)
- sentiment_confidence: Confidence 0.0-1.0
- topic: Array of topics (can be multiple: taste, shipping, digestion, subscription, efficacy, price, packaging, side_effects, other)
- severity: low (minor), medium (affects satisfaction), high (serious concerns, potential harm)
- severity_rationale: Brief explanation (e.g., "High due to mention of allergic reaction")
- intent: complaint, question, praise, refund_request, cancellation_risk
- action: respond (for low/med severity safe cases), escalate (high severity/sensitive), log_only (archive), tag_for_marketing (positive testimonials)
- key_phrases: Extract 2-5 key phrases from the review
- emotional_triggers: Identify emotional triggers (e.g., "energy boost", "taste issues")
"""

        # Retry loop with validation
        for attempt in range(max_retries):
            try:
                logger.debug("OpenAI API call attempt", extra={
                    "request_id": req_id,
                    "attempt": attempt + 1,
                    "max_retries": max_retries,
                    "step": "openai_call"
                })
                
                # Call OpenAI API with structured outputs - pass Pydantic model directly!
                response = self.client.chat.completions.parse(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.3,
                    response_format=ReviewTaxonomy
                )
                
                # Extract parsed Pydantic model directly - no JSON parsing needed!
                message = response.choices[0].message
                if message.parsed:
                    logger.debug("OpenAI API call successful", extra={
                        "request_id": req_id,
                        "attempt": attempt + 1,
                        "sentiment": message.parsed.sentiment,
                        "step": "openai_success"
                    })
                    return message.parsed
                else:
                    raise ValueError("Failed to parse response into Pydantic model")
                
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning("OpenAI API call failed, retrying", extra={
                        "request_id": req_id,
                        "attempt": attempt + 1,
                        "max_retries": max_retries,
                        "error": str(e),
                        "step": "openai_retry"
                    })
                    continue
                else:
                    # Last attempt failed - return safe fallback
                    logger.error("OpenAI API call failed after all retries", extra={
                        "request_id": req_id,
                        "max_retries": max_retries,
                        "error": str(e),
                        "step": "openai_failed"
                    }, exc_info=True)
                    return ReviewTaxonomy(
                        sentiment="neutral",
                        sentiment_confidence=0.5,
                        topic=["other"],
                        severity="medium",
                        severity_rationale="Classification failed - defaulting to medium severity",
                        intent="question",
                        action="escalate",
                        key_phrases=[],
                        emotional_triggers=[]
                    )
        
        # Should never reach here, but just in case
        raise Exception("Classification failed after all retries")
