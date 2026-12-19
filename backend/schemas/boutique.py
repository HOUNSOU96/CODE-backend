from decimal import Decimal
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional


class RechargeRequestSchema(BaseModel):
    requested_amount: Decimal = Field(
        gt=0,
        max_digits=18,
        decimal_places=2
    )
    payment_method: Optional[str] = Field(default=None, max_length=80)
    payment_reference: Optional[str] = Field(default=None, max_length=150)
    notes: Optional[str] = None


class RechargeApprovalSchema(BaseModel):
    approved_amount: Decimal = Field(
        gt=0,
        max_digits=18,
        decimal_places=2
    )
    notes: Optional[str] = None


class RejectionSchema(BaseModel):
    reason: Optional[str] = None


class WalletResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    balance: Decimal
    currency: str
    status: str


class WalletPinSetupSchema(BaseModel):
    pin: str = Field(pattern=r"^\d{6,8}$")
    confirmation: str = Field(pattern=r"^\d{6,8}$")


class WalletPinConsultSchema(BaseModel):
    pin: str = Field(pattern=r"^\d{6,8}$")
