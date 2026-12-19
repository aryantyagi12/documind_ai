
import logging
from pathlib import Path
import threading
import time

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

logger = logging.getLogger(__name__)

MIN_PAGE_CHARS = 40


def _group_contiguous_pages(page_numbers: list[int]) -> list[tuple[int, int]]:
    """Group sorted 1-based page numbers into inclusive (start, end) ranges."""
    if not page_numbers:
        return []

    ranges = []
    start = prev = page_numbers[0]
    for page_no in page_numbers[1:]:
        if page_no == prev + 1:
            prev = page_no
        else:
            ranges.append((start, prev))
            start = prev = page_no
    ranges.append((start, prev))
    return ranges


class DocumentParser:
    """Fast native parser for digital PDFs and DOCX, with page-selective Docling OCR fallback."""

    def __init__(self):
        self._converter = None
        self._converter_lock = threading.Lock()

    def _get_converter(self):
        """Lazily import and initialize Docling once (thread-safe) for scanned PDFs or fallbacks."""
        if self._converter is None:
            with self._converter_lock:
                if self._converter is None:
                    from docling.datamodel.base_models import InputFormat
                    from docling.datamodel.pipeline_options import PdfPipelineOptions
                    from docling.document_converter import DocumentConverter, PdfFormatOption

                    pdf_options = PdfPipelineOptions(
                        do_ocr=True,
                        do_table_structure=False,
                        generate_page_images=False,
                        generate_picture_images=False,
                    )
                    self._converter = DocumentConverter(
                        format_options={
                            InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)
                        }
                    )
        return self._converter

    def _extract_docling_pages(self, path: Path, page_range: tuple[int, int] | None = None) -> dict[int, str]:
        """Run Docling on the document (or a specific 1-based page_range) and return {page_no: text}."""
        converter = self._get_converter()
        result = (
            converter.convert(str(path), page_range=page_range)
            if page_range is not None
            else converter.convert(str(path))
        )
        document = result.document
        pages: dict[int, list[str]] = {}

        for item, _level in document.iterate_items():
            if not item.prov:
                continue

            page_number = item.prov[0].page_no
            if hasattr(item, "export_to_markdown"):
                try:
                    item_text = item.export_to_markdown(doc=document)
                except Exception:
                    item_text = getattr(item, "text", "")
            else:
                item_text = getattr(item, "text", "")

            if item_text:
                pages.setdefault(page_number, []).append(item_text)

        return {
            page_no: "\n".join(content)
            for page_no, content in sorted(pages.items())
        }

    def _build_response(self, filename: str, pages_by_number: dict[int, str]) -> dict:
        page_data = [
            {"page_number": page_no, "text": text}
            for page_no, text in sorted(pages_by_number.items())
            if text
        ]
        full_text = "\n\n".join(page["text"] for page in page_data)
        return {
            "filename": filename,
            "content": full_text,
            "pages": page_data,
            "total_pages_extracted": len(page_data),
            "character_count": len(full_text),
        }

    def _parse_pdf(self, path: Path) -> dict:
        """Extract text via pypdfium2 and run Docling OCR only on scanned pages with images."""
        pages_by_number: dict[int, str] = {}
        scanned_pages: list[int] = []

        pdf = pdfium.PdfDocument(str(path))
        try:
            total_pages = len(pdf)
            for index in range(total_pages):
                page_number = index + 1
                page = pdf[index]
                has_image = False
                textpage = page.get_textpage()
                try:
                    raw_text = textpage.get_text_range()
                    cleaned = (
                        raw_text.replace("\r\n", "\n")
                        .replace("\r", "\n")
                        .replace("\xa0", " ")
                        .strip()
                    )
                    if len(cleaned) < MIN_PAGE_CHARS:
                        has_image = any(
                            True
                            for _ in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE])
                        )
                finally:
                    textpage.close()
                    page.close()

                if cleaned:
                    pages_by_number[page_number] = cleaned

                if len(cleaned) < MIN_PAGE_CHARS and has_image:
                    scanned_pages.append(page_number)
        finally:
            pdf.close()

        if scanned_pages:
            logger.info(
                "Detected %d scanned page(s) in %s; running page-selective Docling OCR.",
                len(scanned_pages),
                path.name,
            )
            for page_range in _group_contiguous_pages(scanned_pages):
                ocr_pages = self._extract_docling_pages(path, page_range=page_range)
                for page_no, text in ocr_pages.items():
                    if text:
                        pages_by_number[page_no] = text

        return self._build_response(path.name, pages_by_number)

    def _parse_docx_fast(self, path: Path) -> dict:
        """Extract paragraphs and tables directly from DOCX using python-docx."""
        from docx import Document

        doc = Document(str(path))
        blocks = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    blocks.append(row_text)

        full_text = "\n\n".join(blocks)
        pages_by_number = {1: full_text} if full_text else {}
        return self._build_response(path.name, pages_by_number)

    def _parse_with_docling(self, path: Path) -> dict:
        """Full Docling fallback for unsupported or damaged files."""
        pages_by_number = self._extract_docling_pages(path)
        return self._build_response(path.name, pages_by_number)

    def parse_document(self, file_path: str) -> dict:
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        start_time = time.perf_counter()
        suffix = path.suffix.lower()

        if suffix == ".pdf":
            try:
                result = self._parse_pdf(path)
                logger.info(
                    "Parsed PDF %s (%d pages) in %.3f seconds",
                    path.name,
                    result["total_pages_extracted"],
                    time.perf_counter() - start_time,
                )
                return result
            except Exception:
                logger.exception("Fast PDF parsing failed. Using Docling fallback.")

        elif suffix == ".docx":
            try:
                result = self._parse_docx_fast(path)
                logger.info(
                    "Parsed DOCX %s in %.3f seconds",
                    path.name,
                    time.perf_counter() - start_time,
                )
                return result
            except Exception:
                logger.exception("Fast DOCX parsing failed. Using Docling fallback.")

        docling_start = time.perf_counter()
        result = self._parse_with_docling(path)
        logger.info(
            "Docling parsing: %.2f seconds | Total parsing: %.2f seconds",
            time.perf_counter() - docling_start,
            time.perf_counter() - start_time,
        )
        return result