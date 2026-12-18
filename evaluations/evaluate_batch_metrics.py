
import json
from pathlib import Path
from collections import defaultdict

from evaluations.evaluate_metrics import (
    calculate_metrics,
    get_predictions
)

GROUND_TRUTH_PATH = Path("evaluations/ground_truth.json")
PREDICTION_FOLDER = Path("evaluations/predictions_batch")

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


def main():
    ground_truth = load_json(GROUND_TRUTH_PATH)

    ground_truth_map = {
        item["contract_name"]: item
        for item in ground_truth
    }

    prediction_files = sorted(
        PREDICTION_FOLDER.glob("*.json")
    )

    prediction_files = [
        path for path in prediction_files
        if path.name != "batch_summary.json"
    ]

    totals = defaultdict(
        lambda: {"TP": 0, "FP": 0, "FN": 0}
    )

    print("\nBATCH ACCURACY EVALUATION")

    evaluated = 0

    for prediction_file in prediction_files:

        prediction = load_json(prediction_file)
        contract_name = prediction["contract_name"]

        actual = ground_truth_map.get(contract_name)

        if actual is None:
            print("Ground truth missing:", contract_name)
            continue

        evaluated += 1

        print("\n" + "=" * 65)
        print("CONTRACT:", contract_name)

        for gold_field, predicted_field in FIELD_MAPPING.items():

            gold_answers = actual["fields"].get(
                gold_field, []
            )

            predicted_values = get_predictions(
                prediction["fields"].get(
                    predicted_field, {}
                )
            )

            metrics = calculate_metrics(
                gold_answers,
                predicted_values,
                gold_field
            )

            for key in ["TP", "FP", "FN"]:
                totals[gold_field][key] += metrics[key]

            print(
                f"{gold_field}: "
                f"TP={metrics['TP']} "
                f"FP={metrics['FP']} "
                f"FN={metrics['FN']} "
                f"F1={metrics['f1']:.2%}"
            )

    print("\n" + "=" * 65)
    print("AGGREGATED FIELD METRICS")
    print("Contracts evaluated:", evaluated)

    overall = {"TP": 0, "FP": 0, "FN": 0}

    for field, values in totals.items():

        tp = values["TP"]
        fp = values["FP"]
        fn = values["FN"]

        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0

        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0
        )

        print("\n", field)
        print("TP:", tp, "FP:", fp, "FN:", fn)
        print(f"Precision: {precision:.2%}")
        print(f"Recall: {recall:.2%}")
        print(f"F1: {f1:.2%}")

        for key in overall:
            overall[key] += values[key]

    tp = overall["TP"]
    fp = overall["FP"]
    fn = overall["FN"]

    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0
    )

    print("\n" + "=" * 65)
    print("OVERALL BATCH METRICS")
    print("TP:", tp, "FP:", fp, "FN:", fn)
    print(f"Precision: {precision:.2%}")
    print(f"Recall: {recall:.2%}")
    print(f"F1 Score: {f1:.2%}")


if __name__ == "__main__":
    main()
