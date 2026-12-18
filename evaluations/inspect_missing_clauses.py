
import json
from pathlib import Path

GROUND_TRUTH_PATH = Path("evaluations/ground_truth.json")
PREDICTION_PATH = Path("evaluations/predictions.json")


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def main():
    ground_truth = load_json(GROUND_TRUTH_PATH)
    prediction = load_json(PREDICTION_PATH)

    contract_name = prediction["contract_name"]

    contract = next(
        item for item in ground_truth
        if item["contract_name"] == contract_name
    )

    for field_name in ["Effective Date", "Expiration Date"]:

        print("\n" + "=" * 70)
        print("FIELD:", field_name)
        print("=" * 70)

        answers = contract["fields"].get(field_name, [])

        for index, answer in enumerate(answers, start=1):
            print(f"\nGround-truth clause {index}:")
            print(answer["text"])

        predicted_field = (
            "effective_date"
            if field_name == "Effective Date"
            else "expiration_date"
        )

        result = prediction["fields"].get(predicted_field, {})

        print("\nGemini extraction status:")
        print(result.get("status"))

        print("\nGemini evidence:")

        if result.get("status") == "extracted":
            print(result["result"].get("evidence"))

        elif result.get("status") == "needs_review":
            for candidate in result.get("candidates", []):
                print(candidate.get("evidence"))

        else:
            print("No evidence extracted.")


if __name__ == "__main__":
    main()
