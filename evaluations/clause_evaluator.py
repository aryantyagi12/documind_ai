
import re


def tokenize(text):
    """Convert text into normalized word tokens."""

    if not text:
        return set()

    text = text.casefold()

    words = re.findall(r"\b\w+\b", text)

    return set(words)


def calculate_clause_overlap(gold_text, predicted_text):

    gold_tokens = tokenize(gold_text)
    predicted_tokens = tokenize(predicted_text)

    if not gold_tokens or not predicted_tokens:
        return {
            "overlap": 0,
            "gold_coverage": 0,
            "prediction_coverage": 0
        }

    common_tokens = gold_tokens & predicted_tokens

    overlap = len(common_tokens)

    gold_coverage = overlap / len(gold_tokens)

    prediction_coverage = overlap / len(predicted_tokens)

    return {
        "overlap": overlap,
        "gold_tokens": len(gold_tokens),
        "prediction_tokens": len(predicted_tokens),
        "gold_coverage": round(gold_coverage * 100, 2),
        "prediction_coverage": round(
            prediction_coverage * 100, 2
        )
    }


if __name__ == "__main__":

    gold = (
        "The term of this Agreement shall be ten (10) years "
        "commencing on the date upon which the Company delivers "
        "to Distributor the last Sample."
    )

    prediction = (
        "The term of this Agreement shall be ten (10) years."
    )

    result = calculate_clause_overlap(gold, prediction)

    print("\nCLAUSE EVALUATION")
    print("Matching words:", result["overlap"])
    print("Gold words:", result["gold_tokens"])
    print("Prediction words:", result["prediction_tokens"])
    print("Gold coverage:", result["gold_coverage"], "%")
    print(
        "Prediction coverage:",
        result["prediction_coverage"],
        "%"
    )
