
import json
import re
from pathlib import Path
from evaluations.normalizers import (
    normalize_date,
    normalize_party_names,
    normalize_jurisdiction
)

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
    text = text.casefold()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^\w\s]", "", text)
    return text.strip()


def get_predictions(field_data):
    status = field_data.get("status")

    if status == "extracted":
        return [field_data["result"]["value"]]

    if status == "needs_review":
        return [
            candidate["value"]
            for candidate in field_data.get("candidates", [])
        ]

    return []





def calculate_metrics(gold_answers, predictions, field_name):

    gold_values = set()
    predicted_values = set()

    # Normalize Parties
    if field_name == "Parties":

        for item in gold_answers:
            gold_values.update(
                normalize_party_names(item["text"])
            )

        for value in predictions:
            predicted_values.update(
                normalize_party_names(value)
            )

    # Normalize Agreement Date
    elif field_name == "Agreement Date":

        gold_values = {
            normalize_date(item["text"])
            for item in gold_answers
            if normalize_date(item["text"])
        }

        predicted_values = {
            normalize_date(value)
            for value in predictions
            if normalize_date(value)
        }

    # Normalize Governing Law
    elif field_name == "Governing Law":

        gold_values = {
            normalize_jurisdiction(item["text"])
            for item in gold_answers
            if normalize_jurisdiction(item["text"])
        }

        predicted_values = {
            normalize_jurisdiction(value)
            for value in predictions
            if normalize_jurisdiction(value)
        }

    # Temporary exact normalized matching for other fields
    else:

        gold_values = {
            normalize_text(item["text"])
            for item in gold_answers
            if item.get("text")
        }

        predicted_values = {
            normalize_text(value)
            for value in predictions
            if value
        }

    true_positive = len(gold_values & predicted_values)
    false_positive = len(predicted_values - gold_values)
    false_negative = len(gold_values - predicted_values)

    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive else 0
    )

    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative else 0
    )

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    return {
        "TP": true_positive,
        "FP": false_positive,
        "FN": false_negative,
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

    overall = {
        "TP": 0,
        "FP": 0,
        "FN": 0
    }

    print("\nCONTRACT:", contract_name)
    print("\nEXTRACTION METRICS")

    for gold_field, predicted_field in FIELD_MAPPING.items():

        gold_answers = actual_contract["fields"].get(gold_field, [])

        predictions = get_predictions(
            prediction_data["fields"].get(predicted_field, {})
        )


        if gold_field == "Governing Law":

            print("\nDEBUG GOVERNING LAW")

            print("GROUND TRUTH:")

            for item in gold_answers:
                print("Original:", item["text"])
                print(
                    "Normalized:",
                    normalize_jurisdiction(item["text"])
                )

            print("\nGEMINI PREDICTIONS:")

            for value in predictions:
                print("Original:", value)
                print(
                    "Normalized:",
                    normalize_jurisdiction(value)
                )


        










        metrics = calculate_metrics(gold_answers,predictions,gold_field)

        for key in overall:
            overall[key] += metrics[key]

        print("\n" + "=" * 50)
        print("FIELD:", gold_field)
        print("TP:", metrics["TP"])
        print("FP:", metrics["FP"])
        print("FN:", metrics["FN"])
        print(f"Precision: {metrics['precision']:.2%}")
        print(f"Recall:    {metrics['recall']:.2%}")
        print(f"F1 Score:  {metrics['f1']:.2%}")

   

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
    print("OVERALL METRICS")
    print("TP:", tp)
    print("FP:", fp)
    print("FN:", fn)
    print(f"Precision: {precision:.2%}")
    print(f"Recall:    {recall:.2%}")
    print(f"F1 Score:  {f1:.2%}")


if __name__ == "__main__":
    main()
