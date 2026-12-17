
from pathlib import Path
from docling.document_converter import DocumentConverter


class DocumentParser:

    def __init__(self):
        self.converter = DocumentConverter()

    def parse_document(self, file_path: str) -> dict:

        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        result = self.converter.convert(str(path))
        document = result.document

        # Full Markdown representation
        markdown_text = document.export_to_markdown()

        # Collect content page by page
        pages = {}

        for item, level in document.iterate_items():

            if not item.prov:
                continue

            page_number = item.prov[0].page_no

            # Extract text from the document item
            if hasattr(item, "export_to_markdown"):
                try:
                    item_text = item.export_to_markdown(doc=document)
                except Exception:
                    item_text = getattr(item, "text", "")
            else:
                item_text = getattr(item, "text", "")

            if not item_text:
                continue

            pages.setdefault(page_number, [])
            pages[page_number].append(item_text)

        # Convert page content into a clean dictionary
        page_data = []

        for page_number, content in sorted(pages.items()):
            page_data.append({
                "page_number": page_number,
                "text": "\n".join(content)
            })

        return {
            "filename": path.name,
            "content": markdown_text,
            "pages": page_data,
            "total_pages_extracted": len(page_data),
            "character_count": len(markdown_text)
        }
