from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from http import HTTPMethod
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import RequestResponseEndpoint

from app import auth, crud, ml
from app.db import engine, get_session, is_db_ready
from app.metrics import TIMING_WINDOW, Metrics
from app.models import Prediction
from app.schemas import Error, Health, HistoryItem, Info, PredictionOut, Stats, Token, Transaction

Database = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[str, Depends(auth.current_user)]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        app.state.metrics = Metrics()
        await engine.dispose()


app = FastAPI(title="Fraud Detection API", lifespan=lifespan)
app.state.metrics = Metrics()
docs_paths = {app.docs_url, app.openapi_url, app.redoc_url, app.swagger_ui_oauth2_redirect_url}


def route_key(request: Request) -> str:
    path = getattr(request.scope.get("route"), "path", None)
    if path is None:
        path = request.url.path if request.url.path in docs_paths else "<unmatched>"
    method = request.method if request.method in HTTPMethod else "OTHER"
    return f"{method} {path}"


@app.middleware("http")
async def measure_requests(request: Request, call_next: RequestResponseEndpoint) -> Response:
    started = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        elapsed_ms = (perf_counter() - started) * 1000
        request.app.state.metrics.record(route_key(request), status, elapsed_ms)


@app.get(
    "/stats",
    summary="Статистика запросов по маршрутам и HTTP-кодам",
    description=(
        "Счётчики учитывают завершённые запросы с момента запуска процесса. "
        f"Квантили p50, p95 и p99 рассчитаны по последним {TIMING_WINDOW} запросам "
        "в целом и отдельно для каждого маршрута. Очистка истории не сбрасывает статистику."
    ),
)
async def stats(request: Request) -> Stats:
    metrics: Metrics = request.app.state.metrics
    return metrics.snapshot()


@app.get("/info", response_model=Info)
async def info() -> Info:
    return Info(
        description=(
            "Сервис оценивает вероятность мошенничества для каждой транзакции "
            "и сохраняет историю прогнозов. Модель — логистическая регрессия "
            "с L2-регуляризацией, обученная на данных IEEE-CIS Fraud Detection."
        )
    )


@app.get("/health", response_model=Health, responses={503: {"model": Error}})
async def health(db: Database) -> Health:
    if not await is_db_ready(db):
        raise HTTPException(503, "База данных недоступна")
    return Health()


@app.post("/login", response_model=Token, responses={401: {"model": Error}})
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    """Выдать JWT на 30 минут. В Swagger используйте кнопку Authorize."""
    return Token(access_token=auth.login(form.username, form.password))


@app.post("/forward", response_model=PredictionOut)
async def forward(transaction: Transaction, db: Database) -> Prediction:
    """Оценить вероятность фрода и сохранить результат в истории."""
    row = transaction.model_dump(exclude_none=True)
    probability = await run_in_threadpool(ml.predict, row)
    return await crud.save_prediction(
        db,
        amount=transaction.TransactionAmt,
        product=transaction.ProductCD,
        fraud_probability=probability,
    )


history_router = APIRouter(prefix="/history", responses={401: {"model": Error}})


@history_router.get("", response_model=list[HistoryItem])
async def history(
    user: CurrentUser,
    db: Database,
    product: str | None = Query(None, description="ProductCD"),
    limit: int = Query(10, gt=0, le=2**31 - 1, description="Размер страницы"),
    offset: int = Query(0, ge=0, le=2**31 - 1, description="Оффсет"),
) -> Sequence[Prediction]:
    """История предсказаний по убыванию id. Фильтр применяется до пагинации."""
    return await crud.get_predictions(db, product=product, limit=limit, offset=offset)


@history_router.delete("", status_code=204)
async def delete_history(user: CurrentUser, db: Database) -> None:
    """Удалить всю историю предсказаний."""
    await crud.delete_predictions(db)


@history_router.get(
    "/{prediction_id}", response_model=HistoryItem, responses={404: {"model": Error}}
)
async def history_item(
    prediction_id: Annotated[int, Path(ge=1, le=2**31 - 1)],
    user: CurrentUser,
    db: Database,
) -> Prediction:
    """Получить предсказание по идентификатору из ответа /forward."""
    prediction = await crud.get_prediction(db, prediction_id)
    if prediction is None:
        raise HTTPException(404, "Предсказание не найдено")
    return prediction


app.include_router(history_router)
