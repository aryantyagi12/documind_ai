
import re
from datetime import datetime

def normalize_date(text):
    if not text:
        return None

    text = text.strip()

    # Remove ordinal suffixes
    text = re.sub(
        r"\b(\d{1,2})(st|nd|rd|th)\b",
        r"\1",
        text,
        flags=re.IGNORECASE
    )

    # Remove common wording
    text = re.sub(
        r"\bday of\b",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\bthis\b",
        "",
        text,
        flags=re.IGNORECASE
    )

    # Remove trailing punctuation
    text = text.rstrip(".,;:")

    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()

    formats = [
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%d %B, %Y",
        "%d %B %Y",
        "%d %b, %Y",
        "%d %b %Y"
    ]

    for date_format in formats:
        try:
            parsed = datetime.strptime(text, date_format)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None

def normalize_party_names(text):
    if not text:
        return []

    # Split combined party names
    names = re.split(r"\s+and\s+", text, flags=re.IGNORECASE)

    ignored_terms = {
        "company",
        "distributor",
        "party",
        "parties"
    }

    normalized = set()

    for name in names:
        name = name.strip()

        # Remove surrounding punctuation
        name = name.strip(" ,.;:")

        # Ignore defined terms
        if name.casefold() in ignored_terms:
            continue

        # Normalize punctuation and whitespace
        name = re.sub(r"[^\w\s]", "", name)
        name = re.sub(r"\s+", " ", name).strip().casefold()

        if name:
            normalized.add(name)

    return normalized




def normalize_jurisdiction(text):
    if not text:
        return None

    # Convert to lowercase
    text = text.casefold().strip()

    # Normalize multiple spaces and newlines FIRST
    text = re.sub(r"\s+", " ", text)

    # Extract jurisdiction from governing-law clauses
    match = re.search(
        r"laws of\s+(?:the\s+)?(?:state of\s+)?"
        r"([a-z][a-z\s]*?)(?=[.,;]|$)",
        text
    )

    if match:
        text = match.group(1)

    else:
        text = re.sub(
            r"^(?:the\s+)?state of\s+",
            "",
            text
        )

    # Remove punctuation and extra spaces
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    return text or None



if __name__ == "__main__":

    print("PARTY TEST")

    party = (
        "Electric City Corp. and "
        "Electric City of Illinois LLC"
    )

    print(normalize_party_names(party))

    print("\nJURISDICTION TEST")

    examples = [
        "Illinois",
        "State of Illinois",
        "This Agreement is to be construed "
        "according to the laws of the State of Illinois."
    ]

    for example in examples:
        print(example, "->", normalize_jurisdiction(example))

