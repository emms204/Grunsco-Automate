#!/usr/bin/env python3
"""
Data Parser for Real-Life Amazon Review Datasets

Handles parsing of:
1. Reviews.csv - CSV format with review data
2. Grocery_and_Gourmet_Food.jsonl - JSON Lines format with reviews
3. meta_Grocery_and_Gourmet_Food.jsonl - Product metadata
"""

import json
import csv
import sys
from pathlib import Path
from typing import List, Dict, Any, Iterator, Optional
from datetime import datetime

def parse_reviews_csv(file_path: str, limit: Optional[int] = None) -> Iterator[Dict[str, Any]]:
    """
    Parse Reviews.csv file.
    
    Columns: Id, ProductId, UserId, ProfileName, HelpfulnessNumerator, 
             HelpfulnessDenominator, Score, Time, Summary, Text
    
    Returns: Iterator of review dictionaries
    """
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f)
        count = 0
        for row in reader:
            if limit and count >= limit:
                break
            
            # Convert Unix timestamp to date
            try:
                timestamp = int(row.get('Time', 0))
                date = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d')
            except (ValueError, OSError):
                date = datetime.now().strftime('%Y-%m-%d')
            
            review = {
                'review_text': row.get('Text', '').strip(),
                'rating': int(float(row.get('Score', 0))) if row.get('Score') else None,
                'product': row.get('ProductId', 'Unknown'),
                'date': date,
                'reviewer_id': row.get('UserId', f"user_{row.get('Id', 'unknown')}"),
                'summary': row.get('Summary', '').strip(),
                'source': 'Reviews.csv',
                'original_id': row.get('Id', ''),
                'helpfulness': {
                    'numerator': int(row.get('HelpfulnessNumerator', 0)),
                    'denominator': int(row.get('HelpfulnessDenominator', 0))
                }
            }
            
            # Only yield reviews with actual text
            if review['review_text']:
                count += 1
                yield review

def parse_jsonl_reviews(file_path: str, limit: Optional[int] = None) -> Iterator[Dict[str, Any]]:
    """
    Parse Grocery_and_Gourmet_Food.jsonl file (JSON Lines format).
    
    Expected fields: text, rating, title, asin, user_id, timestamp
    
    Returns: Iterator of review dictionaries
    """
    count = 0
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if limit and count >= limit:
                break
            
            try:
                data = json.loads(line.strip())
                
                # Convert timestamp to date
                try:
                    timestamp = int(data.get('timestamp', 0)) / 1000  # Convert from milliseconds
                    date = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d')
                except (ValueError, OSError, TypeError):
                    date = datetime.now().strftime('%Y-%m-%d')
                
                review = {
                    'review_text': data.get('text', '').strip(),
                    'rating': int(float(data.get('rating', 0))) if data.get('rating') else None,
                    'product': data.get('asin', data.get('parent_asin', 'Unknown')),
                    'date': date,
                    'reviewer_id': data.get('user_id', 'unknown'),
                    'summary': data.get('title', '').strip(),
                    'source': 'Grocery_and_Gourmet_Food.jsonl',
                    'verified_purchase': data.get('verified_purchase', False),
                    'helpful_vote': data.get('helpful_vote', 0)
                }
                
                # Only yield reviews with actual text
                if review['review_text']:
                    count += 1
                    yield review
            except json.JSONDecodeError:
                continue  # Skip malformed lines

def load_product_metadata(file_path: str) -> Dict[str, Dict[str, Any]]:
    """
    Load product metadata from meta_Grocery_and_Gourmet_Food.jsonl.
    
    Returns: Dictionary mapping product ASIN to metadata
    """
    metadata = {}
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            try:
                data = json.loads(line.strip())
                asin = data.get('parent_asin', '')
                if asin:
                    metadata[asin] = {
                        'title': data.get('title', 'Unknown Product'),
                        'brand': data.get('store', ''),
                        'categories': data.get('categories', []),
                        'average_rating': data.get('average_rating', 0),
                        'rating_number': data.get('rating_number', 0)
                    }
            except json.JSONDecodeError:
                continue
    return metadata

def enrich_reviews_with_metadata(reviews: Iterator[Dict[str, Any]], 
                                 metadata: Dict[str, Dict[str, Any]]) -> Iterator[Dict[str, Any]]:
    """
    Enrich reviews with product metadata.
    """
    for review in reviews:
        product_id = review.get('product', '')
        if product_id in metadata:
            review['product_name'] = metadata[product_id].get('title', 'Unknown Product')
            review['product_brand'] = metadata[product_id].get('brand', '')
            review['product_categories'] = metadata[product_id].get('categories', [])
        else:
            review['product_name'] = 'Unknown Product'
            review['product_brand'] = ''
            review['product_categories'] = []
        yield review

def convert_to_standard_format(reviews: List[Dict[str, Any]], 
                               output_file: str = 'standardized_reviews.csv'):
    """
    Convert parsed reviews to standard CSV format for n8n workflows.
    
    Standard columns: review_text, rating, date, product, reviewer_id
    """
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        fieldnames = ['review_text', 'rating', 'date', 'product', 'reviewer_id', 
                     'product_name', 'summary', 'source']
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        
        for review in reviews:
            writer.writerow({
                'review_text': review.get('review_text', ''),
                'rating': review.get('rating', ''),
                'date': review.get('date', ''),
                'product': review.get('product', ''),
                'reviewer_id': review.get('reviewer_id', ''),
                'product_name': review.get('product_name', ''),
                'summary': review.get('summary', ''),
                'source': review.get('source', '')
            })

def main():
    """Main function to parse and convert data."""
    if len(sys.argv) < 2:
        print("Usage: python data_parser.py <data_directory> [limit]")
        print("  data_directory: Path to directory containing data files")
        print("  limit: Optional limit on number of reviews to process")
        sys.exit(1)
    
    data_dir = Path(sys.argv[1])
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
    
    reviews_csv_path = data_dir / 'Reviews.csv'
    jsonl_reviews_path = data_dir / 'Grocery_and_Gourmet_Food.jsonl'
    metadata_path = data_dir / 'meta_Grocery_and_Gourmet_Food.jsonl'
    
    all_reviews = []
    
    # Parse Reviews.csv if it exists
    if reviews_csv_path.exists():
        print(f"Parsing {reviews_csv_path}...")
        reviews = list(parse_reviews_csv(str(reviews_csv_path), limit=limit))
        print(f"  Found {len(reviews)} reviews")
        all_reviews.extend(reviews)
    
    # Parse JSONL reviews if it exists
    if jsonl_reviews_path.exists():
        print(f"Parsing {jsonl_reviews_path}...")
        reviews = list(parse_jsonl_reviews(str(jsonl_reviews_path), limit=limit))
        print(f"  Found {len(reviews)} reviews")
        all_reviews.extend(reviews)
    
    # Load metadata if available
    metadata = {}
    if metadata_path.exists():
        print(f"Loading metadata from {metadata_path}...")
        metadata = load_product_metadata(str(metadata_path))
        print(f"  Loaded metadata for {len(metadata)} products")
    
    # Enrich reviews with metadata
    if metadata:
        print("Enriching reviews with product metadata...")
        all_reviews = list(enrich_reviews_with_metadata(iter(all_reviews), metadata))
    
    # Convert to standard format
    output_file = data_dir / 'standardized_reviews.csv'
    print(f"Converting to standard format: {output_file}")
    convert_to_standard_format(all_reviews, str(output_file))
    print(f"  Created {output_file} with {len(all_reviews)} reviews")
    
    # Print sample
    if all_reviews:
        print("\nSample review:")
        sample = all_reviews[0]
        for key, value in sample.items():
            if isinstance(value, str) and len(value) > 100:
                print(f"  {key}: {value[:100]}...")
            else:
                print(f"  {key}: {value}")

if __name__ == '__main__':
    main()

