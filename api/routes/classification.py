"""Classification API routes."""
import logging
import uuid
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import JSONResponse

from api.models.schemas import ClassifyRequest, ClassifyResponse
from api.services.classification import ClassificationService
from api.services.cache import cache_service
from api.core.database import request_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/classify", tags=["Classification"])
classification_service = ClassificationService()


@router.post("", response_model=ClassifyResponse)
async def classify_review(request: ClassifyRequest):
    """
    Classify a customer review into taxonomy categories.
    
    Returns structured taxonomy with sentiment, topics, severity, intent, and action.
    """
    # Generate request ID for tracking
    req_id = str(uuid.uuid4())
    request_id.set(req_id)
    
    try:
        logger.info("Classification request received", extra={
            "request_id": req_id,
            "endpoint": "/classify",
            "method": "POST",
            "review_text_length": len(request.review_text),
            "step": "request_received"
        })
        
        # Check cache
        cache_key = cache_service._generate_key("classify", request.model_dump())
        cached_result = cache_service.get(cache_key)
        
        if cached_result:
            logger.info("Classification cache hit", extra={
                "request_id": req_id,
                "cache_key": cache_key,
                "step": "cache_hit"
            })
            return ClassifyResponse(taxonomy=cached_result, cached=True)
        
        logger.debug("Classification cache miss, calling OpenAI", extra={
            "request_id": req_id,
            "cache_key": cache_key,
            "step": "cache_miss"
        })
        
        # Classify review (async)
        taxonomy = await classification_service.classify_review_async(
            review_text=request.review_text,
            rating=request.rating,
            product=request.product,
            date=request.date
        )
        
        # Cache result
        cache_service.set(cache_key, taxonomy)
        
        logger.info("Classification completed successfully", extra={
            "request_id": req_id,
            "sentiment": taxonomy.sentiment,
            "severity": taxonomy.severity,
            "cached": False,
            "step": "complete"
        })
        
        return ClassifyResponse(taxonomy=taxonomy, cached=False)
        
    except Exception as e:
        logger.error("Classification failed", extra={
            "request_id": req_id,
            "error": str(e),
            "error_type": type(e).__name__,
            "step": "error"
        }, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Classification failed: {str(e)}"
        )
