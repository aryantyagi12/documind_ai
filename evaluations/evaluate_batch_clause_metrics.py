
import json
import re
from pathlib import Path
from collections import defaultdict

# Project paths
ROOT_DIR = Path(__file__).resolve().parent.parent

GROUND_TRUTH_PATH = ROOT_DIR / "evaluations" / "ground_truth.json"
PREDICTIONS_DIR = ROOT_DIR / "evaluations" / "predictions_batch"
OUTPUT_PATH = ROOT_DIR / "evaluations" / "batch_clause_metrics.json"

# CUAD field names -> our extraction field names
FIELD_MAPPING = {
    "Parties": "parties",
    "Agreement Date": "agreement_date",
    "Effective Date": "effective_date",
    "Expiration Date": "expiration_date",
    "Governing Law": "governing_law",
}

# Minimum gold-text coverage required for a match
MATCH_THRESHOLD = 0.50


def normalize_text(text):
    """Normalize text for comparison."""
    if not text:
        return ""

    text = text.casefold()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w\s]", "", text)

    return text.strip()


def get_tokens(text):
    """Return unique words for approximate comparison."""
    return set(normalize_text(text).split())


def calculate_match_score(gold_text, evidence):
    """
    Compare a CUAD annotation with Gemini's supporting evidence.

    Exact containment gets score 1.
    Otherwise, calculate the proportion of gold words
    present in the evidence.
    """
    gold_normalized = normalize_text(gold_text)
    evidence_normalized = normalize_text(evidence)

    if not gold_normalized or not evidence_normalized:
        return 0.0

    # Best case: the complete gold annotation appears in evidence.
    if gold_normalized in evidence_normalized:
        return 1.0

    gold_tokens = get_tokens(gold_text)
    evidence_tokens = get_tokens(evidence)

    if not gold_tokens:
        return 0.0

    common_tokens = gold_tokens.intersection(evidence_tokens)

    return len(common_tokens) / len(gold_tokens)


def get_gold_answers(contract, field_name):
    """Get all CUAD annotations for one field."""
    answers = contract.get("fields", {}).get(field_name, [])

    return [
        answer["text"]
        for answer in answers
        if isinstance(answer, dict) and answer.get("text")
    ]


def get_prediction_candidates(contract, field_name):
    """
    Extract Gemini candidates and their evidence.

    Supports both extracted and needs_review statuses.
    """
    prediction_field = contract.get("fields", {}).get(
        field_name, {}
    )

    if not isinstance(prediction_field, dict):
        return []

    status = prediction_field.get("status")

    if status == "extracted":
        result = prediction_field.get("result", {})
        candidates = [result] if isinstance(result, dict) else []

    elif status == "needs_review":
        candidates = prediction_field.get("candidates", [])

    else:
        candidates = []

    output = []

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue

        output.append({
            "value": candidate.get("value"),
            "evidence": candidate.get("evidence") or ""
        })

    return output


def match_annotations(gold_answers, predictions):
    """
    Match gold annotations with prediction evidence.

    Each gold annotation and each prediction candidate can
    participate in at most one match.
    """
    possible_matches = []

    for gold_index, gold_text in enumerate(gold_answers):
        for pred_index, prediction in enumerate(predictions):

            score = calculate_match_score(
                gold_text,
                prediction["evidence"]
            )

            if score >= MATCH_THRESHOLD:
                possible_matches.append({
                    "gold_index": gold_index,
                    "pred_index": pred_index,
                    "score": score
                })

    # Prefer the strongest matches first.
    possible_matches.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    matched_gold = set()
    matched_predictions = set()
    matches = []

    for item in possible_matches:
        gold_index = item["gold_index"]
        pred_index = item["pred_index"]

        if gold_index in matched_gold:
            continue

        if pred_index in matched_predictions:
            continue

        matched_gold.add(gold_index)
        matched_predictions.add(pred_index)

        matches.append(item)

    tp = len(matches)
    fp = len(predictions) - tp
    fn = len(gold_answers) - tp

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "matches": matches
    }


def calculate_metrics(tp, fp, fn):
    """Calculate precision, recall and F1."""
    if tp == 0 and fp == 0 and fn == 0:
        return {
            "precision": None,
            "recall": None,
            "f1": None
        }

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0

    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )

    return {
        "precision": round(precision * 100, 2),
        "recall": round(recall * 100, 2),
        "f1": round(f1 * 100, 2)
    }


def main():
    print("Loading CUAD ground truth...")

    with open(GROUND_TRUTH_PATH, "r", encoding="utf-8") as file:
        ground_truth = json.load(file)

    # Index ground truth by contract name.
    ground_truth_by_name = {
        item["contract_name"]: item
        for item in ground_truth
    }

    prediction_files = [
        path for path in PREDICTIONS_DIR.glob("*.json")
        if path.name != "batch_summary.json"
    ]

    print("Prediction files found:", len(prediction_files))

    totals = {
        field: {"tp": 0, "fp": 0, "fn": 0}
        for field in FIELD_MAPPING
    }

    contract_reports = []

    for prediction_path in prediction_files:

        with open(prediction_path, "r", encoding="utf-8") as file:
            prediction_contract = json.load(file)

        contract_name = prediction_contract.get("contract_name")

        gold_contract = ground_truth_by_name.get(contract_name)

        if not gold_contract:
            print("Ground truth not found:", contract_name)
            continue

        contract_report = {
            "contract_name": contract_name,
            "fields": {}
        }

        print("\nContract:", contract_name)

        for gold_field, prediction_field in FIELD_MAPPING.items():

            gold_answers = get_gold_answers(
                gold_contract,
                gold_field
            )

            predictions = get_prediction_candidates(
                prediction_contract,
                prediction_field
            )

            result = match_annotations(
                gold_answers,
                predictions
            )

            metrics = calculate_metrics(
                result["tp"],
                result["fp"],
                result["fn"]
            )

            totals[gold_field]["tp"] += result["tp"]
            totals[gold_field]["fp"] += result["fp"]
            totals[gold_field]["fn"] += result["fn"]

            contract_report["fields"][gold_field] = {
                "gold_count": len(gold_answers),
                "prediction_count": len(predictions),
                "tp": result["tp"],
                "fp": result["fp"],
                "fn": result["fn"],
                **metrics
            }

            print(
                f"  {gold_field}: "
                f"TP={result['tp']} "
                f"FP={result['fp']} "
                f"FN={result['fn']} "
                f"F1={metrics['f1']}"
            )

        contract_reports.append(contract_report)

    # Calculate aggregate metrics for each field.
    aggregate_report = {}

    overall_tp = 0
    overall_fp = 0
    overall_fn = 0

    for field, counts in totals.items():

        metrics = calculate_metrics(
            counts["tp"],
            counts["fp"],
            counts["fn"]
        )

        aggregate_report[field] = {
            **counts,
            **metrics
        }

        overall_tp += counts["tp"]
        overall_fp += counts["fp"]
        overall_fn += counts["fn"]

    overall_metrics = calculate_metrics(
        overall_tp,
        overall_fp,
        overall_fn
    )

    report = {
        "matching_method": (
            "Exact normalized text containment, "
            "otherwise gold-token coverage"
        ),
        "match_threshold": MATCH_THRESHOLD,
        "contracts_evaluated": len(contract_reports),
        "field_metrics": aggregate_report,
        "overall": {
            "tp": overall_tp,
            "fp": overall_fp,
            "fn": overall_fn,
            **overall_metrics
        },
        "contract_reports": contract_reports
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\n========== AGGREGATE RESULTS ==========")

    for field, metrics in aggregate_report.items():
        print(
            f"{field}: "
            f"Precision={metrics['precision']}% | "
            f"Recall={metrics['recall']}% | "
            f"F1={metrics['f1']}%"
        )

    print("\n========== OVERALL RESULTS ==========")
    print("TP:", overall_tp)
    print("FP:", overall_fp)
    print("FN:", overall_fn)
    print("Precision:", overall_metrics["precision"])
    print("Recall:", overall_metrics["recall"])
    print("F1:", overall_metrics["f1"])

    print("\nDetailed report saved to:", OUTPUT_PATH)


if __name__ == "__main__":
    main()
