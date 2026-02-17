"""Response generation API routes."""
import logging
import uuid
from fastapi import APIRouter, HTTPException, status

from api.models.schemas import GenerateResponseRequest, GenerateResponseResponse
from api.services.response_generation import ResponseGenerationService
from api.services.cache import cache_service
from api.core.database import request_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/generate-response", tags=["Response Generation"])
response_service = ResponseGenerationService()


@router.post("", response_model=GenerateResponseResponse)
async def generate_response(request: GenerateResponseRequest):
    """
    Generate a customer service response for a review.
    
    Uses the taxonomy classification to generate a brand-appropriate response
    with safety guardrails.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Response generation request received", extra={
            "request_id": req_id,
            "endpoint": "/generate-response",
            "method": "POST",
            "review_text_length": len(request.review_text),
            "sentiment": request.taxonomy.get("sentiment") if isinstance(request.taxonomy, dict) else "unknown",
            "step": "request_received"
        })
        
        # Check cache
        cache_key = cache_service._generate_key("response", request.model_dump())
        cached_result = cache_service.get(cache_key)
        
        if cached_result:
            logger.info("Response generation cache hit", extra={
                "request_id": req_id,
                "cache_key": cache_key,
                "step": "cache_hit"
            })
            return GenerateResponseResponse(response=cached_result, cached=True)
        
        logger.debug("Response generation cache miss, calling OpenAI", extra={
            "request_id": req_id,
            "cache_key": cache_key,
            "step": "cache_miss"
        })
        
        # Generate response (async)
        response_output = await response_service.generate_response_async(
            review_text=request.review_text,
            taxonomy=request.taxonomy,
            rating=request.rating,
            product=request.product
        )
        
        # Cache result
        cache_service.set(cache_key, response_output)
        
        logger.info("Response generation completed successfully", extra={
            "request_id": req_id,
            "action": response_output.action,
            "has_response": bool(response_output.response),
            "cached": False,
            "step": "complete"
        })
        
        return GenerateResponseResponse(response=response_output, cached=False)
        
    except Exception as e:
        logger.error("Response generation failed", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": type(e).__name__,
            "step": "error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Response generation failed: {str(e)}"
        )
