
import json
from pathlib import Path

from evaluations.clause_evaluator import (
    tokenize,
    calculate_clause_overlap
)

GROUND_TRUTH_PATH = Path("evaluations/ground_truth.json")
PREDICTION_PATH = Path("evaluations/predictions.json")

FIELD_MAPPING = {
    "Effective Date": "effective_date",
    "Expiration Date": "expiration_date"
}

MATCH_THRESHOLD = 0.50


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def get_evidence_predictions(field_data):

    status = field_data.get("status")

    if status == "extracted":
        result = field_data.get("result", {})
        evidence = result.get("evidence")
        return [evidence] if evidence else []

    if status == "needs_review":
        return [
            candidate["evidence"]
            for candidate in field_data.get("candidates", [])
            if candidate.get("evidence")
        ]

    return []


def calculate_pair_f1(gold_text, predicted_text):

    result = calculate_clause_overlap(
        gold_text,
        predicted_text
    )

    gold_coverage = result["gold_coverage"] / 100
    prediction_coverage = result["prediction_coverage"] / 100

    if gold_coverage + prediction_coverage == 0:
        return 0

    return (
        2 * gold_coverage * prediction_coverage
        / (gold_coverage + prediction_coverage)
    )


def match_clauses(gold_answers, predictions):

    pairs = []

    for gold_index, gold in enumerate(gold_answers):

        for prediction_index, prediction in enumerate(predictions):

            score = calculate_pair_f1(
                gold["text"],
                prediction
            )

            pairs.append((
                score,
                gold_index,
                prediction_index
            ))

    # Highest-scoring matches first
    pairs.sort(reverse=True)

    matched_gold = set()
    matched_predictions = set()

    for score, gold_index, prediction_index in pairs:

        if score < MATCH_THRESHOLD:
            continue

        if gold_index in matched_gold:
            continue

        if prediction_index in matched_predictions:
            continue

        matched_gold.add(gold_index)
        matched_predictions.add(prediction_index)

    tp = len(matched_gold)
    fp = len(predictions) - len(matched_predictions)
    fn = len(gold_answers) - len(matched_gold)

    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return {
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1
    }


def main():

    ground_truth = load_json(GROUND_TRUTH_PATH)
    prediction_data = load_json(PREDICTION_PATH)

    contract_name = prediction_data["contract_name"]

    actual_contract = next(
        (
            item for item in ground_truth
            if item["contract_name"] == contract_name
        ),
        None
    )

    if actual_contract is None:
        raise ValueError("Contract not found in ground truth")

    overall = {"TP": 0, "FP": 0, "FN": 0}

    print("\nCLAUSE-LEVEL EVALUATION")
    print("Contract:", contract_name)
    print("Matching threshold:", MATCH_THRESHOLD)

    for gold_field, predicted_field in FIELD_MAPPING.items():

        gold_answers = actual_contract["fields"].get(
            gold_field, []
        )

        predictions = get_evidence_predictions(
            prediction_data["fields"].get(predicted_field, {})
        )

        metrics = match_clauses(gold_answers, predictions)

        print("\n" + "=" * 50)
        print("FIELD:", gold_field)
        print("Ground-truth clauses:", len(gold_answers))
        print("Predicted evidence:", len(predictions))
        print("TP:", metrics["TP"])
        print("FP:", metrics["FP"])
        print("FN:", metrics["FN"])
        print(f"Precision: {metrics['precision']:.2%}")
        print(f"Recall:    {metrics['recall']:.2%}")
        print(f"F1 Score:  {metrics['f1']:.2%}")

        for key in overall:
            overall[key] += metrics[key]

    tp = overall["TP"]
    fp = overall["FP"]
    fn = overall["FN"]

    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    print("\n" + "=" * 50)
    print("OVERALL CLAUSE METRICS")
    print("TP:", tp)
    print("FP:", fp)
    print("FN:", fn)
    print(f"Precision: {precision:.2%}")
    print(f"Recall:    {recall:.2%}")
    print(f"F1 Score:  {f1:.2%}")


if __name__ == "__main__":
    main()
