
import re


class TextProcessor:

    def clean_text(self, text: str) -> str:
        """Clean unnecessary whitespace from extracted text."""
        text = text.replace("\xa0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def create_chunks(
        self,
        text: str,
        page_number: int,
        chunk_size: int = 15000,
        overlap: int = 500,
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

            if end < len(text):
                boundary = text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary

            chunk_text = text[start:end].strip()

            if chunk_text:
                chunks.append({
                    "page_number": page_number,
                    "page_numbers": [page_number],
                    "page_texts": [(page_number, chunk_text)],
                    "chunk_number": len(chunks) + 1,
                    "text": chunk_text,
                    "character_count": len(chunk_text),
                })

            if end >= len(text):
                break

            start = end - overlap

        return chunks

    def process_pages(
        self,
        pages: list,
        max_chunk_chars: int = 15000,
        overlap: int = 500,
    ) -> list:
        """
        Clean and pack consecutive pages into larger chunks (up to max_chunk_chars)
        to minimize LLM API calls while keeping exact per-page text for attribution.
        """
        if max_chunk_chars <= 0:
            raise ValueError("max_chunk_chars must be positive")

        all_chunks = []
        buffer_pages: list[tuple[int, str]] = []
        buffer_chars = 0

        def flush_buffer():
            nonlocal buffer_pages, buffer_chars
            if not buffer_pages:
                return
            combined_text = "\n\n".join(text for _, text in buffer_pages)
            page_nums = [page_no for page_no, _ in buffer_pages]
            all_chunks.append({
                "page_number": page_nums[0],
                "page_numbers": page_nums,
                "page_texts": list(buffer_pages),
                "chunk_number": len(all_chunks) + 1,
                "text": combined_text,
                "character_count": len(combined_text),
            })
            buffer_pages = []
            buffer_chars = 0

        for page in pages:
            page_number = page["page_number"]
            cleaned = self.clean_text(page["text"])
            if not cleaned:
                continue

            # If a single page exceeds max_chunk_chars, flush current buffer and split the page.
            if len(cleaned) > max_chunk_chars:
                flush_buffer()
                for sub_chunk in self.create_chunks(
                    text=cleaned,
                    page_number=page_number,
                    chunk_size=max_chunk_chars,
                    overlap=overlap,
                ):
                    sub_chunk["chunk_number"] = len(all_chunks) + 1
                    all_chunks.append(sub_chunk)
                continue

            projected = buffer_chars + (2 if buffer_pages else 0) + len(cleaned)
            if buffer_pages and projected > max_chunk_chars:
                flush_buffer()

            buffer_pages.append((page_number, cleaned))
            buffer_chars += (2 if len(buffer_pages) > 1 else 0) + len(cleaned)

        flush_buffer()
        return all_chunks
