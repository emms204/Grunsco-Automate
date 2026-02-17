#!/usr/bin/env python3
"""Benchmark script for batch processing performance comparison."""
import csv
import requests
import time
import json
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime

# Configuration
API_BASE_URL = "http://localhost:8000/api/v1"
CSV_FILE = Path(__file__).parent.parent / "Reviews.csv"
REVIEW_COUNTS = [10, 50, 100, 1000]


def create_test_csv(num_reviews: int) -> Path:
    """Create a test CSV file with the first N reviews."""
    test_csv = Path(__file__).parent / f"test_reviews_{num_reviews}.csv"
    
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
    
    return test_csv


def send_batch_request(csv_path: Path, num_reviews: int) -> Dict[str, Any]:
    """Send batch processing request with dynamic batch size."""
    url = f"{API_BASE_URL}/batch/process-batch"
    
    with open(csv_path, 'rb') as f:
        files = {'file': (csv_path.name, f, 'text/csv')}
        # Don't send batch_size - let the API calculate it dynamically
        data = {
            'max_workers': 20
        }
        
        response = requests.post(url, files=files, data=data)
        
        if response.status_code != 200:
            print(f"❌ Error: {response.status_code}")
            print(response.text)
            return {}
        
        return response.json()


def poll_status_until_complete(job_id: str, poll_interval: int = 1) -> Dict[str, Any]:
    """Poll batch status until completion, return final status and timing info."""
    url = f"{API_BASE_URL}/batch/batch-status/{job_id}"
    
    start_time = time.time()
    last_status = None
    status_changes = []
    
    try:
        while True:
            response = requests.get(url)
            
            if response.status_code != 200:
                print(f"❌ Error getting status: {response.status_code}")
                break
            
            status_data = response.json()
            status = status_data['status']
            percentage = status_data['percentage']
            
            # Track status changes
            if last_status != status:
                elapsed = time.time() - start_time
                status_changes.append({
                    'status': status,
                    'time': elapsed,
                    'percentage': percentage
                })
                last_status = status
            
            if status in ['completed', 'failed']:
                elapsed = time.time() - start_time
                status_data['_timing'] = {
                    'total_time': elapsed,
                    'status_changes': status_changes
                }
                break
            
            time.sleep(poll_interval)
    
    except KeyboardInterrupt:
        print("\n⚠️  Polling interrupted")
        return {}
    
    return status_data


def run_benchmark(num_reviews: int) -> Dict[str, Any]:
    """Run a single benchmark test."""
    print(f"\n{'='*80}")
    print(f"📊 Testing with {num_reviews} reviews")
    print(f"{'='*80}")
    
    # Create test CSV
    print(f"📝 Creating test CSV with {num_reviews} reviews...")
    test_csv = create_test_csv(num_reviews)
    
    # Send batch request
    print(f"📤 Sending batch processing request...")
    start_time = time.time()
    batch_result = send_batch_request(test_csv, num_reviews)
    
    if not batch_result or 'job_id' not in batch_result:
        print(f"❌ Failed to start batch processing")
        return None
    
    job_id = batch_result['job_id']
    request_time = time.time() - start_time
    
    print(f"✅ Batch processing started (Job ID: {job_id[:8]}...)")
    print(f"   Request time: {request_time:.2f}s")
    
    # Poll until complete
    print(f"⏳ Waiting for completion...")
    status_data = poll_status_until_complete(job_id, poll_interval=1)
    
    if not status_data:
        print(f"❌ Failed to get status")
        return None
    
    # Extract results
    timing = status_data.get('_timing', {})
    total_time = timing.get('total_time', 0)
    result = status_data.get('result', {})
    
    # Calculate metrics
    successful = status_data.get('successful', 0)
    failed = status_data.get('failed', 0)
    total = status_data.get('total', num_reviews)
    
    # Estimate breakdown (classification vs storage)
    # Classification happens in parallel, storage is sequential
    # Rough estimate: classification ~2-3s per review (parallel), storage ~0.5s per review (sequential)
    classification_time = min(3.0 * (total / 20), total_time * 0.4)  # Parallel, capped
    storage_time = total_time - classification_time - request_time
    
    benchmark_result = {
        'num_reviews': num_reviews,
        'total_time': total_time,
        'request_time': request_time,
        'classification_time': classification_time,
        'storage_time': storage_time,
        'successful': successful,
        'failed': failed,
        'total': total,
        'time_per_review': total_time / total if total > 0 else 0,
        'status': status_data.get('status', 'unknown')
    }
    
    print(f"✅ Completed!")
    print(f"   Total time: {total_time:.2f}s")
    print(f"   Successful: {successful}/{total}")
    print(f"   Failed: {failed}")
    print(f"   Time per review: {benchmark_result['time_per_review']:.3f}s")
    
    return benchmark_result


def display_comparison(results: List[Dict[str, Any]]):
    """Display a comparison table of all benchmark results."""
    print(f"\n{'='*80}")
    print("📊 PERFORMANCE COMPARISON")
    print(f"{'='*80}\n")
    
    # Table header
    print(f"{'Reviews':<10} {'Total Time':<12} {'Time/Review':<12} {'Successful':<12} {'Failed':<10} {'Status':<10}")
    print(f"{'-'*80}")
    
    # Table rows
    for r in results:
        if r:
            print(f"{r['num_reviews']:<10} "
                  f"{r['total_time']:>8.2f}s   "
                  f"{r['time_per_review']:>8.3f}s   "
                  f"{r['successful']:>4}/{r['total']:<6} "
                  f"{r['failed']:<10} "
                  f"{r['status']:<10}")
    
    print(f"\n{'='*80}")
    print("📈 DETAILED BREAKDOWN")
    print(f"{'='*80}\n")
    
    print(f"{'Reviews':<10} {'Request':<10} {'Classification':<15} {'Storage':<12} {'Total':<10}")
    print(f"{'-'*80}")
    
    for r in results:
        if r:
            print(f"{r['num_reviews']:<10} "
                  f"{r['request_time']:>6.2f}s    "
                  f"{r['classification_time']:>8.2f}s        "
                  f"{r['storage_time']:>8.2f}s    "
                  f"{r['total_time']:>8.2f}s")
    
    # Performance insights
    print(f"\n{'='*80}")
    print("💡 PERFORMANCE INSIGHTS")
    print(f"{'='*80}\n")
    
    if len(results) >= 2:
        # Calculate scaling factor
        first = results[0]
        last = results[-1]
        
        if first and last:
            time_ratio = last['total_time'] / first['total_time']
            review_ratio = last['num_reviews'] / first['num_reviews']
            scaling_factor = time_ratio / review_ratio
            
            print(f"Scaling Analysis:")
            print(f"  • Reviews increased by {review_ratio:.1f}x")
            print(f"  • Time increased by {time_ratio:.1f}x")
            print(f"  • Scaling factor: {scaling_factor:.2f}x (lower is better)")
            
            if scaling_factor < 0.5:
                print(f"  ✅ Excellent scaling - time grows slower than reviews!")
            elif scaling_factor < 0.8:
                print(f"  ✅ Good scaling - parallel processing is effective")
            elif scaling_factor < 1.2:
                print(f"  ⚠️  Linear scaling - time grows proportionally with reviews")
            else:
                print(f"  ⚠️  Poor scaling - time grows faster than reviews")
    
    # Estimate for 1000 reviews
    if len(results) >= 2:
        # Linear extrapolation from last two points
        r1 = results[-2]
        r2 = results[-1]
        if r1 and r2:
            time_per_review_avg = (r1['time_per_review'] + r2['time_per_review']) / 2
            estimated_1000 = time_per_review_avg * 1000
            
            print(f"\nEstimated time for 1000 reviews: ~{estimated_1000:.0f}s (~{estimated_1000/60:.1f} minutes)")


def main():
    """Main benchmark function."""
    print("="*80)
    print("🚀 BATCH PROCESSING PERFORMANCE BENCHMARK")
    print("="*80)
    print(f"\nTesting with review counts: {', '.join(map(str, REVIEW_COUNTS))}")
    print(f"API URL: {API_BASE_URL}")
    print(f"Source CSV: {CSV_FILE}")
    
    results = []
    
    for num_reviews in REVIEW_COUNTS:
        try:
            result = run_benchmark(num_reviews)
            if result:
                results.append(result)
            
            # Small delay between tests
            if num_reviews != REVIEW_COUNTS[-1]:
                print(f"\n⏸️  Waiting 2 seconds before next test...")
                time.sleep(2)
                
        except KeyboardInterrupt:
            print("\n\n⚠️  Benchmark interrupted by user")
            break
        except Exception as e:
            print(f"\n❌ Error during benchmark: {str(e)}")
            import traceback
            traceback.print_exc()
            continue
    
    # Display comparison
    if results:
        display_comparison(results)
        
        # Save results to file
        results_file = Path(__file__).parent / f"benchmark_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(results_file, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\n💾 Results saved to: {results_file}")
    else:
        print("\n❌ No results to display")
    
    print(f"\n✅ Benchmark completed!")


if __name__ == "__main__":
    main()

