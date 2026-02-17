# AI-Powered Voice of Customer Insights & Response Automation System

Automates review monitoring, response generation, and insights mining using n8n workflows with a FastAPI backend for processing.

## What It Does

**Real-Time Ops**: Processes new reviews, classifies them using OpenAI + Pydantic, generates responses, and escalates sensitive cases.

**Batch Insights**: Analyzes large datasets to find patterns, clusters feedback, and generates marketing hooks.

**Dashboard Analytics**: Generates scheduled charts and reports from aggregated review data.

## Architecture

- **n8n Workflows**: Orchestration, routing, and scheduling
- **FastAPI Backend**: Async Python API for review processing, classification, and batch operations
- **PostgreSQL Database**: Stores reviews, classifications, responses, and analytics
- **OpenAI + Pydantic**: Structured outputs for reliable classification and insights
- **Slack Integration**: Notifications and approvals

## Completed Workflows

### 1. **03 - Ops Monitoring (Real-Time)**
Real-time review processing workflow that:
- Receives reviews via webhook
- Calls FastAPI `/api/v1/process-review` endpoint for classification and routing
- Generates Slack notifications for escalations and response approvals
- Stores all data (reviews, classifications, responses, notifications) in PostgreSQL
- Tracks workflow executions and API calls

**Key Features**:
- Two-layer classification (LLM + regex guardrails)
- Automatic escalation for sensitive content
- Response generation with approval workflow
- Comprehensive database logging

### 2. **04 - Batch Insights Mining**
Scheduled batch processing workflow that:
- Downloads CSV files from Google Drive (scheduled daily at 7 AM)
- Uploads CSV to FastAPI `/api/v1/batch/process-batch` endpoint
- Processes reviews in parallel (dynamic batch sizing, 20 concurrent workers)
- Generates aggregated insights (clusters, prioritized actions, marketing hooks)
- Polls job status with real-time progress tracking (0-100% with stage indicators)
- Sends comprehensive Slack report with insights
- Stores batch insights and notifications in database

**Key Features**:
- Dynamic batch sizing based on total reviews (10→10, 50→25, 100→50, 1000→200)
- Parallel classification with sequential database storage (optimized commits)
- Granular progress tracking (processing_reviews → generating_insights → completed)
- Structured outputs using Pydantic models
- Real-time status polling

### 3. **05 - Dashboard Charts (Scheduled)**
Scheduled analytics dashboard workflow that:
- Runs every 6 hours via Cron trigger
- Queries PostgreSQL for key metrics (sentiment, topics, reviews over time, severity, ratings)
- Generates 5 charts using QuickChart API (pie, bar, line charts)
- Uploads chart images to Dropbox
- Sends aggregated dashboard report to Slack with embedded images

**Key Features**:
- 5 parallel database queries for performance
- Multiple chart types (pie, bar, line)
- Automatic image upload to Dropbox
- Rich Slack message formatting with image blocks

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```




### 2. Start FastAPI Backend

```bash
cd workflow1
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`. Key endpoints:
- `POST /api/v1/process-review` - Process single review
- `POST /api/v1/prepare-slack` - Generate Slack message
- `POST /api/v1/batch/process-batch` - Process batch of reviews
- `GET /api/v1/batch/batch-status/{job_id}` - Get batch job status
- `POST /api/v1/store-analytics` - Store workflow execution metadata

### 3. Import Workflows

Import these 3 workflows into n8n:
- `workflows/03 - Ops Monitoring (Real-Time).json` - Real-time review processing
- `workflows/04 - Batch Insights Mining.json` - Batch insights mining
- `workflows/05 - Dashboard Charts (Scheduled).json` - Scheduled analytics dashboard

**Important**: 
- Configure API URLs in workflows to point to your FastAPI backend
- Set up Google Drive credentials for batch workflow (file download)
- Configure Slack OAuth2 credentials for notifications
- Set up PostgreSQL credentials for database operations

## Usage

### Real-Time Processing

1. Activate `03-ops-monitoring.json` workflow
2. Get webhook URL from the webhook node
3. Send reviews to webhook:
   ```json
   {
     "review_text": "These gummies taste great!",
     "rating": 5,
     "product": "B001E4KFG0"
   }
   ```
4. Check Slack for response approvals

### Batch Processing

1. Run `04-batch-insights.json` manually or set cron schedule
2. Workflow reads from `standardized_reviews.csv`
3. View insights in workflow output

## Python Scripts

### taxonomy_classifier.py

Classifies reviews using OpenAI SDK + Pydantic validation.

**Features**:
- Pydantic schema enforcement
- Automatic retry on validation failure
- Safe fallback taxonomy
- Type-safe outputs

**Usage**:
```bash
python3 scripts/taxonomy_classifier.py '{"review_text":"...","rating":5}' [api_key]
```

### response_generator.py

Generates customer service responses with safety guardrails.

**Features**:
- Guardrail enforcement
- Brand voice consistency
- Escalation logic
- Pydantic validation

**Usage**:
```bash
python3 scripts/response_generator.py '{"review_text":"...","taxonomy":{...}}' [api_key]
```

## Project Structure

```
workflow1/
├── README.md
├── main.py                      # FastAPI application entry point
├── api/
│   ├── routes/                  # API endpoints
│   │   ├── process.py          # Review processing endpoint
│   │   ├── prepare_slack.py    # Slack message generation
│   │   ├── batch_processing.py # Batch processing endpoints
│   │   └── store_analytics.py  # Analytics storage
│   ├── services/                # Business logic
│   │   ├── process_review.py   # Review processing orchestration
│   │   ├── classification.py  # OpenAI classification service
│   │   ├── response_generation.py # Response generation
│   │   ├── prepare_slack.py    # Slack message formatting
│   │   ├── batch_processing.py # Batch processing service
│   │   └── database_service.py # Database operations
│   ├── models/                  # SQLAlchemy models & Pydantic schemas
│   │   ├── database.py         # Database models
│   │   └── schemas.py          # API request/response schemas
│   ├── core/                    # Core functionality
│   │   ├── database.py         # Database connection & session management
│   │   └── settings.py         # Configuration
│   └── middleware/              # FastAPI middleware
│       └── monitoring.py       # Request logging & API call tracking
├── workflows/
│   ├── 03 - Ops Monitoring (Real-Time).json
│   ├── 04 - Batch Insights Mining.json
│   └── 05 - Dashboard Charts (Scheduled).json
├── config/
│   └── guardrail-keywords.json  # Safety keywords for guardrails
├── migrations/
│   └── make_review_fk_nullable.sql # Database migration scripts
└── requirements.txt             # Python dependencies
```

## Key Features

✅ **Async Processing**: FastAPI with async/await for high performance  
✅ **Structured Outputs**: Pydantic models for reliable LLM responses  
✅ **Two-Layer Classification**: LLM for nuance + regex for safety guardrails  
✅ **Parallel Processing**: Concurrent review classification with optimized database commits  
✅ **Real-Time Progress**: Granular status tracking (0-100% with stage indicators)  
✅ **Comprehensive Logging**: Structured JSON logs with request IDs  
✅ **Database Persistence**: All data stored in PostgreSQL with proper relationships  
✅ **Error Handling**: Robust error handling with rollbacks and retries

## Requirements

- **n8n** (self-hosted or cloud) - Workflow orchestration
- **Python 3.12+** - FastAPI backend
- **PostgreSQL** - Database for storing reviews and analytics
- **OpenAI API key** - For classification and insights generation
- **Slack workspace** - For notifications and approvals
- **Google Drive** (optional) - For batch CSV file storage
- **Dropbox** (optional) - For chart image storage
