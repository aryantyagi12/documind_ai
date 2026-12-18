
import json
from pathlib import Path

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


def get_predicted_values(field_data):

    status = field_data.get("status")

    if status == "extracted":
        result = field_data.get("result", {})
        return [{
            "value": result.get("value"),
            "evidence": result.get("evidence")
        }]

    if status == "needs_review":
        return [
            {
                "value": item.get("value"),
                "evidence": item.get("evidence")
            }
            for item in field_data.get("candidates", [])
        ]

    return []


def main():

    ground_truth = load_json(GROUND_TRUTH_PATH)

    gt_map = {
        item["contract_name"]: item
        for item in ground_truth
    }

    prediction_files = sorted(
        PREDICTION_FOLDER.glob("*.json")
    )

    for prediction_file in prediction_files:

        if prediction_file.name == "batch_summary.json":
            continue

        prediction = load_json(prediction_file)

        contract_name = prediction["contract_name"]
        actual = gt_map.get(contract_name)

        if actual is None:
            continue

        print("\n" + "=" * 80)
        print("CONTRACT:", contract_name)

        for gold_field, predicted_field in FIELD_MAPPING.items():

            gold_answers = actual["fields"].get(
                gold_field, []
            )

            predicted = get_predicted_values(
                prediction["fields"].get(
                    predicted_field, {}
                )
            )

            print("\n" + "-" * 60)
            print("FIELD:", gold_field)

            print("\nCUAD GROUND TRUTH:")

            if not gold_answers:
                print("No annotation available.")

            for item in gold_answers:
                print("-", item["text"])

            print("\nGEMINI PREDICTIONS:")

            if not predicted:
                print("No prediction.")

            for item in predicted:
                print("Value:", item["value"])
                print("Evidence:", item["evidence"])


if __name__ == "__main__":
    main()
