
from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor
from app.database.database import DatabaseManager
import json
# Step 1: Parse the contract
parser = DocumentParser()

document = parser.parse_document(
    "data/raw/sample.pdf"
)
database = DatabaseManager()

registration = database.register_document(
    "data/raw/sample.pdf"
)

document_id = registration["document_id"]

print("Document ID:", document_id)
print("Duplicate:", registration["is_duplicate"])


# Step 2: Create chunks
processor = TextProcessor()

chunks = processor.process_pages(
    document["pages"]
)

if not chunks:
    raise ValueError("No chunks were created")


# Step 3: Extract information from every chunk
extractor = ContractExtractor()

result = extractor.extract_all_chunks(chunks)

# Save extraction in DuckDB
run_id = database.save_extraction(
    document_id=document_id,
    result=result
)

print("\nExtraction saved successfully!")
print("Run ID:", run_id)


# Retrieve document
saved_document = database.get_document(document_id)

print("\nSAVED DOCUMENT:")
print(saved_document)


# Retrieve extracted fields
saved_fields = database.get_fields_for_run(run_id)

print("\nSAVED EXTRACTION FIELDS:")

for field in saved_fields:
    print(field)


# Step 4: Display the final result


print("\nFINAL CONTRACT EXTRACTION\n")

print(
    json.dumps(
        result,
        indent=4,
        ensure_ascii=False
    )
)
print("\nFAILED CHUNKS / VALIDATION ERRORS")

for error in result["validation_errors"]:
    print("\n-----------------------")
    print("Chunk:", error.get("chunk_number"))
    print("Page:", error.get("page_number"))
    print("Error:", error.get("error"))