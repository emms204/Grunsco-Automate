#!/usr/bin/env python3
"""
Clustering Utility Script

Optional Python script for advanced clustering beyond OpenAI embeddings.
Can be used in n8n code nodes for custom clustering logic.
"""

import json
import sys
from pathlib import Path
from typing import List, Dict, Any
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
import numpy as np

def cluster_reviews_by_topic(reviews: List[Dict[str, Any]], n_clusters: int = 5) -> List[Dict[str, Any]]:
    """
    Cluster reviews by topic using TF-IDF and K-Means.
    
    Args:
        reviews: List of review dictionaries with 'review_text' and 'taxonomy'
        n_clusters: Number of clusters to create
    
    Returns:
        List of clusters with reviews assigned
    """
    # Extract review texts
    texts = [r.get('review_text', '') for r in reviews]
    
    # Create TF-IDF vectors
    vectorizer = TfidfVectorizer(max_features=100, stop_words='english')
    vectors = vectorizer.fit_transform(texts)
    
    # Perform K-Means clustering
    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    cluster_labels = kmeans.fit_predict(vectors)
    
    # Group reviews by cluster
    clusters = {}
    for i, review in enumerate(reviews):
        cluster_id = int(cluster_labels[i])
        if cluster_id not in clusters:
            clusters[cluster_id] = {
                'cluster_id': cluster_id,
                'reviews': [],
                'size': 0
            }
        clusters[cluster_id]['reviews'].append(review)
        clusters[cluster_id]['size'] += 1
    
    # Convert to list and add metadata
    cluster_list = []
    for cluster_id, cluster_data in clusters.items():
        # Extract common topics from cluster
        topics = set()
        for review in cluster_data['reviews']:
            if 'taxonomy' in review and 'topic' in review['taxonomy']:
                topics.update(review['taxonomy']['topic'])
        
        cluster_list.append({
            'cluster_id': f'cluster_{cluster_id}',
            'size': cluster_data['size'],
            'percentage': (cluster_data['size'] / len(reviews) * 100),
            'common_topics': list(topics),
            'sample_reviews': [r['review_text'][:200] for r in cluster_data['reviews'][:3]]
        })
    
    return cluster_list

def main():
    """Example usage."""
    if len(sys.argv) < 2:
        print("Usage: python clustering.py <reviews_json_file>")
        sys.exit(1)
    
    input_file = Path(sys.argv[1])
    if not input_file.exists():
        print(f"Error: File not found: {input_file}")
        sys.exit(1)
    
    with open(input_file, 'r') as f:
        reviews = json.load(f)
    
    if not isinstance(reviews, list):
        reviews = [reviews]
    
    clusters = cluster_reviews_by_topic(reviews, n_clusters=5)
    
    print("Clusters:")
    for cluster in clusters:
        print(f"\n{cluster['cluster_id']}:")
        print(f"  Size: {cluster['size']} ({cluster['percentage']:.1f}%)")
        print(f"  Topics: {', '.join(cluster['common_topics'])}")
        print(f"  Sample reviews: {len(cluster['sample_reviews'])}")
    
    # Save results
    output_file = input_file.parent / f"{input_file.stem}_clustered.json"
    with open(output_file, 'w') as f:
        json.dump(clusters, f, indent=2)
    
    print(f"\nResults saved to: {output_file}")

if __name__ == '__main__':
    main()

