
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

    parties: ExtractedField = Field(
        description="Names of the contracting parties."
    )

    agreement_date: ExtractedField = Field(
        description="Date the agreement was signed or made."
    )

    effective_date: ExtractedField = Field(
        description=(
            "Extract the effective or commencement date. "
            "It may be a calendar date, an immediate effective date, "
            "or an event-based condition such as delivery of goods."
        )
    )

    expiration_date: ExtractedField = Field(
        description=(
            "Extract the agreement's natural expiration date or term. "
            "It may be a calendar date or a contractual duration "
            "such as ten years from a specified event. "
            "Do not confuse expiration with early termination."
        )
    )

    governing_law: ExtractedField = Field(
        description="Jurisdiction whose laws govern the agreement."
    )
    
