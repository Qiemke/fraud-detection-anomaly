import pandas as pd


def add_features(
    data: pd.DataFrame, edges: list[float], common_bands: dict[str, int]
) -> pd.DataFrame:
    bands = pd.cut(data["TransactionAmt"], edges, labels=False)
    extra: dict[str, pd.Series[bool] | pd.Series[str]] = {
        f"amount_{product}_{band}": data["ProductCD"].eq(product) & bands.eq(band)
        for product, common in common_bands.items()
        for band in range(len(edges) - 1)
        if band != common
    }

    email = data["P_emaildomain"].astype("string")
    for card in range(1, 7):
        for addr in range(1, 3):
            name = f"card{card}_addr{addr}"
            pair = (
                data[f"card{card}"]
                .astype("string")
                .str.cat(data[f"addr{addr}"].astype("string"), sep="|")
            )
            extra[name] = pair.fillna("__MISSING__")
            extra[f"{name}_email"] = pair.str.cat(email, sep="|").fillna("__MISSING__")

    return pd.concat([data, pd.DataFrame(extra)], axis=1)
