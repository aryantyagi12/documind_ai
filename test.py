
from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor


# Step 1: Parse PDF
parser = DocumentParser()

document = parser.parse_document(
    "data/raw/sample.pdf"
)

print("Document:", document["filename"])
print("Pages extracted:", document["total_pages_extracted"])


# Step 2: Process pages
processor = TextProcessor()

chunks = processor.process_pages(
    document["pages"]
)

print("\nTotal chunks:", len(chunks))


# Step 3: Display chunks
for chunk in chunks:

    print("\n-------------------------")
    print("Page:", chunk["page_number"])
    print("Chunk:", chunk["chunk_number"])
    print("Characters:", chunk["character_count"])
    print("Text preview:", chunk["text"][:300])
