
import json
import re
from pathlib import Path

INPUT_FILE = Path("dataset/CUAD_v1/CUAD_v1.json")
OUTPUT_FILE = Path("evaluations/ground_truth.json")

TARGET_CATEGORIES = {
    "Parties",
    "Agreement Date",
    "Effective Date",
    "Expiration Date",
    "Governing Law"
}


def create_ground_truth():

    with open(INPUT_FILE, "r", encoding="utf-8") as file:
        dataset = json.load(file)

    ground_truth = []

    summary = {
        category: {
            "contracts_found": 0,
            "total_answers": 0,
            "verified_answers": 0,
            "invalid_answers": 0,
            "no_answer_contracts": 0
        }
        for category in TARGET_CATEGORIES
    }

    for contract in dataset["data"]:

        contract_record = {
            "contract_name": contract["title"],
            "fields": {}
        }

        for paragraph in contract.get("paragraphs", []):

            context = paragraph.get("context", "")

            for qa in paragraph.get("qas", []):

                question = qa.get("question", "")

                match = re.search(
                    r'related to "([^"]+)"',
                    question
                )

                if not match:
                    continue

                category = match.group(1)

                if category not in TARGET_CATEGORIES:
                    continue

                answers = qa.get("answers", [])

                field_answers = contract_record["fields"].setdefault(
                    category, []
                )

                for answer in answers:

                    answer_text = answer["text"]
                    answer_start = answer["answer_start"]
                    answer_end = answer_start + len(answer_text)

                    actual_text = context[answer_start:answer_end]

                    is_verified = actual_text == answer_text

                    field_answers.append({
                        "text": answer_text,
                        "answer_start": answer_start,
                        "answer_end": answer_end,
                        "span_verified": is_verified
                    })

        # Add missing categories explicitly
        for category in TARGET_CATEGORIES:

            answers = contract_record["fields"].get(category, [])

            if answers:
                summary[category]["contracts_found"] += 1
            else:
                summary[category]["no_answer_contracts"] += 1

            for answer in answers:

                summary[category]["total_answers"] += 1

                if answer["span_verified"]:
                    summary[category]["verified_answers"] += 1
                else:
                    summary[category]["invalid_answers"] += 1

        ground_truth.append(contract_record)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(
            ground_truth,
            file,
            indent=2,
            ensure_ascii=False
        )

    print("\nGROUND TRUTH CREATED SUCCESSFULLY")
    print("Total contracts:", len(ground_truth))
    print("Output file:", OUTPUT_FILE)

    print("\nCATEGORY SUMMARY")

    for category, stats in summary.items():

        print(f"\n{category}")
        for key, value in stats.items():
            print(f"  {key}: {value}")


if __name__ == "__main__":
    create_ground_truth()
