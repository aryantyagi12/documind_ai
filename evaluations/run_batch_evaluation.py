
import json
import re
import time
from pathlib import Path

from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor


GROUND_TRUTH_PATH = Path("evaluations/ground_truth.json")
PDF_FOLDER = Path("dataset/CUAD_v1/full_contract_pdf")
OUTPUT_FOLDER = Path("evaluations/predictions_batch")

MAX_CONTRACTS = 20


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def normalize_filename(name):
    name = Path(name).stem.casefold()
    return re.sub(r"[^a-z0-9]", "", name)


def build_pdf_index():
    pdf_index = {}

    for pdf_path in PDF_FOLDER.rglob("*"):
        if pdf_path.is_file() and pdf_path.suffix.lower() == ".pdf":
            key = normalize_filename(pdf_path.name)
            pdf_index[key] = pdf_path

    return pdf_index


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


def main():
    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)

    ground_truth = load_json(GROUND_TRUTH_PATH)
    pdf_index = build_pdf_index()

    parser = DocumentParser()
    processor = TextProcessor()
    extractor = ContractExtractor()

    selected_contracts = []

    # Find contracts that have corresponding PDF files.
    for contract in ground_truth:
        contract_name = contract["contract_name"]
        key = normalize_filename(contract_name)

        pdf_path = pdf_index.get(key)

        if pdf_path:
            selected_contracts.append((contract_name, pdf_path))

        if len(selected_contracts) == MAX_CONTRACTS:
            break

    print("Contracts selected:", len(selected_contracts))

    if not selected_contracts:
        print("No matching PDF files found.")
        return

    summary = []

    for index, (contract_name, pdf_path) in enumerate(
        selected_contracts, start=1
    ):
        print("\n" + "=" * 65)
        print(f"CONTRACT {index}/{len(selected_contracts)}")
        print("Name:", contract_name)
        print("PDF:", pdf_path.name)

        start_time = time.perf_counter()

        try:
            # 1. Parse document
            print("\n1. Parsing document...")
            parsed_document = parser.parse_document(str(pdf_path))

            # 2. Create chunks
            print("2. Creating chunks...")
            chunks = processor.process_pages(
                parsed_document["pages"]
            )

            print("Pages:", parsed_document["total_pages_extracted"])
            print("Chunks:", len(chunks))

            if not chunks:
                raise ValueError("No text chunks were created.")

            # 3. Extract fields using Gemini
            print("3. Running Gemini extraction...")
            result = extractor.extract_all_chunks(chunks)

            processing_time = round(
                time.perf_counter() - start_time, 2
            )

            # 4. Save predictions
            prediction = {
                "contract_name": contract_name,
                "pdf_path": str(pdf_path),
                "total_pages": parsed_document["total_pages_extracted"],
                "total_chunks": len(chunks),
                "fields": result["fields"],
                "validation_errors": result.get(
                    "validation_errors", []
                ),
                "total_chunks_attempted": result.get(
                    "total_chunks_attempted", 0
                ),
                "successful_chunks": result.get(
                    "successful_chunks", 0
                ),
                "failed_chunks": result.get(
                    "failed_chunks", 0
                ),
                "processing_time_seconds": processing_time,
                "status": "completed"
            }

            output_name = (
                f"{index:02d}_{normalize_filename(contract_name)}.json"
            )

            save_json(
                OUTPUT_FOLDER / output_name,
                prediction
            )

            summary.append({
                "contract_name": contract_name,
                "status": "completed",
                "chunks": len(chunks),
                "successful_chunks": prediction["successful_chunks"],
                "failed_chunks": prediction["failed_chunks"],
                "processing_time_seconds": processing_time,
                "prediction_file": output_name
            })

            print("\nExtraction completed.")
            print("Successful chunks:", prediction["successful_chunks"])
            print("Failed chunks:", prediction["failed_chunks"])
            print("Processing time:", processing_time, "seconds")

        except Exception as error:
            processing_time = round(
                time.perf_counter() - start_time, 2
            )

            print("Contract failed:", str(error))

            summary.append({
                "contract_name": contract_name,
                "status": "failed",
                "error": str(error),
                "processing_time_seconds": processing_time
            })

        # Save progress after every contract.
        save_json(
            OUTPUT_FOLDER / "batch_summary.json",
            summary
        )

    completed = sum(
        item["status"] == "completed"
        for item in summary
    )

    failed = sum(
        item["status"] == "failed"
        for item in summary
    )

    print("\n" + "=" * 65)
    print("BATCH EVALUATION FINISHED")
    print("Selected:", len(selected_contracts))
    print("Completed:", completed)
    print("Failed:", failed)
    print("Output folder:", OUTPUT_FOLDER)


if __name__ == "__main__":
    main()
