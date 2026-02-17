#!/usr/bin/env python3
"""Test script for batch processing endpoints."""
import csv
import requests
import time
import json
from pathlib import Path
from typing import Dict, Any

# Configuration
API_BASE_URL = "http://localhost:8000/api/v1"
CSV_FILE = Path(__file__).parent.parent / "Reviews.csv"
NUM_REVIEWS = 5


def create_test_csv(num_reviews: int = 100) -> Path:
    """Create a test CSV file with the first N reviews."""
    test_csv = Path(__file__).parent / "test_reviews_100.csv"
    
    with open(CSV_FILE, 'r', encoding='utf-8') as f_in:
        reader = csv.DictReader(f_in)
        rows = []
        for i, row in enumerate(reader):
            if i >= num_reviews:
                break
            rows.append(row)
    
    # Write test CSV
    if rows:
        with open(test_csv, 'w', encoding='utf-8', newline='') as f_out:
            writer = csv.DictWriter(f_out, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    
    print(f"✅ Created test CSV with {len(rows)} reviews: {test_csv}")
    return test_csv


def send_batch_request(csv_path: Path) -> Dict[str, Any]:
    """Send batch processing request."""
    url = f"{API_BASE_URL}/batch/process-batch"
    
    with open(csv_path, 'rb') as f:
        files = {'file': (csv_path.name, f, 'text/csv')}
        # batch_size is auto-calculated by the API based on total reviews
        data = {
            'max_workers': 20
        }
        
        print(f"\n📤 Sending batch processing request to {url}...")
        response = requests.post(url, files=files, data=data)
        
        if response.status_code != 200:
            print(f"❌ Error: {response.status_code}")
            print(response.text)
            return {}
        
        result = response.json()
        print(f"✅ Batch processing started!")
        print(f"   Job ID: {result['job_id']}")
        print(f"   Total Reviews: {result['total_reviews']}")
        print(f"   Message: {result['message']}")
        
        return result


def poll_status(job_id: str, poll_interval: int = 2) -> Dict[str, Any]:
    """Poll batch status until completion."""
    url = f"{API_BASE_URL}/batch/batch-status/{job_id}"
    
    print(f"\n📊 Polling status for job {job_id}...")
    print("   (Press Ctrl+C to stop polling)")
    
    start_time = time.time()
    last_percentage = 0
    
    try:
        while True:
            response = requests.get(url)
            
            if response.status_code != 200:
                print(f"❌ Error getting status: {response.status_code}")
                print(response.text)
                break
            
            status_data = response.json()
            status = status_data['status']
            percentage = status_data['percentage']
            processed = status_data['processed']
            total = status_data['total']
            successful = status_data['successful']
            failed = status_data['failed']
            current_batch = status_data.get('current_batch', 0)
            total_batches = status_data.get('total_batches', 0)
            
            # Show progress bar
            bar_length = 40
            filled = int(bar_length * percentage / 100)
            bar = '█' * filled + '░' * (bar_length - filled)
            
            elapsed = time.time() - start_time
            
            # Only print if percentage changed
            if percentage != last_percentage:
                print(f"\r   [{bar}] {percentage:.1f}% | "
                      f"Status: {status} | "
                      f"Processed: {processed}/{total} | "
                      f"Success: {successful} | "
                      f"Failed: {failed} | "
                      f"Batch: {current_batch}/{total_batches} | "
                      f"Time: {elapsed:.1f}s", end='', flush=True)
                last_percentage = percentage
            
            if status in ['completed', 'failed']:
                print()  # New line after progress
                break
            
            time.sleep(poll_interval)
    
    except KeyboardInterrupt:
        print("\n\n⚠️  Polling interrupted by user")
        return {}
    
    return status_data


def display_results(status_data: Dict[str, Any]):
    """Display batch processing results."""
    print("\n" + "="*80)
    print("📊 BATCH PROCESSING RESULTS")
    print("="*80)
    
    status = status_data.get('status', 'unknown')
    print(f"\nStatus: {status.upper()}")
    print(f"Total Reviews: {status_data.get('total', 0)}")
    print(f"Processed: {status_data.get('processed', 0)}")
    print(f"Successful: {status_data.get('successful', 0)}")
    print(f"Failed: {status_data.get('failed', 0)}")
    print(f"Percentage: {status_data.get('percentage', 0):.2f}%")
    
    result = status_data.get('result')
    if not result:
        print("\n⚠️  No results available yet")
        return
    
    if status == 'failed':
        error = result.get('error', 'Unknown error')
        print(f"\n❌ Error: {error}")
        return
    
    # Display summary
    summary = result.get('summary', {})
    if summary:
        print("\n" + "-"*80)
        print("📈 SUMMARY STATISTICS")
        print("-"*80)
        
        sentiment_dist = summary.get('sentiment_distribution', {})
        print(f"\nSentiment Distribution:")
        for sentiment, count in sentiment_dist.items():
            percentage = (count / summary.get('total_reviews', 1)) * 100
            print(f"  {sentiment.capitalize()}: {count} ({percentage:.1f}%)")
        
        topic_dist = summary.get('topic_distribution', {})
        if topic_dist:
            print(f"\nTop Topics:")
            sorted_topics = sorted(topic_dist.items(), key=lambda x: x[1], reverse=True)[:5]
            for topic, count in sorted_topics:
                percentage = (count / summary.get('total_reviews', 1)) * 100
                print(f"  {topic}: {count} ({percentage:.1f}%)")
        
        severity_dist = summary.get('severity_distribution', {})
        if severity_dist:
            print(f"\nSeverity Distribution:")
            for severity, count in severity_dist.items():
                percentage = (count / summary.get('total_reviews', 1)) * 100
                print(f"  {severity.capitalize()}: {count} ({percentage:.1f}%)")
    
    # Display insights
    insights = result.get('insights', {})
    if insights:
        print("\n" + "-"*80)
        print("💡 INSIGHTS")
        print("-"*80)
        
        clusters = insights.get('clusters', [])
        if clusters:
            print(f"\nClusters Found: {len(clusters)}")
            for i, cluster in enumerate(clusters[:5], 1):  # Show top 5
                print(f"\n  {i}. {cluster.get('label', 'Unknown')}")
                print(f"     Sentiment: {cluster.get('sentiment', 'unknown')}")
                print(f"     Topic: {cluster.get('topic', 'unknown')}")
                print(f"     Percentage: {cluster.get('percentage', 0):.1f}%")
                print(f"     Count: {cluster.get('count', 0)}")
                print(f"     Description: {cluster.get('description', 'N/A')[:100]}...")
        
        actions = insights.get('prioritized_actions', [])
        if actions:
            print(f"\nPrioritized Actions: {len(actions)}):")
            for i, action in enumerate(actions[:5], 1):  # Show top 5
                print(f"\n  {i}. [{action.get('priority', 'unknown').upper()}] {action.get('action', 'N/A')}")
                print(f"     Rationale: {action.get('rationale', 'N/A')[:100]}...")
    
    # Display Slack message preview
    slack_message = result.get('slack_message', {})
    if slack_message:
        print("\n" + "-"*80)
        print("💬 SLACK MESSAGE PREVIEW")
        print("-"*80)
        print(json.dumps(slack_message, indent=2)[:500] + "...")
    
    print("\n" + "="*80)


def main():
    """Main test function."""
    print("="*80)
    print("🧪 BATCH PROCESSING ENDPOINT TEST")
    print("="*80)
    
    # Step 1: Create test CSV
    print("\n📝 Step 1: Creating test CSV file...")
    test_csv = create_test_csv(NUM_REVIEWS)
    
    # Step 2: Send batch request
    print("\n📤 Step 2: Sending batch processing request...")
    batch_result = send_batch_request(test_csv)
    
    if not batch_result or 'job_id' not in batch_result:
        print("❌ Failed to start batch processing")
        return
    
    job_id = batch_result['job_id']
    
    # Step 3: Poll status
    print("\n📊 Step 3: Polling batch status...")
    status_data = poll_status(job_id, poll_interval=2)
    
    # Step 4: Display results
    print("\n📋 Step 4: Displaying results...")
    display_results(status_data)
    
    print("\n✅ Test completed!")
    print(f"\n💡 Tip: You can check the status again with:")
    print(f"   curl {API_BASE_URL}/batch/batch-status/{job_id}")


if __name__ == "__main__":
    main()

