
from typing import Optional
from pydantic import BaseModel, Field


class ExtractedField(BaseModel):
    value: Optional[str] = Field(
        default=None,
        description="Extracted value. Null if not found."
    )

    evidence: Optional[str] = Field(
        default=None,
        description="Exact supporting text copied from the contract."
    )

    page_number: Optional[int] = Field(
        default=None,
        description="Original PDF page number where evidence appears."
    )


class ContractExtraction(BaseModel):

    parties: list[ExtractedField] = Field(
        default_factory=list,
        description=(
            "Contracting parties identified in this text. "
            "Return an empty list if none are present."
        ),
    )

    agreement_date: list[ExtractedField] = Field(
        default_factory=list,
        description=(
            "Date the agreement was entered into, signed, or executed. "
            "Return an empty list if not present."
        ),
    )

    effective_date: list[ExtractedField] = Field(
        default_factory=list,
        description=(
            "Effective or commencement dates/clauses (calendar date, "
            "immediate effectiveness, or event-based start condition). "
            "Return an empty list if none are present."
        ),
    )

    expiration_date: list[ExtractedField] = Field(
        default_factory=list,
        description=(
            "Natural expiration dates, contractual durations/terms, "
            "unlimited/perpetual terms, or event-based end conditions "
            "(not early termination rights). Return an empty list if none are present."
        ),
    )

    governing_law: list[ExtractedField] = Field(
        default_factory=list,
        description=(
            "Jurisdiction whose laws govern or construe the agreement. "
            "Return an empty list if not present."
        ),
    )
    
