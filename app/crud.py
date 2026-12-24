from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Prediction


async def save_prediction(
    db: AsyncSession, *, amount: float, product: str, fraud_probability: float
) -> Prediction:
    prediction = Prediction(amount=amount, product=product, fraud_probability=fraud_probability)
    db.add(prediction)
    await db.commit()
    return prediction


async def get_predictions(
    db: AsyncSession, *, product: str | None, limit: int, offset: int
) -> Sequence[Prediction]:
    query = select(Prediction)
    if product is not None:
        query = query.where(Prediction.product == product)
    query = query.order_by(Prediction.id.desc()).limit(limit).offset(offset)
    predictions = await db.scalars(query)
    return predictions.all()


async def get_prediction(db: AsyncSession, prediction_id: int) -> Prediction | None:
    return await db.get(Prediction, prediction_id)


async def delete_predictions(db: AsyncSession) -> None:
    await db.execute(delete(Prediction))
    await db.commit()
