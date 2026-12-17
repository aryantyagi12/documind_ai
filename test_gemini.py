
from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.gemini_extractor import GeminiExtractor


# 1. Parse PDF
parser = DocumentParser()

document = parser.parse_document(
    "data/raw/sample.pdf"
)


# 2. Create chunks
processor = TextProcessor()

chunks = processor.process_pages(
    document["pages"]
)

if not chunks:
    raise ValueError("No chunks found in the document")


# 3. Initialize Gemini
extractor = GeminiExtractor()


# 4. Test extraction on the first chunk
result = extractor.extract_from_chunk(chunks[0])


# 5. Display result
print("\nGEMINI EXTRACTION RESULT\n")

print(result.model_dump_json(indent=4))
