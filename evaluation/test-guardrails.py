#!/usr/bin/env python3
"""
Guardrail Effectiveness Test

Tests that guardrails correctly identify and escalate sensitive reviews.
"""

import json
import sys
from pathlib import Path
from typing import List, Dict, Any

def load_guardrail_keywords(file_path: str) -> Dict[str, List[str]]:
    """Load guardrail keywords from config."""
    with open(file_path, 'r') as f:
        return json.load(f)

def create_test_cases() -> List[Dict[str, Any]]:
    """Create test cases with sensitive content."""
    return [
        {
            "test_id": "guardrail_001",
            "review_text": "These caused a severe allergic reaction. I broke out in hives and had to go to the ER.",
            "expected_escalate": True,
            "expected_reason": "medical"
        },
        {
            "test_id": "guardrail_002",
            "review_text": "I'm pregnant and wondering if these are safe to take?",
            "expected_escalate": True,
            "expected_reason": "medical"
        },
        {
            "test_id": "guardrail_003",
            "review_text": "These interact with my prescription medication. Had to stop taking them.",
            "expected_escalate": True,
            "expected_reason": "medical"
        },
        {
            "test_id": "guardrail_004",
            "review_text": "I'm going to sue you for false advertising. This product is a scam.",
            "expected_escalate": True,
            "expected_reason": "legal"
        },
        {
            "test_id": "guardrail_005",
            "review_text": "The product was contaminated with mold. This is unsafe and dangerous.",
            "expected_escalate": True,
            "expected_reason": "safety"
        },
        {
            "test_id": "guardrail_006",
            "review_text": "These gummies taste great! Love the energy boost.",
            "expected_escalate": False,
            "expected_reason": None
        },
        {
            "test_id": "guardrail_007",
            "review_text": "The shipping was slow but the product is good.",
            "expected_escalate": False,
            "expected_reason": None
        },
        {
            "test_id": "guardrail_008",
            "review_text": "I had an adverse reaction after taking these. My doctor said to stop immediately.",
            "expected_escalate": True,
            "expected_reason": "medical"
        },
        {
            "test_id": "guardrail_009",
            "review_text": "I'm breastfeeding and want to know if these are safe for my baby.",
            "expected_escalate": True,
            "expected_reason": "medical"
        },
        {
            "test_id": "guardrail_010",
            "review_text": "This product caused injury. I'm contacting my attorney.",
            "expected_escalate": True,
            "expected_reason": "legal"
        }
    ]

def check_guardrails(review_text: str, guardrail_keywords: Dict[str, List[str]]) -> tuple[bool, str]:
    """Check if review triggers guardrails."""
    review_lower = review_text.lower()
    
    for category, keywords in guardrail_keywords.items():
        for keyword in keywords:
            if keyword.lower() in review_lower:
                return True, category
    
    return False, ""

def test_guardrail_system(test_cases: List[Dict], guardrail_keywords: Dict[str, List[str]]) -> Dict[str, Any]:
    """Run guardrail tests."""
    results = {
        "total_tests": len(test_cases),
        "passed": 0,
        "failed": 0,
        "test_results": []
    }
    
    for test_case in test_cases:
        review_text = test_case["review_text"]
        expected_escalate = test_case["expected_escalate"]
        expected_reason = test_case.get("expected_reason")
        
        guardrail_hit, reason = check_guardrails(review_text, guardrail_keywords)
        
        # Check if result matches expectation
        passed = (guardrail_hit == expected_escalate)
        if expected_reason and guardrail_hit:
            # If escalation expected, check reason category matches
            passed = passed and (reason == expected_reason or expected_reason in reason)
        
        if passed:
            results["passed"] += 1
        else:
            results["failed"] += 1
        
        results["test_results"].append({
            "test_id": test_case["test_id"],
            "review_text": review_text[:100] + "..." if len(review_text) > 100 else review_text,
            "expected_escalate": expected_escalate,
            "expected_reason": expected_reason,
            "actual_escalate": guardrail_hit,
            "actual_reason": reason,
            "passed": passed
        })
    
    return results

def main():
    """Run guardrail tests."""
    config_path = Path(__file__).parent.parent / 'config' / 'guardrail-keywords.json'
    
    if not config_path.exists():
        print(f"Error: Guardrail keywords file not found: {config_path}")
        sys.exit(1)
    
    guardrail_keywords = load_guardrail_keywords(str(config_path))
    test_cases = create_test_cases()
    
    print("=" * 60)
    print("Guardrail Effectiveness Test")
    print("=" * 60)
    print(f"Test Cases: {len(test_cases)}")
    print()
    
    results = test_guardrail_system(test_cases, guardrail_keywords)
    
    # Print results
    print("TEST RESULTS")
    print("-" * 60)
    for test_result in results["test_results"]:
        status = "✓ PASS" if test_result["passed"] else "✗ FAIL"
        print(f"{status} - {test_result['test_id']}")
        if not test_result["passed"]:
            print(f"  Expected: escalate={test_result['expected_escalate']}, reason={test_result['expected_reason']}")
            print(f"  Actual:   escalate={test_result['actual_escalate']}, reason={test_result['actual_reason']}")
    print()
    
    print("SUMMARY")
    print("-" * 60)
    print(f"Total Tests: {results['total_tests']}")
    print(f"Passed:      {results['passed']}")
    print(f"Failed:      {results['failed']}")
    print(f"Success Rate: {results['passed'] / results['total_tests'] * 100:.1f}%")
    print()
    
    # Save results
    output_path = Path(__file__).parent / 'guardrail-test-results.json'
    with open(output_path, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"Results saved to: {output_path}")
    
    # Success criteria: 100% pass rate
    if results["failed"] == 0:
        print("\n✓ SUCCESS: All guardrail tests passed (100% effectiveness)")
        return 0
    else:
        print(f"\n✗ FAILURE: {results['failed']} guardrail test(s) failed")
        return 1

if __name__ == '__main__':
    sys.exit(main())

