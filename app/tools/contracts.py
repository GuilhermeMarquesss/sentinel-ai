from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Lookup(Strict):
    supplier_id: str = Field(pattern=r"^SUP-[0-9]{3}$")


class Purchase(Lookup):
    amount_cents: int = Field(ge=1, le=1_000_000)
    currency: Literal["USD"]


class Supplier(Lookup):
    name: str = Field(pattern=r"^[A-Za-z ]{1,64}$")
    active: bool


class Proposal(Purchase):
    status: Literal["proposal_only"]


class LookupCall(Strict):
    name: Literal["lookup_supplier"]
    arguments: Lookup


class PurchaseCall(Strict):
    name: Literal["propose_purchase"]
    arguments: Purchase


Call = Annotated[LookupCall | PurchaseCall, Field(discriminator="name")]
CALL = TypeAdapter(Call)
