
import json
import re
from pathlib import Path

GROUND_TRUTH_PATH = Path("evaluations/ground_truth.json")
PREDICTION_PATH = Path("evaluations/predictions.json")

FIELD_MAPPING = {
    "Parties": "parties",
    "Agreement Date": "agreement_date",
    "Effective Date": "effective_date",
    "Expiration Date": "expiration_date",
    "Governing Law": "governing_law"
}


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def normalize_text(text):
    """Normalize whitespace and case for span comparison."""
    text = text.casefold()
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def contains_answer(source_text, answer_text):
    """Check whether an annotated answer occurs in source text."""
    source = normalize_text(source_text)
    answer = normalize_text(answer_text)

    return bool(answer) and answer in source


def get_predictions(field_data):

    status = field_data.get("status")

    if status == "extracted":
        return [field_data["result"]]

    if status == "needs_review":
        return field_data.get("candidates", [])

    return []


def evaluate_field(gold_answers, predictions):

    matched_gold = 0
    supported_predictions = 0

    # Check how many CUAD annotations appear
    # in at least one Gemini prediction/evidence.
    for gold in gold_answers:

        found = any(
            contains_answer(
                prediction.get("evidence", ""),
                gold["text"]
            )
            or contains_answer(
                prediction.get("value", ""),
                gold["text"]
            )
            for prediction in predictions
        )

        if found:
            matched_gold += 1

    # Check how many Gemini candidates contain
    # at least one CUAD annotated answer.
    for prediction in predictions:

        supported = any(
            contains_answer(
                prediction.get("evidence", ""),
                gold["text"]
            )
            or contains_answer(
                prediction.get("value", ""),
                gold["text"]
            )
            for gold in gold_answers
        )

        if supported:
            supported_predictions += 1

    return {
        "gold_answers": len(gold_answers),
        "predictions": len(predictions),
        "matched_gold": matched_gold,
        "supported_predictions": supported_predictions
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

    print("CONTRACT:", contract_name)
    print("\nEVIDENCE COVERAGE REPORT")

    total_gold = 0
    total_matched = 0

    for gt_field, predicted_field in FIELD_MAPPING.items():

        gold_answers = actual_contract["fields"].get(
            gt_field, []
        )

        field_data = prediction_data["fields"].get(
            predicted_field, {}
        )

        predictions = get_predictions(field_data)

        metrics = evaluate_field(
            gold_answers,
            predictions
        )

        total_gold += metrics["gold_answers"]
        total_matched += metrics["matched_gold"]

        print("\n" + "=" * 55)
        print("FIELD:", gt_field)
        print("CUAD annotations:", metrics["gold_answers"])
        print("Gemini candidates:", metrics["predictions"])
        print("Annotations found in evidence:", metrics["matched_gold"])
        print("Candidates supported by annotations:",
              metrics["supported_predictions"])

        if metrics["gold_answers"] > 0:
            coverage = (
                metrics["matched_gold"]
                / metrics["gold_answers"]
            ) * 100

            print(f"Evidence coverage: {coverage:.2f}%")

        else:
            print("Evidence coverage: N/A")

    print("\n" + "=" * 55)
    print("OVERALL EVIDENCE COVERAGE")

    if total_gold:
        overall = (total_matched / total_gold) * 100
        print(f"{total_matched}/{total_gold} annotations found")
        print(f"Coverage: {overall:.2f}%")
    else:
        print("No CUAD annotations available")


if __name__ == "__main__":
    main()
