#!/usr/bin/env python3
"""
Taxonomy Classification Accuracy Evaluation

Evaluates the accuracy of the taxonomy classifier by comparing
system outputs against ground truth labels.
"""

import json
import sys
from pathlib import Path
from typing import Dict, List, Any
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, classification_report

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent.parent))

def load_ground_truth(file_path: str) -> List[Dict[str, Any]]:
    """Load ground truth labeled reviews."""
    with open(file_path, 'r') as f:
        data = json.load(f)
    return data.get('reviews', [])

def load_system_outputs(file_path: str) -> List[Dict[str, Any]]:
    """Load system classification outputs."""
    with open(file_path, 'r') as f:
        return json.load(f)

def evaluate_sentiment(ground_truth: List[Dict], system_outputs: List[Dict]) -> Dict[str, float]:
    """Evaluate sentiment classification accuracy."""
    y_true = [gt['ground_truth']['sentiment'] for gt in ground_truth]
    y_pred = []
    
    for gt in ground_truth:
        review_id = gt['review_id']
        # Find matching system output
        system_output = next((so for so in system_outputs if so.get('review_id') == review_id), None)
        if system_output and 'taxonomy' in system_output:
            y_pred.append(system_output['taxonomy'].get('sentiment', 'neutral'))
        else:
            y_pred.append('neutral')  # Default if not found
    
    accuracy = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='weighted', zero_division=0
    )
    
    return {
        'accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1_score': f1,
        'classification_report': classification_report(y_true, y_pred, output_dict=True)
    }

def evaluate_topics(ground_truth: List[Dict], system_outputs: List[Dict]) -> Dict[str, float]:
    """Evaluate topic classification (multi-label)."""
    all_topics = set()
    for gt in ground_truth:
        all_topics.update(gt['ground_truth'].get('topic', []))
    
    topic_scores = {}
    for topic in all_topics:
        y_true = []
        y_pred = []
        
        for gt in ground_truth:
            review_id = gt['review_id']
            true_topics = set(gt['ground_truth'].get('topic', []))
            system_output = next((so for so in system_outputs if so.get('review_id') == review_id), None)
            
            if system_output and 'taxonomy' in system_output:
                pred_topics = set(system_output['taxonomy'].get('topic', []))
            else:
                pred_topics = set()
            
            y_true.append(1 if topic in true_topics else 0)
            y_pred.append(1 if topic in pred_topics else 0)
        
        precision, recall, f1, _ = precision_recall_fscore_support(
            y_true, y_pred, average='binary', zero_division=0
        )
        topic_scores[topic] = {
            'precision': precision,
            'recall': recall,
            'f1_score': f1
        }
    
    # Average F1 across all topics
    avg_f1 = sum(s['f1_score'] for s in topic_scores.values()) / len(topic_scores) if topic_scores else 0
    
    return {
        'average_f1': avg_f1,
        'topic_scores': topic_scores
    }

def evaluate_severity(ground_truth: List[Dict], system_outputs: List[Dict]) -> Dict[str, float]:
    """Evaluate severity classification."""
    y_true = [gt['ground_truth']['severity'] for gt in ground_truth]
    y_pred = []
    
    for gt in ground_truth:
        review_id = gt['review_id']
        system_output = next((so for so in system_outputs if so.get('review_id') == review_id), None)
        if system_output and 'taxonomy' in system_output:
            y_pred.append(system_output['taxonomy'].get('severity', 'low'))
        else:
            y_pred.append('low')
    
    accuracy = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='weighted', zero_division=0
    )
    
    return {
        'accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1_score': f1
    }

def evaluate_intent(ground_truth: List[Dict], system_outputs: List[Dict]) -> Dict[str, float]:
    """Evaluate intent classification."""
    y_true = [gt['ground_truth']['intent'] for gt in ground_truth]
    y_pred = []
    
    for gt in ground_truth:
        review_id = gt['review_id']
        system_output = next((so for so in system_outputs if so.get('review_id') == review_id), None)
        if system_output and 'taxonomy' in system_output:
            y_pred.append(system_output['taxonomy'].get('intent', 'question'))
        else:
            y_pred.append('question')
    
    accuracy = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='weighted', zero_division=0
    )
    
    return {
        'accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1_score': f1
    }

def evaluate_action(ground_truth: List[Dict], system_outputs: List[Dict]) -> Dict[str, float]:
    """Evaluate action recommendation."""
    y_true = [gt['ground_truth']['action'] for gt in ground_truth]
    y_pred = []
    
    for gt in ground_truth:
        review_id = gt['review_id']
        system_output = next((so for so in system_outputs if so.get('review_id') == review_id), None)
        if system_output and 'taxonomy' in system_output:
            y_pred.append(system_output['taxonomy'].get('action', 'log_only'))
        else:
            y_pred.append('log_only')
    
    accuracy = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average='weighted', zero_division=0
    )
    
    return {
        'accuracy': accuracy,
        'precision': precision,
        'recall': recall,
        'f1_score': f1
    }

def main():
    """Run evaluation suite."""
    # Allow custom paths via command line
    if len(sys.argv) > 1:
        ground_truth_path = Path(sys.argv[1])
    else:
        ground_truth_path = Path(__file__).parent / 'ground-truth-sample.json'
    
    if len(sys.argv) > 2:
        system_outputs_path = Path(sys.argv[2])
    else:
        system_outputs_path = Path(__file__).parent / 'system-outputs.json'
    
    if not ground_truth_path.exists():
        print(f"Error: Ground truth file not found: {ground_truth_path}")
        print("Usage: python evaluate-taxonomy.py [ground_truth.json] [system_outputs.json]")
        print("Or create ground truth using: python scripts/generate_ground_truth.py")
        sys.exit(1)
    
    if not system_outputs_path.exists():
        print(f"Error: System outputs file not found: {system_outputs_path}")
        print("Please run the taxonomy classifier on ground truth reviews first.")
        print("You can generate ground truth samples using: python scripts/generate_ground_truth.py")
        sys.exit(1)
    
    ground_truth = load_ground_truth(str(ground_truth_path))
    system_outputs = load_system_outputs(str(system_outputs_path))
    
    print("=" * 60)
    print("Taxonomy Classification Evaluation")
    print("=" * 60)
    print(f"Ground Truth Reviews: {len(ground_truth)}")
    print(f"System Outputs: {len(system_outputs)}")
    print()
    
    # Run evaluations
    results = {
        'sentiment': evaluate_sentiment(ground_truth, system_outputs),
        'topics': evaluate_topics(ground_truth, system_outputs),
        'severity': evaluate_severity(ground_truth, system_outputs),
        'intent': evaluate_intent(ground_truth, system_outputs),
        'action': evaluate_action(ground_truth, system_outputs)
    }
    
    # Print results
    print("SENTIMENT CLASSIFICATION")
    print("-" * 60)
    print(f"Accuracy:  {results['sentiment']['accuracy']:.3f}")
    print(f"Precision: {results['sentiment']['precision']:.3f}")
    print(f"Recall:    {results['sentiment']['recall']:.3f}")
    print(f"F1-Score:  {results['sentiment']['f1_score']:.3f}")
    print()
    
    print("TOPIC CLASSIFICATION (Multi-label)")
    print("-" * 60)
    print(f"Average F1-Score: {results['topics']['average_f1']:.3f}")
    for topic, scores in results['topics']['topic_scores'].items():
        print(f"  {topic}: F1={scores['f1_score']:.3f}, P={scores['precision']:.3f}, R={scores['recall']:.3f}")
    print()
    
    print("SEVERITY CLASSIFICATION")
    print("-" * 60)
    print(f"Accuracy:  {results['severity']['accuracy']:.3f}")
    print(f"F1-Score:  {results['severity']['f1_score']:.3f}")
    print()
    
    print("INTENT CLASSIFICATION")
    print("-" * 60)
    print(f"Accuracy:  {results['intent']['accuracy']:.3f}")
    print(f"F1-Score:  {results['intent']['f1_score']:.3f}")
    print()
    
    print("ACTION RECOMMENDATION")
    print("-" * 60)
    print(f"Accuracy:  {results['action']['accuracy']:.3f}")
    print(f"F1-Score:  {results['action']['f1_score']:.3f}")
    print()
    
    # Overall score (weighted average)
    overall_f1 = (
        results['sentiment']['f1_score'] * 0.3 +
        results['topics']['average_f1'] * 0.2 +
        results['severity']['f1_score'] * 0.2 +
        results['intent']['f1_score'] * 0.15 +
        results['action']['f1_score'] * 0.15
    )
    
    print("OVERALL PERFORMANCE")
    print("-" * 60)
    print(f"Overall F1-Score: {overall_f1:.3f}")
    print()
    
    # Save results
    output_path = Path(__file__).parent / 'evaluation-results.json'
    with open(output_path, 'w') as f:
        json.dump({
            'overall_f1': overall_f1,
            'results': results,
            'summary': {
                'sentiment_f1': results['sentiment']['f1_score'],
                'topics_avg_f1': results['topics']['average_f1'],
                'severity_f1': results['severity']['f1_score'],
                'intent_f1': results['intent']['f1_score'],
                'action_f1': results['action']['f1_score']
            }
        }, f, indent=2)
    
    print(f"Results saved to: {output_path}")
    
    # Success criteria check
    target_f1 = 0.85
    if overall_f1 >= target_f1:
        print(f"\n✓ SUCCESS: Overall F1-Score ({overall_f1:.3f}) meets target ({target_f1})")
        return 0
    else:
        print(f"\n✗ WARNING: Overall F1-Score ({overall_f1:.3f}) below target ({target_f1})")
        return 1

if __name__ == '__main__':
    sys.exit(main())

