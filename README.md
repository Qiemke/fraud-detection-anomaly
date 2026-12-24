# 🛡️ Обнаружение аномалий и фрод-детекция в транзакциях

[![Python](https://img.shields.io/badge/Python-3.13-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Poetry](https://img.shields.io/badge/Poetry-managed-60A5FA?logo=poetry&logoColor=white)](https://python-poetry.org/)
[![DVC](https://img.shields.io/badge/DVC-data%20versioning-945DD6?logo=dvc&logoColor=white)](https://dvc.org/)
[![MLflow](https://img.shields.io/badge/MLflow-tracking-0194E2?logo=mlflow&logoColor=white)](https://mlflow.org/)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![flake8](https://img.shields.io/badge/lint-flake8-yellow.svg)](https://flake8.pycqa.org/)

> **Проект №133 (команда №101)** — Обнаружение аномалий / фрод-детекция в рамках курса программы Искусственный интеллект НИУ ВШЭ.
> Построение модели обнаружения аномальных и мошеннических транзакций в потоке данных.

---

## 📋 О проекте

**Проблема:** Часть транзакций являются мошенническими. Их пропуск ведет к прямым финансовым потерям, а ложные срабатывания раздражают добросовестных клиентов и снижают лояльность.

**Цель:** Разработать и протестировать модель машинного обучения для выявления аномалий и фрода в режиме реального времени (online).

**Тип задачи:** Anomaly Detection, крайне несбалансированная классификация.

**Уровень сложности:** BASE / MIDDLE

### 📊 Данные
В работе используются открытые датасеты:
*   [IEEE-CIS Fraud Detection (Kaggle)](https://www.kaggle.com/c/ieee-fraud-detection)

### 🎯 Метрики качества
*   **PR-AUC** — приоритетная метрика при сильном дисбалансе классов.
*   **Recall** при фиксированном уровне **Precision**.

---

## 🚀 Запуск FastAPI

Скачайте проект вместе с файлом весов [model.joblib](model.joblib). Понадобятся Docker Compose и OpenSSL. Выполняйте команды из корня проекта. При первом запуске они создадут `.env` с переменными из [.env.example](.env.example).

```bash
if [ ! -e .env ]; then
  (
    umask 077
    echo "JWT_SECRET=$(openssl rand -hex 32)" > .env
    echo "API_PASSWORD=$(openssl rand -hex 16)" >> .env
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" >> .env
  )
fi
docker compose up -d --build --wait
```

Откройте Swagger UI по адресу <http://127.0.0.1:8000/docs>. Для просмотра истории нажмите **Authorize** и введите логин `admin` и пароль из переменной `API_PASSWORD` в `.env`.

**Пример запроса**

```bash
curl -sS http://127.0.0.1:8000/forward \
  -H 'Content-Type: application/json' \
  -d '{"TransactionAmt":68.5,"ProductCD":"W","card1":13926}'
```

**Ожидаемый ответ на первый запрос к пустой базе (`200 OK`)**

```json
{"id":1,"fraud_probability":0.08055641277080704}
```

### Как работает `POST /forward`

1. FastAPI проверяет JSON по схеме `Transaction` из `schemas.py` и передаёт обработчику в `main.py` сессию БД через `Depends(get_session)` из `db.py`.
2. Функция `predict` из `ml.py` передаёт признаки обученной модели и возвращает вероятность фрода.
3. Функция `save_prediction` из `crud.py` сохраняет результат в PostgreSQL через ORM-модель `Prediction` из `models.py`.
4. По схеме `PredictionOut` FastAPI возвращает клиенту только `id` и `fraud_probability`.

### История предсказаний

`GET /history` проверяет авторизацию и по умолчанию возвращает 10 последних прогнозов по убыванию `id`.

Параметр `product` фильтрует записи по `ProductCD`. Затем `offset` пропускает указанное число совпадений (по умолчанию 0), а `limit` задаёт размер страницы. Эти запросы вернут первые две страницы для продукта `W`.

```http
GET /history?product=W&limit=2&offset=0
GET /history?product=W&limit=2&offset=2
```

Если совпадений нет, сервис возвращает `[]`. При `limit <= 0` или `offset < 0` возвращается `422`.

`DELETE /history` удаляет всю историю предсказаний и возвращает `204 No Content`. Без действительного JWT сервис вернёт `401`, а записи сохранятся.

### Миграции БД (Alembic)

Перед запуском FastAPI контейнер выполняет `alembic upgrade head`. На пустой базе [миграция 001](migrations/versions/001_create_predictions.py) создаёт таблицу `predictions`. Начальные данные не требуются. История пополняется при каждом успешном `POST /forward`.

Чтобы вручную применить миграции из работающего контейнера, выполните `docker compose exec api alembic upgrade head`.

**Как добавить новую миграцию**

Для каждого изменения схемы создавайте отдельный файл в [migrations/versions/](migrations/versions/). В `revision` укажите новый идентификатор, в `down_revision` — идентификатор предыдущей миграции.

Например, чтобы хранить время ответа, добавьте поле `response_time_ms: Mapped[float | None]` в класс `Prediction` в [app/models.py](app/models.py).

Создайте файл `migrations/versions/002_add_response_time.py` вручную или сгенерируйте шаблон командой `alembic revision --rev-id 002 -m "add response time"`, если Alembic установлен локально. В `upgrade()` опишите добавление столбца, в `downgrade()` — его удаление.

```python
import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"


def upgrade() -> None:
    op.add_column("predictions", sa.Column("response_time_ms", sa.Double(), nullable=True))


def downgrade() -> None:
    op.drop_column("predictions", "response_time_ms")
```

Пересоберите образ, чтобы новый скрипт попал в контейнер. При запуске Alembic применит миграцию. Проверьте текущую версию и соответствие схемы БД моделям.

```bash
docker compose up -d --build --wait
docker compose exec api alembic current
docker compose exec api alembic check
```

В этом примере `current` покажет `002 (head)`, а `check` подтвердит, что схема совпадает с моделями.

### Тесты API

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```

---

## 👥 Команда проекта

| Роль | Участник | Telegram | GitHub |
| :--- | :--- | :--- | :--- |
| **Куратор** | Архипов Максим  | [@pirici_pip](https://t.me/pirici_pip) | |
| **Участник 1** | Кадыков Вадим | [@Junialay](https://t.me/Junialay) | [@Qiemke](https://github.com/Qiemke) |
| **Участник 2** | Титов Артём | [@artem_titoff](https://t.me/artem_titoff) | [@Artyom321](https://github.com/Artyom321) |
| **Участник 3** | Боханов Данила | [@Dansdfsdh](https://t.me/Dansdfsdh) | [@danilabokhanov](https://github.com/danilabokhanov) |

---

## 🗺 План работы

- [ ] **Этап 1: EDA и анализ данных**
  - Изучение дисбаланса классов.
  - Анализ типов аномалий в транзакциях.
- [ ] **Этап 2: Unsupervised Baseline**
  - Построение базовой модели (Isolation Forest, One-Class SVM, LOF).
- [ ] **Этап 3: Supervised модель**
  - Обучение модели с балансировкой классов (XGBoost / CatBoost).
  - Подбор гиперпараметров.
- [ ] **Этап 4: Настройка порога и анализ ошибок**
  - Подбор порога под целевой Precision/Recall.
  - Анализ ложных срабатываний (False Positives).
- [ ] **Этап 5: Поднятие сервиса**
  - Делаем сервис с потоковой обработкой данных.
- [ ] **Этап 6: Тестирование и мониторинг**
  - Интеграция модели в мониторинг (MLflow).
  - Тестирование устойчивости к дрейфу данных.

---

## 📈 Критерии приемки

*   Модель достигает целевого **Recall** при заданном уровне **Precision** (или **PR-AUC** выше baseline).
*   Протестирована на устойчивость к дисбалансу классов.
*   Описан процесс принятия решения (порог, объяснение флагов) для интеграции в процесс проверки.
