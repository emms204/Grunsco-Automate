#!/usr/bin/env python3
"""
Generate Ground Truth Sample from Real Data

Creates a sample of labeled reviews from real data for evaluation purposes.
You can manually label these or use them as a starting point.
"""

import json
import sys
from pathlib import Path
from scripts.data_parser import parse_reviews_csv, parse_jsonl_reviews, load_product_metadata, enrich_reviews_with_metadata

def generate_sample(file_path: str, output_path: str, sample_size: int = 100):
    """
    Generate a sample of reviews for manual labeling.
    """
    data_dir = Path(file_path).parent
    
    # Parse reviews
    reviews = []
    
    csv_path = data_dir / 'Reviews.csv'
    jsonl_path = data_dir / 'Grocery_and_Gourmet_Food.jsonl'
    metadata_path = data_dir / 'meta_Grocery_and_Gourmet_Food.jsonl'
    
    if csv_path.exists():
        reviews.extend(list(parse_reviews_csv(str(csv_path), limit=sample_size * 2)))
    
    if jsonl_path.exists():
        reviews.extend(list(parse_jsonl_reviews(str(jsonl_path), limit=sample_size * 2)))
    
    # Load metadata if available
    metadata = {}
    if metadata_path.exists():
        metadata = load_product_metadata(str(metadata_path))
    
    # Enrich with metadata
    if metadata:
        reviews = list(enrich_reviews_with_metadata(iter(reviews), metadata))
    
    # Take a diverse sample (mix of ratings)
    sample = []
    rating_counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    target_per_rating = sample_size // 5
    
    for review in reviews:
        rating = review.get('rating')
        if rating and rating in rating_counts:
            if rating_counts[rating] < target_per_rating:
                sample.append(review)
                rating_counts[rating] += 1
                if len(sample) >= sample_size:
                    break
    
    # Fill remaining slots
    for review in reviews:
        if len(sample) >= sample_size:
            break
        if review not in sample:
            sample.append(review)
    
    # Format for ground truth template
    ground_truth = {
        "description": "Sample ground truth reviews from real data - requires manual labeling",
        "reviews": []
    }
    
    for i, review in enumerate(sample[:sample_size]):
        ground_truth["reviews"].append({
            "review_id": f"real_{i+1:04d}",
            "review_text": review.get('review_text', '')[:500],  # Truncate for readability
            "rating": review.get('rating'),
            "product": review.get('product', ''),
            "product_name": review.get('product_name', ''),
            "date": review.get('date', ''),
            "ground_truth": {
                "sentiment": "",  # To be filled manually
                "topic": [],  # To be filled manually
                "severity": "",  # To be filled manually
                "intent": "",  # To be filled manually
                "action": ""  # To be filled manually
            }
        })
    
    # Save to file
    with open(output_path, 'w') as f:
        json.dump(ground_truth, f, indent=2)
    
    print(f"Generated {len(ground_truth['reviews'])} sample reviews")
    print(f"Saved to: {output_path}")
    print("\nNext steps:")
    print("1. Manually label the 'ground_truth' fields for each review")
    print("2. Use the labeled file for evaluation")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python generate_ground_truth.py <data_directory> [output_file] [sample_size]")
        sys.exit(1)
    
    data_dir = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else 'evaluation/ground-truth-real.json'
    sample_size = int(sys.argv[3]) if len(sys.argv) > 3 else 100
    
    generate_sample(data_dir, output_file, sample_size)

