from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Prediction


async def save_prediction(
    db: AsyncSession, *, amount: float, product: str, fraud_probability: float
) -> Prediction:
    prediction = Prediction(amount=amount, product=product, fraud_probability=fraud_probability)
    db.add(prediction)
    await db.commit()
    return prediction


async def get_predictions(db: AsyncSession) -> Sequence[Prediction]:
    predictions = await db.scalars(select(Prediction).order_by(Prediction.id.desc()))
    return predictions.all()


async def get_prediction(db: AsyncSession, prediction_id: int) -> Prediction | None:
    return await db.get(Prediction, prediction_id)
