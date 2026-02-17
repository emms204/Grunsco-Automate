"""SQLAlchemy models for workflow analytics storage."""
from __future__ import annotations

from datetime import datetime, date
from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, 
    String, Text, UniqueConstraint, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.core.database import Base


class ReviewIngestion(Base):
    """Raw review data ingested from webhook."""
    __tablename__ = "review_ingestions"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(32), index=True, default="webhook")
    review_text: Mapped[str] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    product: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    product_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    # Relationships
    classification: Mapped["ReviewClassification"] = relationship(back_populates="review", uselist=False)
    response: Mapped["ReviewResponse"] = relationship(back_populates="review", uselist=False)
    workflow_run: Mapped["WorkflowExecution"] = relationship(back_populates="review", uselist=False)


class ReviewClassification(Base):
    """Classification results from taxonomy classifier API."""
    __tablename__ = "review_classifications"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), unique=True, index=True)
    
    # Taxonomy fields
    sentiment: Mapped[str] = mapped_column(String(24), index=True)
    sentiment_confidence: Mapped[float] = mapped_column(Float)
    topics: Mapped[list[str]] = mapped_column(JSON)  # Array of topics
    severity: Mapped[str] = mapped_column(String(24), index=True)
    severity_rationale: Mapped[str] = mapped_column(Text)
    intent: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    key_phrases: Mapped[list[str]] = mapped_column(JSON, default=list)
    emotional_triggers: Mapped[list[str]] = mapped_column(JSON, default=list)
    
    # Guardrail flags
    guardrail_hit: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    guardrail_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # Routing decision
    routing_escalate: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    routing_respond: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    routing_log_only: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    
    # Metadata
    model_name: Mapped[str] = mapped_column(String(128), default="gpt-4-turbo-preview")
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    classified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    # Relationships
    review: Mapped[ReviewIngestion] = relationship(back_populates="classification")


class ReviewResponse(Base):
    """Generated response from response generator API."""
    __tablename__ = "review_responses"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), unique=True, index=True)
    
    # Response fields
    action: Mapped[str] = mapped_column(String(32), index=True)  # "respond" or "escalate"
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    tone: Mapped[str] = mapped_column(String(32), default="friendly")
    next_steps: Mapped[str] = mapped_column(Text)
    escalation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # Status
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)  # draft, approved, sent, rejected
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    
    # Metadata
    model_name: Mapped[str] = mapped_column(String(128), default="gpt-4-turbo-preview")
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    
    # Relationships
    review: Mapped[ReviewIngestion] = relationship(back_populates="response")


class Escalation(Base):
    """Escalation records for high-severity reviews."""
    __tablename__ = "escalations"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), index=True)
    
    reason: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(24), default="high", index=True)  # high, medium, low
    status: Mapped[str] = mapped_column(String(24), default="open", index=True)  # open, in_progress, resolved, closed
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SlackNotification(Base):
    """Slack notifications sent for reviews."""
    __tablename__ = "slack_notifications"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int | None] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), nullable=True, index=True)  # Nullable for batch notifications
    
    alert_type: Mapped[str] = mapped_column(String(32), index=True)  # escalation, response_approval, batch_completion
    channel: Mapped[str] = mapped_column(String(128))
    message_sent: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    slack_ts: Mapped[str | None] = mapped_column(String(128), nullable=True)  # Slack timestamp
    
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)


class WorkflowExecution(Base):
    """Workflow execution tracking for n8n runs."""
    __tablename__ = "workflow_executions"
    __table_args__ = (
        UniqueConstraint("workflow_name", "execution_id", name="uq_workflow_execution"),
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int | None] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), nullable=True, index=True)
    
    workflow_name: Mapped[str] = mapped_column(String(128), index=True)
    execution_id: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(24), index=True)  # running, success, error, stopped
    
    # Timing
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    
    # Error tracking
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_node: Mapped[str | None] = mapped_column(String(128), nullable=True)
    
    # Metadata
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    
    # Relationships
    review: Mapped[ReviewIngestion | None] = relationship(back_populates="workflow_run")


class APICallLog(Base):
    """Log of API calls to classification and response endpoints."""
    __tablename__ = "api_call_logs"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_fk: Mapped[int | None] = mapped_column(ForeignKey("Grunsco.review_ingestions.id"), nullable=True, index=True)
    
    endpoint: Mapped[str] = mapped_column(String(128), index=True)  # /classify, /generate-response
    method: Mapped[str] = mapped_column(String(16), default="POST")
    
    # Request/Response
    request_payload: Mapped[dict] = mapped_column(JSON)
    response_status: Mapped[int] = mapped_column(Integer, index=True)
    response_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    
    # Performance
    latency_ms: Mapped[int] = mapped_column(Integer, index=True)
    cached: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    
    # Error tracking
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)


class BatchInsight(Base):
    """Batch insights from batch processing workflow."""
    __tablename__ = "batch_insights"
    __table_args__ = (
        {"schema": "Grunsco"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_date: Mapped[date] = mapped_column(Date, index=True)
    
    # Summary statistics
    total_reviews: Mapped[int] = mapped_column(Integer)
    sentiment_distribution: Mapped[dict] = mapped_column(JSON)  # {positive: 50, negative: 30, neutral: 20}
    topic_distribution: Mapped[dict] = mapped_column(JSON)  # {taste: 25, shipping: 15, ...}
    severity_distribution: Mapped[dict] = mapped_column(JSON)  # {low: 60, medium: 30, high: 10}
    intent_distribution: Mapped[dict] = mapped_column(JSON)
    
    # Top items
    top_topics: Mapped[list[dict]] = mapped_column(JSON)  # [{topic: "taste", count: 25, percentage: 25.0}, ...]
    top_emotional_triggers: Mapped[list[dict]] = mapped_column(JSON)
    
    # Clustering results
    clusters: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    prioritized_actions: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    
    # Generated hooks
    generated_hooks: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)


# Indexes for common queries
Index("idx_review_ingestions_ingested_at", ReviewIngestion.ingested_at)
Index("idx_review_classifications_sentiment_severity", ReviewClassification.sentiment, ReviewClassification.severity)
Index("idx_review_classifications_guardrail", ReviewClassification.guardrail_hit)
Index("idx_workflow_executions_status", WorkflowExecution.status)
Index("idx_api_call_logs_endpoint_created", APICallLog.endpoint, APICallLog.created_at)

