from pathlib import Path

import joblib
import pandas as pd

model, dtypes = joblib.load(Path(__file__).parent.parent / "model.joblib")


def predict(row: dict[str, str | int | float]) -> float:
    data = pd.DataFrame([row], columns=list(dtypes)).astype(dtypes)
    return float(model.predict_proba(data)[0, 1])
