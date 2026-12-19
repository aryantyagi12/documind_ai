
import time
from google.genai import types

from app.core.config import client, GEMINI_MODEL
from app.schemas.extraction import ContractExtraction


class GeminiExtractor:

    def __init__(self):
        self.client = client
        self.model = GEMINI_MODEL
        self.last_request_time = 0

    def wait_for_rate_limit(self):
        """
        Keep requests approximately 5.2 seconds apart.
        This targets fewer than 15 requests per minute.
        """

        elapsed = time.monotonic() - self.last_request_time
        wait_time = 5.2 - elapsed

        if wait_time > 0:
            time.sleep(wait_time)

    def extract_from_chunk(self, chunk: dict) -> ContractExtraction:

        page_number = chunk["page_number"]
        text = chunk["text"]

        prompt = f"""
You are an expert commercial contract information extraction system.

Extract these five fields:
1. parties
2. agreement_date
3. effective_date
4. expiration_date
5. governing_law

IMPORTANT DATE EXTRACTION RULES:

Do not restrict date extraction to calendar dates.

1. EFFECTIVE DATE:
   - Extract explicit effective dates.
   - Extract commencement dates defined through events.
   - Examples: delivery of goods, completion of installation,
     receipt of payment, or signing of the agreement.
   - Extract clauses stating that the agreement becomes
     effective immediately.
   - If the agreement has multiple relevant clauses,
     return each as a separate candidate.
   - Do not assume the signing date is the effective date.

2. 
EXPIRATION DATE EXTRACTION RULES:

1. Extract fixed calendar expiration dates when explicitly mentioned.

2. Extract contractual duration clauses, such as:
   - A term of five years.
   - A term of ten years.
   - A term beginning on a specified event and lasting for a defined period.

3. Extract unlimited or indefinite duration:
   - Unlimited period of time.
   - Perpetual duration.
   - Continues indefinitely.

4. Extract event-based expiration conditions:
   - Expiration of another agreement.
   - Expiration of a license or operating term.
   - Completion of a specified event.

5. Extract termination-related end conditions when they define
   when the contractual term ends.

6. Do not confuse termination rights with the natural expiration
   of a contract. Extract termination conditions separately only
   when they describe the end of the contractual term.

7. Do not calculate a calendar expiration date unless the source
   explicitly provides enough information and the task permits
   calculation.

8. If the contract has multiple distinct expiration mechanisms,
   extract each as a separate candidate.

9. Preserve the exact supporting evidence from the document.

10. Never invent an expiration date. If no relevant information
    exists, return null.

3. TERMINATION VS EXPIRATION:
   - Do not confuse early termination rights with natural
     expiration of the agreement.
   - A termination clause is not automatically an
     expiration date.

4. EVIDENCE:
   - Evidence must be copied exactly from the source text.
   - Never invent dates, events, or durations.
   - If a relevant clause is found but its calendar date
     is unknown, still extract the contractual condition.
   - Return null only when no relevant information is found.



RULES:

1. Use only the provided contract text.
2. Never invent information.
3. Return null when a field is not explicitly supported.
4. Evidence must be copied exactly from the source text.
5. Use the supplied PDF page number.
6. Agreement date means the date the agreement was
   entered into, signed, or executed.
7. Do NOT treat "Last Updated", "Last Revised",
   or amendment dates as the original agreement date.
8. Do not confuse agreement date and effective date.
9. Do not assume an expiration date from a termination clause.
10. Identify parties primarily from the introductory paragraph,
    agreement opening statement, or explicitly labelled
    parties section.

11. Do not extract parties merely because their names appear
    in termination, indemnification, payment, or other clauses.

12. Preserve the exact legal entity names appearing in the
    introductory party definition.

13. If one party is identified only as "you" or "Affiliate",
    preserve that generic description and do not invent
    its legal identity.

14. Do not return the same parties in different orders
    as separate candidates.
CURRENT PDF PAGE: {page_number}

CONTRACT TEXT:
{text}


"""

        for attempt in range(3):

            try:

                self.wait_for_rate_limit()

                request_start = time.perf_counter()

                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=ContractExtraction,
                        temperature=0
                    )
                )

                request_time = time.perf_counter() - request_start

                print(
                    f"Gemini API response time: {request_time:.2f} seconds "
                    f"| Page: {page_number}"
                )

                self.last_request_time = time.monotonic()

                if not response.text:
                    raise ValueError("Gemini returned an empty response")

                return ContractExtraction.model_validate_json(
                    response.text
                )

            
            except Exception as error:

                error_message = str(error).upper()

                is_retryable = (
                    "429" in error_message
                    or "RESOURCE_EXHAUSTED" in error_message
                    or "503" in error_message
                    or "UNAVAILABLE" in error_message
                )

                if is_retryable:

                    if attempt == 2:
                        raise

                    # Exponential backoff: 5, 10, 20 seconds
                    wait_time = 5 * (2 ** attempt)

                    print(
                        f"Temporary Gemini API error. "
                        f"Waiting {wait_time} seconds. "
                        f"Retry {attempt + 1}/2"
                    )

                    time.sleep(wait_time)
                    continue

                raise


        raise RuntimeError("Gemini extraction failed after retries")
