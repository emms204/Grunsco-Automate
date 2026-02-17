"""Pydantic models for API request/response schemas."""
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class ReviewTaxonomy(BaseModel):
    """Structured taxonomy schema with validation."""
    sentiment: Literal["positive", "neutral", "negative"]
    sentiment_confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0.0-1.0")
    topic: List[Literal[
        "taste", "shipping", "digestion", "subscription",
        "efficacy", "price", "packaging", "side_effects", "other"
    ]] = Field(..., min_items=1, description="Topics mentioned in review")
    severity: Literal["low", "medium", "high"]
    severity_rationale: str = Field(..., description="Brief explanation for severity classification")
    intent: Literal[
        "complaint", "question", "praise",
        "refund_request", "cancellation_risk"
    ]
    action: Literal["respond", "escalate", "log_only", "tag_for_marketing"]
    key_phrases: List[str] = Field(default_factory=list, description="Extracted key phrases")
    emotional_triggers: List[str] = Field(default_factory=list, description="Emotional triggers identified")


class ResponseOutput(BaseModel):
    """Structured response output with validation."""
    action: Literal["respond", "escalate"]
    response: Optional[str] = Field(None, description="Generated response text or null if escalated")
    tone: Literal["friendly", "empathetic", "appreciative"] = Field(default="friendly")
    next_steps: str = Field(default="support@gruns.co", description="Next steps for customer")
    reason: Optional[str] = Field(None, description="Reason for escalation if action=escalate")


# Request models
class ClassifyRequest(BaseModel):
    """Request model for review classification."""
    review_text: str = Field(..., description="The review content")
    rating: Optional[int] = Field(None, ge=1, le=5, description="Star rating (1-5)")
    product: Optional[str] = Field(None, description="Product name/ID")
    date: Optional[str] = Field(None, description="Review date")


class GenerateResponseRequest(BaseModel):
    """Request model for response generation."""
    review_text: str = Field(..., description="The review content")
    taxonomy: dict = Field(..., description="Taxonomy classification from classify endpoint")
    rating: Optional[int] = Field(None, ge=1, le=5, description="Star rating (1-5)")
    product: Optional[str] = Field(None, description="Product name/ID")


# Response models
class ClassifyResponse(BaseModel):
    """Response model for classification."""
    taxonomy: ReviewTaxonomy
    cached: bool = False


class GenerateResponseResponse(BaseModel):
    """Response model for response generation."""
    response: ResponseOutput
    cached: bool = False


# Process Review models
class ProcessReviewResponse(BaseModel):
    """Response model for process-review endpoint - consolidated preprocessing."""
    # Review data (normalized)
    review_id: Optional[str] = Field(None, description="Unique review identifier")
    review_text: str = Field(..., description="The review content")
    rating: Optional[int] = Field(None, ge=1, le=5, description="Star rating (1-5)")
    product: Optional[str] = Field(None, description="Product name/ID")
    reviewer_id: Optional[str] = Field(None, description="Reviewer identifier")
    source: str = Field(default="webhook", description="Data source")
    review_date: Optional[str] = Field(None, description="Review date (YYYY-MM-DD)")
    received_at: str = Field(..., description="ISO timestamp when review was received")
    
    # Taxonomy (from classification)
    taxonomy: dict = Field(..., description="Taxonomy classification results")
    
    # Guardrail check
    guardrail_check: dict = Field(..., description="Guardrail check results (hit, reason)")
    
    # Routing decision
    routing: dict = Field(..., description="Routing decision (escalate, respond, log_only)")
    
    # Metadata
    classified_at: str = Field(..., description="ISO timestamp when classification completed")
    processed: bool = Field(default=True, description="Whether processing completed successfully")


# Prepare Slack models
class PrepareSlackResponse(BaseModel):
    """Response model for prepare-slack endpoint - consolidated Slack message formatting."""
    review_id: str = Field(..., description="Review ID for linking to database")
    alert_type: str = Field(..., description="Type of alert: 'escalation' or 'response_approval'")
    priority: str = Field(..., description="Priority level: 'high' or 'medium'")
    review_text: str = Field(..., description="The review content")
    rating: Optional[int] = Field(None, description="Star rating (1-5)")
    product: Optional[str] = Field(None, description="Product name/ID")
    timestamp: str = Field(..., description="ISO timestamp")
    
    # Escalation-specific fields
    taxonomy: Optional[dict] = Field(None, description="Taxonomy data (for escalations)")
    guardrail_reason: Optional[str] = Field(None, description="Guardrail hit reason")
    escalation_reason: Optional[str] = Field(None, description="Reason for escalation")
    action_required: Optional[str] = Field(None, description="Action required message")
    
    # Response approval-specific fields
    taxonomy_summary: Optional[str] = Field(None, description="Summary of taxonomy (for response approvals)")
    draft_response: Optional[str] = Field(None, description="Generated draft response")
    response_tone: Optional[str] = Field(None, description="Tone of the response")
    next_steps: Optional[str] = Field(None, description="Next steps for customer")
    approval_needed: Optional[bool] = Field(None, description="Whether approval is needed")


# Batch Insights models
class Cluster(BaseModel):
    """Cluster of similar reviews."""
    label: str = Field(..., description="Descriptive cluster name")
    sentiment: Literal["positive", "neutral", "negative"] = Field(..., description="Overall sentiment of cluster")
    topic: str = Field(..., description="Main topic of the cluster")
    percentage: float = Field(..., ge=0.0, le=100.0, description="Percentage of reviews in this cluster")
    count: int = Field(..., ge=0, description="Number of reviews in this cluster")
    description: str = Field(..., description="Detailed description of the cluster")
    example_reviews: List[str] = Field(default_factory=list, description="Example review texts from this cluster")


class PrioritizedAction(BaseModel):
    """Prioritized action recommendation."""
    action: str = Field(..., description="Specific actionable recommendation")
    priority: Literal["high", "medium", "low"] = Field(..., description="Priority level")
    rationale: str = Field(..., description="Why this action is important")
    affected_cluster: Optional[str] = Field(None, description="Cluster name this action addresses")


class EmotionalTrigger(BaseModel):
    """Emotional trigger identified from reviews."""
    trigger: str = Field(..., description="Trigger name")
    impact: Literal["high", "medium", "low"] = Field(..., description="Impact level")
    description: str = Field(..., description="Description of emotional impact")


class BatchInsights(BaseModel):
    """Structured insights from batch review analysis."""
    clusters: List[Cluster] = Field(default_factory=list, description="Identified review clusters")
    prioritized_actions: List[PrioritizedAction] = Field(default_factory=list, description="Prioritized action recommendations")
    top_emotional_triggers: List[EmotionalTrigger] = Field(default_factory=list, description="Top emotional triggers")


class MarketingHooks(BaseModel):
    """Marketing creative angles generated from positive reviews."""
    ad_hooks: List[str] = Field(default_factory=list, description="Compelling ad headlines")
    email_subject_lines: List[str] = Field(default_factory=list, description="Email subject lines")
    social_captions: List[str] = Field(default_factory=list, description="Social media captions")
    value_propositions: List[str] = Field(default_factory=list, description="Value proposition statements")
    creative_angles: List[str] = Field(default_factory=list, description="Creative marketing angles")

