"""Response generation service."""
import logging
import sys
import asyncio
from typing import Optional
from openai import OpenAI

from api.models.schemas import ResponseOutput
from api.config.settings import settings
from api.core.database import request_id

logger = logging.getLogger(__name__)


class ResponseGenerationService:
    """Service for generating customer service responses."""
    
    def __init__(self):
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model
    
    async def generate_response_async(
        self,
        review_text: str,
        taxonomy: dict,
        rating: Optional[int] = None,
        product: Optional[str] = None,
        max_retries: int = 3
    ) -> ResponseOutput:
        """
        Generate customer service response with safety guardrails (async).
        
        Note: OpenAI SDK is synchronous, but we run it in executor to avoid blocking.
        
        Args:
            review_text: The review content
            taxonomy: Taxonomy classification dict
            rating: Star rating
            product: Product name/ID
            max_retries: Maximum retry attempts
        
        Returns:
            ResponseOutput: Validated response object
        """
        # Run synchronous OpenAI call in executor to avoid blocking
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.generate_response(
                review_text=review_text,
                taxonomy=taxonomy,
                rating=rating,
                product=product,
                max_retries=max_retries
            )
        )
    
    def generate_response(
        self,
        review_text: str,
        taxonomy: dict,
        rating: Optional[int] = None,
        product: Optional[str] = None,
        max_retries: int = 3
    ) -> ResponseOutput:
        """
        Generate customer service response with safety guardrails (synchronous).
        
        Args:
            review_text: The review content
            taxonomy: Taxonomy classification dict
            rating: Star rating
            product: Product name/ID
            max_retries: Maximum retry attempts
        
        Returns:
            ResponseOutput: Validated response object
        """
        req_id = request_id.get()
        
        system_prompt = """You are a customer service representative for Grüns, a premium supplement brand.

Your task is to generate friendly, helpful, brand-appropriate responses to customer reviews.

CRITICAL SAFETY RULES:
- NEVER provide medical advice, diagnosis, or treatment recommendations
- NEVER make health claims or guarantees about product effects
- If review mentions allergic reactions, side effects, pregnancy, medication interactions, legal threats, or safety concerns: REFUSE to generate a response and escalate
- Always offer next steps (support email, refund policy)
- Keep responses to 2-3 sentences
- Be friendly, empathetic, and solution-oriented
- Never be defensive or dismissive"""

        user_prompt = f"""Generate a customer service response for the following review:

Review: {review_text}
Rating: {rating} stars
Product: {product or 'Unknown'}

Classification:
- Sentiment: {taxonomy.get('sentiment', 'unknown')}
- Topics: {', '.join(taxonomy.get('topic', []))}
- Severity: {taxonomy.get('severity', 'unknown')}
- Intent: {taxonomy.get('intent', 'unknown')}

Brand: Grüns
Support Email: support@gruns.co
Refund Policy: Available within 30 days

IMPORTANT: 
- If review mentions medical issues, allergies, side effects, legal concerns, or safety issues, set action to "escalate" with response as null
- Otherwise, generate a friendly 2-3 sentence response
- Always include next steps
"""

        # Retry loop with validation
        for attempt in range(max_retries):
            try:
                logger.debug("OpenAI response generation attempt", extra={
                    "request_id": req_id,
                    "attempt": attempt + 1,
                    "max_retries": max_retries,
                    "step": "response_generation"
                })
                
                # Call OpenAI API with structured outputs - pass Pydantic model directly!
                response = self.client.chat.completions.parse(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.7,
                    response_format=ResponseOutput
                )
                
                # Extract parsed Pydantic model directly - no JSON parsing needed!
                message = response.choices[0].message
                if message.parsed:
                    logger.debug("Response generation successful", extra={
                        "request_id": req_id,
                        "attempt": attempt + 1,
                        "action": message.parsed.action,
                        "step": "response_generation_success"
                    })
                    return message.parsed
                else:
                    raise ValueError("Failed to parse response into Pydantic model")
                
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning("Response generation failed, retrying", extra={
                        "request_id": req_id,
                        "attempt": attempt + 1,
                        "max_retries": max_retries,
                        "error": str(e),
                        "step": "response_generation_retry"
                    })
                    continue
                else:
                    # Fallback: escalate if we can't generate valid response
                    logger.error("Response generation failed after all retries", extra={
                        "request_id": req_id,
                        "max_retries": max_retries,
                        "error": str(e),
                        "step": "response_generation_failed"
                    }, exc_info=True)
                    return ResponseOutput(
                        action="escalate",
                        response=None,
                        tone="friendly",
                        next_steps="support@gruns.co",
                        reason="Response generation failed - requires human review"
                    )
        
        # Fallback
        return ResponseOutput(
            action="escalate",
            response=None,
            reason="Response generation failed after all retries"
        )
