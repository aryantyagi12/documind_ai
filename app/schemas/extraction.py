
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
        description="Date on which the agreement becomes effective."
    )

    expiration_date: ExtractedField = Field(
        description="Date on which the agreement expires."
    )

    governing_law: ExtractedField = Field(
        description="Jurisdiction whose laws govern the agreement."
    )
