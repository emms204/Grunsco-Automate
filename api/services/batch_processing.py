"""Service for batch processing reviews from CSV files."""
import logging
import csv
import io
import uuid
import asyncio
from datetime import datetime, timezone, date
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from sqlalchemy.ext.asyncio import AsyncSession

import json
from openai import OpenAI
from api.config.settings import settings
from api.services.process_review import ProcessReviewService
from api.services.database_service import DatabaseService
from api.services.classification import ClassificationService
from api.models.schemas import BatchInsights, MarketingHooks
from api.core.database import request_id

logger = logging.getLogger(__name__)


class BatchProcessingService:
    """Service for processing batches of reviews in parallel."""
    
    def __init__(self):
        self.process_service = ProcessReviewService()
        self.db_service = DatabaseService()
        self.classification_service = ClassificationService()
        # In-memory job status tracking (in production, use Redis)
        self.job_status: Dict[str, Dict[str, Any]] = {}
    
    @staticmethod
    def calculate_optimal_batch_size(total_reviews: int) -> int:
        """
        Calculate optimal batch size based on total number of reviews.
        
        Larger batches = fewer commits = better performance for large datasets.
        
        Args:
            total_reviews: Total number of reviews to process
            
        Returns:
            Optimal batch size
        """
        if total_reviews <= 10:
            return 10
        elif total_reviews <= 50:
            return 25
        elif total_reviews <= 100:
            return 50
        elif total_reviews <= 1000:
            return 200
        elif total_reviews <= 10000:
            return 1000
        else:
            # For very large datasets, use 2000 as max batch size
            return 5000
    
    def parse_csv(self, csv_content: bytes) -> List[Dict[str, Any]]:
        """
        Parse CSV content and normalize to review format.
        
        Args:
            csv_content: Raw CSV file bytes
            
        Returns:
            List of normalized review dictionaries
        """
        reviews = []
        try:
            # Decode bytes to string
            csv_text = csv_content.decode('utf-8')
            csv_file = io.StringIO(csv_text)
            
            # Try to detect delimiter
            sample = csv_text[:1024]
            delimiter = ',' if sample.count(',') > sample.count(';') else ';'
            
            reader = csv.DictReader(csv_file, delimiter=delimiter)
            
            for idx, row in enumerate(reader, start=1):
                try:
                    # Normalize column names
                    review = {
                        "review_text": (
                            row.get("review_text") or 
                            row.get("Text") or 
                            row.get("text") or 
                            row.get("review") or 
                            row.get("comment") or 
                            ""
                        ),
                        "rating": None,
                        "product": (
                            row.get("product") or 
                            row.get("ProductId") or 
                            row.get("product_name") or 
                            row.get("asin") or 
                            "Unknown"
                        ),
                        "reviewer_id": (
                            row.get("reviewer_id") or 
                            row.get("UserId") or 
                            row.get("user_id") or 
                            row.get("customer_id") or 
                            f"user_{idx}"
                        ),
                        "review_date": None,
                        "source": "batch_csv"
                    }
                    
                    # Parse rating
                    rating_str = row.get("rating") or row.get("Score") or row.get("stars")
                    if rating_str:
                        try:
                            review["rating"] = int(float(rating_str))
                        except (ValueError, TypeError):
                            review["rating"] = None
                    
                    # Parse date
                    date_str = row.get("date") or row.get("Date")
                    if date_str:
                        try:
                            # Try various date formats
                            if date_str.isdigit():
                                # Unix timestamp
                                timestamp = int(date_str)
                                review["review_date"] = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")
                            else:
                                # Try parsing as date string
                                for fmt in ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"]:
                                    try:
                                        dt = datetime.strptime(date_str, fmt)
                                        review["review_date"] = dt.strftime("%Y-%m-%d")
                                        break
                                    except ValueError:
                                        continue
                        except (ValueError, TypeError):
                            review["review_date"] = datetime.now().strftime("%Y-%m-%d")
                    else:
                        review["review_date"] = datetime.now().strftime("%Y-%m-%d")
                    
                    # Only include reviews with actual text
                    if review["review_text"] and len(review["review_text"].strip()) > 10:
                        reviews.append(review)
                        
                except Exception as e:
                    logger.warning(f"Failed to parse row {idx}: {str(e)}")
                    continue
            
            logger.info(f"Parsed {len(reviews)} reviews from CSV")
            return reviews
            
        except Exception as e:
            logger.error(f"Failed to parse CSV: {str(e)}", exc_info=True)
            raise ValueError(f"CSV parsing failed: {str(e)}")
    
    async def process_single_review_classify_only(
        self,
        review: Dict[str, Any],
        job_id: str
    ) -> Dict[str, Any]:
        """
        Process a single review for classification only (no database operations).
        This allows parallel processing without session conflicts.
        
        Args:
            review: Review data dictionary
            job_id: Job ID for tracking
            
        Returns:
            Dictionary with classification result (no DB storage)
        """
        try:
            # Generate review_id if not present
            if not review.get("review_id"):
                review["review_id"] = f"batch-{job_id}-{uuid.uuid4().hex[:8]}"
            
            # Normalize review data
            review_data = self.process_service.normalize_review_data(review)
            review_data["review_id"] = review.get("review_id")
            
            # Classify review (no DB operations)
            taxonomy = await self.classification_service.classify_review_async(
                review_text=review_data["review_text"],
                rating=review_data["rating"],
                product=review_data["product"],
                date=review_data["date"]
            )
            
            # Check guardrails
            guardrail_check = self.process_service.check_guardrails(review_data["review_text"])
            
            # Determine routing
            routing = self.process_service.determine_routing(taxonomy, guardrail_check["hit"])
            
            # Convert taxonomy to dict
            taxonomy_dict = {
                "sentiment": taxonomy.sentiment,
                "sentiment_confidence": taxonomy.sentiment_confidence,
                "topic": taxonomy.topic,
                "severity": taxonomy.severity,
                "severity_rationale": taxonomy.severity_rationale,
                "intent": taxonomy.intent,
                "action": taxonomy.action,
                "key_phrases": taxonomy.key_phrases,
                "emotional_triggers": taxonomy.emotional_triggers
            }
            
            return {
                "success": True,
                "review_id": review_data["review_id"],
                "review_data": review_data,
                "taxonomy": taxonomy_dict,
                "guardrail_check": guardrail_check,
                "routing": routing,
                "review_text": review_data["review_text"],
                "rating": review_data["rating"],
                "product": review_data["product"]
            }
            
        except Exception as e:
            logger.error(f"Failed to classify review: {str(e)}", exc_info=True)
            return {
                "success": False,
                "review_id": review.get("review_id"),
                "error": str(e),
                "taxonomy": {}
            }
    
    async def store_review_to_db(
        self,
        session: AsyncSession,
        classification_result: Dict[str, Any]
    ) -> bool:
        """
        Store a classified review to the database.
        This is called sequentially to avoid session conflicts.
        
        Args:
            session: Database session
            classification_result: Result from process_single_review_classify_only
            
        Returns:
            True if successful, False otherwise
        """
        try:
            if not classification_result.get("success"):
                return False
            
            review_data = classification_result["review_data"]
            taxonomy = classification_result["taxonomy"]
            guardrail_check = classification_result["guardrail_check"]
            routing = classification_result["routing"]
            
            # Store in database (don't commit yet - we'll batch commit)
            await self.db_service.store_review(
                session=session,
                review_data=review_data,
                taxonomy=taxonomy,
                guardrail_check=guardrail_check,
                routing=routing,
                request_id=request_id.get(),
                commit=False  # Batch commit after all reviews in batch
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to store review to database: {str(e)}", exc_info=True)
            return False
    
    async def process_batch_parallel(
        self,
        session: AsyncSession,
        reviews: List[Dict[str, Any]],
        job_id: str,
        batch_size: int = 100,
        max_workers: int = 20
    ) -> Dict[str, Any]:
        """
        Process reviews in parallel batches.
        
        Args:
            session: Database session
            reviews: List of review dictionaries
            job_id: Job ID for tracking
            batch_size: Number of reviews per batch
            max_workers: Maximum concurrent workers
            
        Returns:
            Dictionary with processing results and statistics
        """
        total_reviews = len(reviews)
        processed = 0
        successful = 0
        failed = 0
        all_taxonomies = []
        
        # Update job status
        self.job_status[job_id] = {
            "status": "processing",
            "total": total_reviews,
            "processed": 0,
            "successful": 0,
            "failed": 0,
            "percentage": 0.0,
            "current_batch": 0,
            "total_batches": (total_reviews + batch_size - 1) // batch_size,
            "stage": "processing_reviews"
        }
        
        # Process in batches
        for batch_start in range(0, total_reviews, batch_size):
            batch_end = min(batch_start + batch_size, total_reviews)
            batch_reviews = reviews[batch_start:batch_end]
            batch_num = (batch_start // batch_size) + 1
            
            logger.info(f"Processing batch {batch_num}: reviews {batch_start+1}-{batch_end} of {total_reviews}")
            
            # Update job status
            self.job_status[job_id]["current_batch"] = batch_num
            
            # Step 1: Classify all reviews in parallel (I/O bound, no DB operations)
            classification_tasks = [
                self.process_single_review_classify_only(review, job_id)
                for review in batch_reviews
            ]
            
            classification_results = await asyncio.gather(*classification_tasks, return_exceptions=True)
            
            # Step 2: Store reviews to database sequentially (to avoid session conflicts)
            # We batch the commits for better performance
            batch_successful = 0
            for idx, result in enumerate(classification_results):
                processed += 1
                
                if isinstance(result, Exception):
                    failed += 1
                    logger.error(f"Review classification exception: {str(result)}")
                elif result.get("success"):
                    # Store to database sequentially (deferred commit)
                    try:
                        db_success = await self.store_review_to_db(session, result)
                        
                        if db_success:
                            batch_successful += 1
                            if result.get("taxonomy"):
                                # Store both taxonomy and review data for insights generation
                                all_taxonomies.append({
                                    "taxonomy": result["taxonomy"],
                                    "review_text": result.get("review_text", ""),
                                    "rating": result.get("rating"),
                                    "product": result.get("product")
                                })
                        else:
                            failed += 1
                            logger.warning(f"Review classified but failed to store: {result.get('review_id')}")
                    except Exception as e:
                        failed += 1
                        logger.error(f"Failed to store review {result.get('review_id')}: {str(e)}")
                else:
                    failed += 1
                
                # Update progress (reviews processing: 0-60% of total progress)
                review_progress = (processed / total_reviews) * 60  # Cap at 60% for review processing
                self.job_status[job_id].update({
                    "processed": processed,
                    "successful": successful + batch_successful,
                    "failed": failed,
                    "percentage": round(review_progress, 2),
                    "stage": "processing_reviews"
                })
            
            # Commit entire batch to database (all reviews at once for better performance)
            if batch_successful > 0:
                try:
                    await session.commit()
                    successful += batch_successful
                    logger.info(f"Batch {batch_num} committed to database ({batch_successful} reviews)")
                except Exception as e:
                    await session.rollback()
                    logger.error(f"Failed to commit batch {batch_num}: {str(e)}", exc_info=True)
                    # Mark all successful reviews in this batch as failed since commit failed
                    failed += batch_successful
                    # Remove from taxonomies since they weren't actually stored
                    all_taxonomies = all_taxonomies[:-batch_successful] if len(all_taxonomies) >= batch_successful else []
        
        return {
            "total": total_reviews,
            "processed": processed,
            "successful": successful,
            "failed": failed,
            "taxonomies": all_taxonomies
        }
    
    def aggregate_statistics(self, taxonomies: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Aggregate statistics from processed reviews.
        
        Args:
            taxonomies: List of dictionaries with structure: {taxonomy: {...}, review_text: "...", ...}
            
        Returns:
            Aggregated statistics dictionary
        """
        total = len(taxonomies)
        if total == 0:
            return {
                "total_reviews": 0,
                "sentiment_distribution": {},
                "topic_distribution": {},
                "severity_distribution": {},
                "intent_distribution": {},
                "top_topics": [],
                "top_emotional_triggers": []
            }
        
        sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
        topic_counts = {}
        severity_counts = {"low": 0, "medium": 0, "high": 0}
        intent_counts = {}
        emotional_triggers = {}
        
        for item in taxonomies:
            # Extract taxonomy from the item structure
            tax = item.get("taxonomy", {}) if isinstance(item, dict) and "taxonomy" in item else item
            # Sentiment
            sentiment = tax.get("sentiment", "neutral")
            if sentiment in sentiment_counts:
                sentiment_counts[sentiment] += 1
            else:
                sentiment_counts[sentiment] = 1
            
            # Topics - handle both array and single value
            topics = tax.get("topics") or tax.get("topic") or []
            if isinstance(topics, str):
                topics = [topics]
            elif not isinstance(topics, list):
                topics = []
            for topic in topics:
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
            
            # Severity
            severity = tax.get("severity", "low")
            if severity in severity_counts:
                severity_counts[severity] += 1
            else:
                severity_counts[severity] = 1
            
            # Intent
            intent = tax.get("intent", "question")
            intent_counts[intent] = intent_counts.get(intent, 0) + 1
            
            # Emotional triggers
            triggers = tax.get("emotional_triggers") or []
            if isinstance(triggers, str):
                triggers = [triggers]
            elif not isinstance(triggers, list):
                triggers = []
            for trigger in triggers:
                emotional_triggers[trigger] = emotional_triggers.get(trigger, 0) + 1
        
        # Get top topics
        top_topics = sorted(
            topic_counts.items(),
            key=lambda x: x[1],
            reverse=True
        )[:10]
        top_topics_list = [
            {
                "topic": topic,
                "count": count,
                "percentage": round((count / total) * 100, 1)
            }
            for topic, count in top_topics
        ]
        
        # Get top emotional triggers
        top_triggers = sorted(
            emotional_triggers.items(),
            key=lambda x: x[1],
            reverse=True
        )[:5]
        top_triggers_list = [
            {
                "trigger": trigger,
                "count": count,
                "percentage": round((count / total) * 100, 1)
            }
            for trigger, count in top_triggers
        ]
        
        return {
            "total_reviews": total,
            "sentiment_distribution": sentiment_counts,
            "topic_distribution": topic_counts,
            "severity_distribution": severity_counts,
            "intent_distribution": intent_counts,
            "top_topics": top_topics_list,
            "top_emotional_triggers": top_triggers_list
        }
    
    async def generate_insights(
        self,
        taxonomies: List[Dict[str, Any]],
        summary: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Generate insights using LLM.
        
        Args:
            taxonomies: List of dictionaries with taxonomy and review_text
            summary: Aggregated statistics
            
        Returns:
            Dictionary with clusters, prioritized actions, and generated hooks
        """

        
        req_id = request_id.get()
        
        try:
            # Initialize OpenAI client
            client = OpenAI(api_key=settings.openai_api_key)
            model = settings.openai_model
            
            # Prepare sample reviews for LLM (limit to 50 to avoid token limits)
            # Each item has: {taxonomy: {...}, review_text: "...", rating: X, product: "..."}
            sample_reviews = taxonomies[:50]
            
            # Build prompt for cluster analysis using both review text and taxonomy
            # This gives the LLM both structured data and rich context
            reviews_data = []
            for item in sample_reviews:
                tax = item.get("taxonomy", {})
                reviews_data.append({
                    "review_text": item.get("review_text", ""),
                    "rating": item.get("rating"),
                    "sentiment": tax.get("sentiment", "neutral"),
                    "topics": tax.get("topics") or tax.get("topic", []),
                    "severity": tax.get("severity", "low"),
                    "intent": tax.get("intent", "question"),
                    "key_phrases": tax.get("key_phrases", []),
                    "emotional_triggers": tax.get("emotional_triggers", [])
                })
            
            reviews_text = json.dumps(reviews_data, indent=2)
            
            summary_text = json.dumps(summary, indent=2)
            
            # Step 1: Generate clusters and prioritized actions using structured outputs
            system_prompt = """You are an expert at analyzing customer reviews for supplement and wellness products.
                Analyze aggregated customer reviews and identify clusters, trends, and actionable insights.
                Use both review text content and taxonomy data to identify meaningful patterns."""
                            
            user_prompt = f"""Analyze this batch of customer reviews for a supplement/wellness product brand.

                Reviews Data (includes review text, taxonomy, and metadata):
                {reviews_text}

                Summary Statistics:
                {summary_text}

                Your task:
                1. **Identify Clusters** (>5% of reviews): Group similar reviews by analyzing:
                - Review text content (semantic similarity, common themes)
                - Taxonomy data (sentiment, topics, severity, intent)
                - Patterns across both structured and unstructured data
                
                Each cluster should represent a meaningful group of reviews with similar concerns, praise, or patterns.

                2. **Prioritized Actions**: Based on the clusters, recommend actionable steps:
                - What should the company do about each cluster?
                - Which clusters need immediate attention?
                - What improvements or responses are needed?

                3. **Top Emotional Triggers**: Identify the key emotional drivers from the review texts and taxonomy.

                Important: Use the review_text field to understand the actual content and context. Don't rely solely on taxonomy - the review text reveals nuances, specific complaints, and patterns that taxonomy might miss."""
                            
            # Call OpenAI API with structured outputs
            loop = asyncio.get_event_loop()
            insights_response = await loop.run_in_executor(
                None,
                lambda: client.chat.completions.parse(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    temperature=0.5,
                    response_format=BatchInsights
                )
            )
            
            # Extract parsed Pydantic model directly - no JSON parsing needed!
            message = insights_response.choices[0].message
            if not message.parsed:
                logger.warning("Failed to parse insights response, falling back to empty insights", extra={
                    "request_id": req_id,
                    "step": "insights_parsing_failed"
                })
                clusters = []
                prioritized_actions = []
                emotional_triggers = []
            else:
                insights_model: BatchInsights = message.parsed
                
                # Convert Pydantic models to dicts for return
                clusters = [cluster.model_dump() for cluster in insights_model.clusters]
                prioritized_actions = [action.model_dump() for action in insights_model.prioritized_actions]
                emotional_triggers = [trigger.model_dump() for trigger in insights_model.top_emotional_triggers]
                
                logger.info("Insights generated successfully with structured outputs", extra={
                    "request_id": req_id,
                    "clusters_count": len(clusters),
                    "actions_count": len(prioritized_actions),
                    "triggers_count": len(emotional_triggers),
                    "step": "insights_generated"
                })
            
            # Step 2: Generate marketing hooks from positive clusters
            positive_clusters = [
                c for c in clusters 
                if c.get("sentiment") == "positive" and c.get("percentage", 0) > 10
            ]
            
            generated_hooks = {}
            if positive_clusters:
                try:
                    # Get example reviews from positive clusters for better hook generation
                    positive_review_examples = []
                    for cluster in positive_clusters[:3]:
                        examples = cluster.get("example_reviews", [])
                        if examples:
                            positive_review_examples.extend(examples[:2])  # 2 examples per cluster
                    
                    hooks_prompt = f"""Generate marketing creative angles (ad hooks, email subjects, social captions) from positive customer feedback clusters.

                        Brand: Grüns (supplement/wellness products)

                        Positive Clusters (with descriptions and example reviews):
                        {json.dumps(positive_clusters[:3], indent=2)}

                        Example Positive Reviews:
                        {json.dumps(positive_review_examples[:6], indent=2)}

                        Generate 4-5 of each:
                        - ad_hooks: Compelling ad headlines
                        - email_subject_lines: Email subject lines
                        - social_captions: Social media captions
                        - value_propositions: Value proposition statements
                        - creative_angles: Creative marketing angles"""
                    
                    hooks_response = await loop.run_in_executor(
                        None,
                        lambda: client.chat.completions.parse(
                            model=model,
                            messages=[
                                {
                                    "role": "system",
                                    "content": "Generate marketing creative angles from positive customer feedback clusters. Create compelling, authentic marketing copy based on actual customer feedback."
                                },
                                {"role": "user", "content": hooks_prompt}
                            ],
                            temperature=0.8,
                            response_format=MarketingHooks
                        )
                    )
                    
                    # Extract parsed Pydantic model directly
                    hooks_message = hooks_response.choices[0].message
                    if hooks_message.parsed:
                        hooks_model: MarketingHooks = hooks_message.parsed
                        generated_hooks = hooks_model.model_dump()
                        
                        logger.info("Marketing hooks generated successfully with structured outputs", extra={
                            "request_id": req_id,
                            "positive_clusters": len(positive_clusters),
                            "ad_hooks_count": len(generated_hooks.get("ad_hooks", [])),
                            "email_subjects_count": len(generated_hooks.get("email_subject_lines", [])),
                            "step": "hooks_generated"
                        })
                    else:
                        logger.warning("Failed to parse marketing hooks response, using empty hooks", extra={
                            "request_id": req_id,
                            "step": "hooks_parsing_failed"
                        })
                        generated_hooks = {}
                except Exception as e:
                    logger.warning(f"Failed to generate marketing hooks: {str(e)}", extra={
                        "request_id": req_id,
                        "step": "hooks_generation_failed"
                    })
                    generated_hooks = {}
            
            
            return {
                "clusters": clusters,
                "prioritized_actions": prioritized_actions,
                "top_emotional_triggers": emotional_triggers or summary.get("top_emotional_triggers", []),
                "generated_hooks": generated_hooks
            }
            
        except Exception as e:
            logger.error(f"Failed to generate insights: {str(e)}", extra={
                "request_id": req_id,
                "step": "insights_generation_error"
            }, exc_info=True)
            return {
                "clusters": [],
                "prioritized_actions": [],
                "top_emotional_triggers": summary.get("top_emotional_triggers", []),
                "generated_hooks": {}
            }
    
    def format_slack_message(
        self,
        batch_date: str,
        summary: Dict[str, Any],
        insights: Dict[str, Any],
        batch_insight_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Format Slack message for batch completion.
        
        Args:
            batch_date: Batch date string
            summary: Aggregated statistics
            insights: Generated insights
            batch_insight_id: BatchInsight database ID
            
        Returns:
            Dictionary with Slack message blocks and text
        """
        try:
            date_obj = datetime.strptime(batch_date, "%Y-%m-%d")
            formatted_date = date_obj.strftime("%A, %B %d, %Y")
        except:
            formatted_date = batch_date
        
        sentiment_dist = summary.get("sentiment_distribution", {})
        top_topics = summary.get("top_topics", [])
        prioritized_actions = insights.get("prioritized_actions", [])
        
        # Build text message
        message = f"📊 *Batch Insights Processing Complete - {formatted_date}*\n\n"
        message += f"*Summary:*\n"
        message += f"• Total Reviews Processed: {summary.get('total_reviews', 0)}\n"
        message += f"• Sentiment: {sentiment_dist.get('positive', 0)} positive, "
        message += f"{sentiment_dist.get('neutral', 0)} neutral, "
        message += f"{sentiment_dist.get('negative', 0)} negative\n"
        message += f"• Clusters Identified: {len(insights.get('clusters', []))}\n"
        message += f"• Prioritized Actions: {len(prioritized_actions)}\n\n"
        
        if top_topics:
            message += f"*Top Topics:*\n"
            for topic in top_topics[:5]:
                message += f"• {topic['topic']}: {topic['count']} ({topic['percentage']}%)\n"
            message += "\n"
        
        if prioritized_actions:
            message += f"*Prioritized Actions:*\n"
            for idx, action in enumerate(prioritized_actions[:3], 1):
                action_text = action.get("action") or action.get("description") or "Action"
                message += f"{idx}. {action_text}\n"
            message += "\n"
        
        if batch_insight_id:
            message += f"\n✅ Batch insight stored in database (ID: {batch_insight_id})"
        
        # Build Slack blocks
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"📊 Batch Insights - {formatted_date}"
                }
            },
            {
                "type": "section",
                "fields": [
                    {
                        "type": "mrkdwn",
                        "text": f"*Total Reviews:*\n{summary.get('total_reviews', 0)}"
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Sentiment:*\n{sentiment_dist.get('positive', 0)} 👍 | {sentiment_dist.get('neutral', 0)} 😐 | {sentiment_dist.get('negative', 0)} 👎"
                    }
                ]
            }
        ]
        
        if top_topics:
            topics_text = "\n".join([
                f"• {t['topic']}: {t['count']} ({t['percentage']}%)"
                for t in top_topics[:5]
            ])
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Top Topics:*\n{topics_text}"
                }
            })
        
        if batch_insight_id:
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"✅ Stored in database (ID: {batch_insight_id})"
                    }
                ]
            })
        
        return {
            "text": message,
            "blocks": blocks
        }

