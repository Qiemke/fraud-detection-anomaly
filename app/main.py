from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app import auth, crud, ml
from app.db import engine, get_session, is_db_ready
from app.schemas import Error, Health, HistoryItem, Info, PredictionOut, Token, Transaction


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Fraud Detection API", lifespan=lifespan)


@app.get("/info", response_model=Info)
async def info():
    return Info(
        description=(
            "Сервис оценивает вероятность мошенничества для каждой транзакции "
            "и сохраняет историю прогнозов. Модель — логистическая регрессия "
            "с L2-регуляризацией, обученная на данных IEEE-CIS Fraud Detection."
        )
    )


@app.get("/health", response_model=Health, responses={503: {"model": Error}})
async def health(db: AsyncSession = Depends(get_session)):
    if not await is_db_ready(db):
        raise HTTPException(503, "База данных недоступна")
    return Health()


@app.post("/login", response_model=Token, responses={401: {"model": Error}})
def login(form: OAuth2PasswordRequestForm = Depends()):
    """Выдать JWT на 30 минут. В Swagger используйте кнопку Authorize."""
    return Token(access_token=auth.login(form.username, form.password))


@app.post("/forward", response_model=PredictionOut)
async def forward(transaction: Transaction, db: AsyncSession = Depends(get_session)):
    """Оценить вероятность фрода и сохранить результат в истории."""
    row = transaction.model_dump(exclude_none=True)
    probability = await run_in_threadpool(ml.predict, row)
    return await crud.save_prediction(
        db,
        amount=transaction.TransactionAmt,
        product=transaction.ProductCD,
        fraud_probability=probability,
    )


@app.get("/history", response_model=list[HistoryItem], responses={401: {"model": Error}})
async def history(
    product: str | None = Query(None, description="ProductCD"),
    limit: int = Query(10, gt=0, le=2**31 - 1, description="Размер страницы"),
    offset: int = Query(0, ge=0, le=2**31 - 1, description="Оффсет"),
    user: str = Depends(auth.current_user),
    db: AsyncSession = Depends(get_session),
):
    """История предсказаний по убыванию id. Фильтр применяется до пагинации."""
    return await crud.get_predictions(db, product=product, limit=limit, offset=offset)


@app.delete("/history", status_code=204, responses={401: {"model": Error}})
async def delete_history(
    user: str = Depends(auth.current_user),
    db: AsyncSession = Depends(get_session),
) -> None:
    """Удалить всю историю предсказаний."""
    await crud.delete_predictions(db)


@app.get(
    "/history/{prediction_id}",
    response_model=HistoryItem,
    responses={401: {"model": Error}, 404: {"model": Error}},
)
async def history_item(
    prediction_id: int,
    user: str = Depends(auth.current_user),
    db: AsyncSession = Depends(get_session),
):
    """Получить предсказание по идентификатору из ответа /forward."""
    prediction = await crud.get_prediction(db, prediction_id)
    if prediction is None:
        raise HTTPException(404, "Предсказание не найдено")
    return prediction
