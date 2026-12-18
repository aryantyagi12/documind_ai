
import json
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


def main():

    ground_truth = load_json(GROUND_TRUTH_PATH)
    prediction = load_json(PREDICTION_PATH)

    contract_name = prediction["contract_name"]

    # Find matching CUAD contract
    actual_contract = next(
        (
            contract for contract in ground_truth
            if contract["contract_name"] == contract_name
        ),
        None
    )

    if actual_contract is None:
        raise ValueError("Contract not found in ground truth")

    print("CONTRACT:", contract_name)

    for gt_field, predicted_field in FIELD_MAPPING.items():

        actual_answers = actual_contract["fields"].get(
            gt_field, []
        )

        predicted_data = prediction["fields"].get(
            predicted_field, {}
        )

        status = predicted_data.get("status")

        if status == "extracted":
            predicted_answers = [
                predicted_data["result"]
            ]

        elif status == "needs_review":
            predicted_answers = predicted_data.get(
                "candidates", []
            )

        else:
            predicted_answers = []

        print("\n" + "=" * 65)
        print("FIELD:", gt_field)
        print("GEMINI STATUS:", status)

        print("\nCUAD GROUND TRUTH:")

        if not actual_answers:
            print("No annotated answer")

        for index, answer in enumerate(actual_answers, 1):
            print(f"{index}. {answer['text']}")

        print("\nGEMINI PREDICTIONS:")

        if not predicted_answers:
            print("No prediction")

        for index, answer in enumerate(predicted_answers, 1):
            print(f"{index}. {answer.get('value')}")

            print("   Evidence:", answer.get("evidence"))
            print("   Page:", answer.get("page_number"))


if __name__ == "__main__":
    main()

