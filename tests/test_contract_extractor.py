import unittest
from unittest.mock import MagicMock

from app.schemas.extraction import ContractExtraction, ExtractedField
from app.services.contract_extractor import ContractExtractor


class TestContractExtractorReliability(unittest.TestCase):

    def setUp(self):
        self.extractor = ContractExtractor(max_workers=2)

    def test_resilient_evidence_handles_quotes_hyphens_and_pdf_glitches(self):
        source = (
            "between Chase Bank USA, N.A. (?Chase?) and you as an “Affiliate”\n"
            "under this agree-\nment."
        )
        self.assertTrue(
            self.extractor.validate_evidence(
                'between Chase Bank USA, N.A. ("Chase") and you as an "Affiliate" under this agreement.',
                source,
            )
        )

    def test_filters_placeholder_values_and_dedups_dates_and_laws(self):
        chunk1 = {
            "chunk_number": 1,
            "page_number": 1,
            "page_numbers": [1, 2],
            "page_texts": [
                (1, "Agreement made on June 1st, 2020 between Alpha Corp and Beta LLC."),
                (2, "Effective Date starts June 1st 2020. Governed by State of Illinois."),
            ],
            "text": (
                "Agreement made on June 1st, 2020 between Alpha Corp and Beta LLC.\n\n"
                "Effective Date starts June 1st 2020. Governed by State of Illinois."
            ),
        }
        chunk2 = {
            "chunk_number": 2,
            "page_number": 3,
            "page_numbers": [3],
            "page_texts": [
                (3, "Signed by Beta LLC and Alpha Corp. Laws of Illinois apply."),
            ],
            "text": "Signed by Beta LLC and Alpha Corp. Laws of Illinois apply.",
        }

        res1 = ContractExtraction(
            parties=[
                ExtractedField(
                    value="Alpha Corp and Beta LLC",
                    evidence="between Alpha Corp and Beta LLC",
                )
            ],
            effective_date=[
                ExtractedField(
                    value="Effective Date",
                    evidence="Effective Date starts June 1st 2020",
                ),
                ExtractedField(
                    value="June 1st, 2020",
                    evidence="Agreement made on June 1st, 2020",
                ),
            ],
            governing_law=[
                ExtractedField(
                    value="State of Illinois",
                    evidence="Governed by State of Illinois",
                )
            ],
        )
        res2 = ContractExtraction(
            parties=[
                ExtractedField(
                    value="Beta LLC and Alpha Corp",
                    evidence="Signed by Beta LLC and Alpha Corp",
                )
            ],
            effective_date=[
                ExtractedField(
                    value="June 1st 2020",
                    evidence="Effective Date starts June 1st 2020",
                )
            ],
            governing_law=[
                ExtractedField(
                    value="Illinois",
                    evidence="Laws of Illinois apply",
                )
            ],
        )

        self.extractor.gemini = MagicMock()
        self.extractor.gemini.extract_from_chunk.side_effect = [res1, res2]

        output = self.extractor.extract_all_chunks([chunk1, chunk2])
        fields = output["fields"]

        self.assertEqual(fields["parties"]["status"], "extracted")
        self.assertEqual(fields["effective_date"]["status"], "extracted")
        self.assertEqual(fields["effective_date"]["result"]["value"], "June 1st, 2020")
        self.assertEqual(fields["governing_law"]["status"], "extracted")
        self.assertEqual(fields["governing_law"]["result"]["page_number"], 2)

    def test_prunes_short_later_page_party_mentions_and_keeps_multi_items(self):
        chunk1 = {
            "chunk_number": 1,
            "page_number": 1,
            "page_numbers": [1],
            "page_texts": [
                (1, "Between Array BioPharma Inc. and Ono Pharmaceutical Co., Ltd. Term is 5 years and ends upon license expiry.")
            ],
            "text": "Between Array BioPharma Inc. and Ono Pharmaceutical Co., Ltd. Term is 5 years and ends upon license expiry.",
        }
        chunk2 = {
            "chunk_number": 2,
            "page_number": 13,
            "page_numbers": [13],
            "page_texts": [(13, "Neither Array or Ono shall assign rights.")],
            "text": "Neither Array or Ono shall assign rights.",
        }

        res1 = ContractExtraction(
            parties=[
                ExtractedField(
                    value="Array BioPharma Inc. and Ono Pharmaceutical Co., Ltd.",
                    evidence="Between Array BioPharma Inc. and Ono Pharmaceutical Co., Ltd.",
                )
            ],
            expiration_date=[
                ExtractedField(value="5 years", evidence="Term is 5 years"),
                ExtractedField(
                    value="upon license expiry",
                    evidence="ends upon license expiry",
                ),
            ],
        )
        res2 = ContractExtraction(
            parties=[
                ExtractedField(
                    value="Array or Ono",
                    evidence="Neither Array or Ono shall assign rights.",
                )
            ]
        )

        self.extractor.gemini = MagicMock()
        self.extractor.gemini.extract_from_chunk.side_effect = [res1, res2]

        output = self.extractor.extract_all_chunks([chunk1, chunk2])
        fields = output["fields"]

        self.assertEqual(fields["parties"]["status"], "extracted")
        self.assertEqual(
            fields["parties"]["result"]["value"],
            "Array BioPharma Inc. and Ono Pharmaceutical Co., Ltd.",
        )
        self.assertEqual(fields["expiration_date"]["status"], "needs_review")
        self.assertEqual(len(fields["expiration_date"]["candidates"]), 2)


if __name__ == "__main__":
    unittest.main()
