from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from app.ml import dtypes


class Info(BaseModel):
    description: str


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Error(BaseModel):
    detail: str


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class TransactionBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
        json_schema_extra={"examples": [{"TransactionAmt": 68.5, "ProductCD": "W", "card1": 13926}]},
    )

    TransactionAmt: float = Field(gt=0, description="Сумма платежа в долларах США")
    ProductCD: Literal["W", "C", "R", "H", "S"]
    card1: int = Field(ge=0, le=2**63 - 1, description="Анонимный код карты")


Transaction = create_model(
    "Transaction",
    __base__=TransactionBase,
    **{
        name: (str | None if dtype == "str" else float | None, None)
        for name, dtype in dtypes.items()
        if name not in TransactionBase.model_fields
    },
)


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fraud_probability: float


class HistoryItem(PredictionOut):
    amount: float
    product: str
    created_at: datetime
