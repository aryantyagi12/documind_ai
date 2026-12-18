
import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

GROUND_TRUTH_PATH = ROOT_DIR / "evaluations" / "ground_truth.json"
PREDICTIONS_DIR = ROOT_DIR / "evaluations" / "predictions_batch"
OUTPUT_PATH = ROOT_DIR / "evaluations" / "batch_evidence_coverage.json"

FIELD_MAPPING = {
    "Parties": "parties",
    "Agreement Date": "agreement_date",
    "Effective Date": "effective_date",
    "Expiration Date": "expiration_date",
    "Governing Law": "governing_law",
}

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
    return set(normalize_text(text).split())


def calculate_match_score(gold_text, evidence):
    """
    Check how much of a CUAD annotation appears
    in Gemini's supporting evidence.
    """
    gold_normalized = normalize_text(gold_text)
    evidence_normalized = normalize_text(evidence)

    if not gold_normalized or not evidence_normalized:
        return 0.0

    # Exact containment
    if gold_normalized in evidence_normalized:
        return 1.0

    gold_tokens = get_tokens(gold_text)
    evidence_tokens = get_tokens(evidence)

    if not gold_tokens:
        return 0.0

    common_tokens = gold_tokens.intersection(evidence_tokens)

    return len(common_tokens) / len(gold_tokens)


def get_gold_answers(contract, field_name):
    answers = contract.get("fields", {}).get(field_name, [])

    return [
        answer["text"]
        for answer in answers
        if isinstance(answer, dict) and answer.get("text")
    ]


def get_prediction_candidates(contract, field_name):
    """Extract candidate values and their evidence."""
    field_data = contract.get("fields", {}).get(
        field_name, {}
    )

    if not isinstance(field_data, dict):
        return []

    status = field_data.get("status")

    if status == "extracted":
        result = field_data.get("result", {})
        candidates = [result] if isinstance(result, dict) else []

    elif status == "needs_review":
        candidates = field_data.get("candidates", [])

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


def evaluate_field(gold_answers, predictions):
    """
    Many-to-many evidence matching.

    One prediction's evidence can support multiple gold annotations.
    One gold annotation can also appear in multiple prediction evidences.
    """

    gold_results = []

    for gold_text in gold_answers:

        matching_predictions = []

        for pred_index, prediction in enumerate(predictions):

            score = calculate_match_score(
                gold_text,
                prediction["evidence"]
            )

            if score >= MATCH_THRESHOLD:
                matching_predictions.append({
                    "prediction_index": pred_index,
                    "prediction_value": prediction["value"],
                    "score": round(score, 3),
                    "evidence": prediction["evidence"]
                })

        gold_results.append({
            "gold_text": gold_text,
            "found": len(matching_predictions) > 0,
            "matching_predictions": matching_predictions
        })

    prediction_results = []

    for pred_index, prediction in enumerate(predictions):

        matching_gold = []

        for gold_text in gold_answers:

            score = calculate_match_score(
                gold_text,
                prediction["evidence"]
            )

            if score >= MATCH_THRESHOLD:
                matching_gold.append({
                    "gold_text": gold_text,
                    "score": round(score, 3)
                })

        prediction_results.append({
            "prediction_index": pred_index,
            "prediction_value": prediction["value"],
            "evidence": prediction["evidence"],
            "supported": len(matching_gold) > 0,
            "matching_gold": matching_gold
        })

    gold_found = sum(
        1 for item in gold_results if item["found"]
    )

    gold_missed = len(gold_answers) - gold_found

    supported_predictions = sum(
        1 for item in prediction_results if item["supported"]
    )

    unsupported_predictions = (
        len(predictions) - supported_predictions
    )

    gold_coverage = (
        round(gold_found / len(gold_answers) * 100, 2)
        if gold_answers else None
    )

    evidence_support_rate = (
        round(
            supported_predictions / len(predictions) * 100,
            2
        )
        if predictions else None
    )

    return {
        "gold_count": len(gold_answers),
        "gold_found": gold_found,
        "gold_missed": gold_missed,
        "gold_coverage_percent": gold_coverage,
        "prediction_count": len(predictions),
        "supported_predictions": supported_predictions,
        "unsupported_predictions": unsupported_predictions,
        "evidence_support_rate_percent": evidence_support_rate,
        "gold_details": gold_results,
        "prediction_details": prediction_results
    }


def main():
    print("Loading CUAD ground truth...")

    with open(GROUND_TRUTH_PATH, "r", encoding="utf-8") as file:
        ground_truth = json.load(file)

    ground_truth_by_name = {
        item["contract_name"]: item
        for item in ground_truth
    }

    prediction_files = [
        path
        for path in PREDICTIONS_DIR.glob("*.json")
        if path.name != "batch_summary.json"
    ]

    print("Prediction files found:", len(prediction_files))

    aggregate = {
        field: {
            "gold_count": 0,
            "gold_found": 0,
            "prediction_count": 0,
            "supported_predictions": 0
        }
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

        print("\nContract:", contract_name)

        contract_report = {
            "contract_name": contract_name,
            "fields": {}
        }

        for gold_field, prediction_field in FIELD_MAPPING.items():

            gold_answers = get_gold_answers(
                gold_contract,
                gold_field
            )

            predictions = get_prediction_candidates(
                prediction_contract,
                prediction_field
            )

            result = evaluate_field(
                gold_answers,
                predictions
            )

            contract_report["fields"][gold_field] = result

            aggregate[gold_field]["gold_count"] += result["gold_count"]
            aggregate[gold_field]["gold_found"] += result["gold_found"]

            aggregate[gold_field]["prediction_count"] += (
                result["prediction_count"]
            )

            aggregate[gold_field]["supported_predictions"] += (
                result["supported_predictions"]
            )

            print(
                f"  {gold_field}: "
                f"Gold coverage={result['gold_coverage_percent']}% | "
                f"Evidence support="
                f"{result['evidence_support_rate_percent']}%"
            )

        contract_reports.append(contract_report)

    aggregate_report = {}

    total_gold = 0
    total_gold_found = 0
    total_predictions = 0
    total_supported = 0

    for field, counts in aggregate.items():

        gold_coverage = (
            round(
                counts["gold_found"] / counts["gold_count"] * 100,
                2
            )
            if counts["gold_count"] else None
        )

        support_rate = (
            round(
                counts["supported_predictions"]
                / counts["prediction_count"] * 100,
                2
            )
            if counts["prediction_count"] else None
        )

        aggregate_report[field] = {
            **counts,
            "gold_missed": (
                counts["gold_count"] - counts["gold_found"]
            ),
            "gold_coverage_percent": gold_coverage,
            "unsupported_predictions": (
                counts["prediction_count"]
                - counts["supported_predictions"]
            ),
            "evidence_support_rate_percent": support_rate
        }

        total_gold += counts["gold_count"]
        total_gold_found += counts["gold_found"]
        total_predictions += counts["prediction_count"]
        total_supported += counts["supported_predictions"]

    overall = {
        "gold_count": total_gold,
        "gold_found": total_gold_found,
        "gold_missed": total_gold - total_gold_found,
        "gold_coverage_percent": (
            round(total_gold_found / total_gold * 100, 2)
            if total_gold else None
        ),
        "prediction_count": total_predictions,
        "supported_predictions": total_supported,
        "unsupported_predictions": total_predictions - total_supported,
        "evidence_support_rate_percent": (
            round(total_supported / total_predictions * 100, 2)
            if total_predictions else None
        )
    }

    report = {
        "matching_method": (
            "Many-to-many exact normalized containment, "
            "otherwise gold-token coverage"
        ),
        "match_threshold": MATCH_THRESHOLD,
        "contracts_evaluated": len(contract_reports),
        "field_metrics": aggregate_report,
        "overall": overall,
        "contract_reports": contract_reports
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\n========== AGGREGATE EVIDENCE RESULTS ==========")

    for field, metrics in aggregate_report.items():
        print(
            f"{field}: "
            f"Gold coverage={metrics['gold_coverage_percent']}% | "
            f"Evidence support="
            f"{metrics['evidence_support_rate_percent']}%"
        )

    print("\n========== OVERALL RESULTS ==========")
    print("Gold annotations:", overall["gold_count"])
    print("Gold annotations found:", overall["gold_found"])
    print("Gold annotations missed:", overall["gold_missed"])
    print("Gold coverage:", overall["gold_coverage_percent"], "%")

    print("Prediction candidates:", overall["prediction_count"])
    print("Supported candidates:", overall["supported_predictions"])
    print("Unsupported candidates:", overall["unsupported_predictions"])
    print("Evidence support rate:",
          overall["evidence_support_rate_percent"], "%")

    print("\nDetailed report saved to:", OUTPUT_PATH)


if __name__ == "__main__":
    main()
