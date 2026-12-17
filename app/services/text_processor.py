
import re


class TextProcessor:

    def clean_text(self, text: str) -> str:
        """
        Clean unnecessary whitespace from extracted text.
        """

        # Replace multiple spaces or tabs with one space
        text = re.sub(r"[ \t]+", " ", text)

        # Remove excessive blank lines
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text.strip()

    def create_chunks(
        self,
        text: str,
        page_number: int,
        chunk_size: int = 2000,
        overlap: int = 300
    ) -> list:

        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")

        if overlap < 0 or overlap >= chunk_size:
            raise ValueError("overlap must be between 0 and chunk_size")

        text = self.clean_text(text)

        chunks = []
        start = 0

        while start < len(text):

            end = min(start + chunk_size, len(text))

            # Try to end at a word boundary
            if end < len(text):
                boundary = text.rfind(" ", start, end)

                if boundary > start:
                    end = boundary

            chunk_text = text[start:end].strip()

            if chunk_text:
                chunks.append({
                    "page_number": page_number,
                    "chunk_number": len(chunks) + 1,
                    "text": chunk_text,
                    "character_count": len(chunk_text)
                })

            if end >= len(text):
                break

            start = end - overlap

        return chunks

    def process_pages(self, pages: list) -> list:
        """
        Clean and chunk all extracted pages.
        """

        all_chunks = []

        for page in pages:

            page_number = page["page_number"]
            text = page["text"]

            chunks = self.create_chunks(
                text=text,
                page_number=page_number
            )

            all_chunks.extend(chunks)

        return all_chunks
