#!/usr/bin/env python3
"""Initialize database schema and tables."""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from api.config.database import db_service

def main():
    """Create schema and tables."""
    print("Creating Grunsco schema...")
    db_service.create_schema()
    print("✓ Schema created")
    
    print("Creating tables...")
    db_service.create_tables()
    print("✓ Tables created")
    
    print("\nDatabase initialization complete!")
    print("Tables created in schema 'Grunsco':")
    print("  - review_ingestions")
    print("  - review_classifications")
    print("  - review_responses")
    print("  - escalations")
    print("  - slack_notifications")
    print("  - workflow_executions")
    print("  - api_call_logs")
    print("  - batch_insights")

if __name__ == "__main__":
    main()

