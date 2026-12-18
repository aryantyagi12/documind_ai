
import json
from pathlib import Path

from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor


PDF_PATH = Path(
    "dataset/CUAD_v1/full_contract_pdf/Part_III/Distributor/"
    "LIMEENERGYCO_09_09_1999-EX-10-DISTRIBUTOR AGREEMENT.PDF"
)

OUTPUT_PATH = Path("evaluations/predictions.json")


def run_evaluation():

    print("1. Parsing contract...")

    parser = DocumentParser()
    parsed_document = parser.parse_document(str(PDF_PATH))

    print("Pages extracted:", parsed_document["total_pages_extracted"])

    print("\n2. Creating chunks...")

    processor = TextProcessor()
    chunks = processor.process_pages(parsed_document["pages"])

    print("Total chunks:", len(chunks))

    print("\n3. Running Gemini extraction...")

    extractor = ContractExtractor()
    result = extractor.extract_all_chunks(chunks)

    print("\n4. Saving predictions...")

    prediction = {
        "contract_name": PDF_PATH.stem,
        "fields": result["fields"],
        "validation_errors": result.get("validation_errors", []),
        "total_chunks_attempted": result.get("total_chunks_attempted", 0),
        "successful_chunks": result.get("successful_chunks", 0),
        "failed_chunks": result.get("failed_chunks", 0)
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as file:
        json.dump(
            prediction,
            file,
            indent=2,
            ensure_ascii=False
        )

    print("\nPREDICTIONS SAVED")
    print("File:", OUTPUT_PATH)

    print("\nEXTRACTION RESULTS:")
    print(json.dumps(result["fields"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    run_evaluation()
