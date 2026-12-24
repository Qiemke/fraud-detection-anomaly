import os
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash

SECRET = os.environ["JWT_SECRET"]
ALGORITHM = "HS256"
USERNAME = "admin"
pwd = PasswordHash.recommended()
password_hash = pwd.hash(os.environ["API_PASSWORD"])
oauth2 = OAuth2PasswordBearer(tokenUrl="login")


def login(username: str, password: str) -> str:
    if username != USERNAME or not pwd.verify(password, password_hash):
        raise HTTPException(401, "Неверный логин или пароль")
    exp = datetime.now(UTC) + timedelta(minutes=30)
    return jwt.encode({"sub": username, "exp": exp}, SECRET, algorithm=ALGORITHM)


def current_user(token: Annotated[str, Depends(oauth2)]) -> str:
    try:
        payload = jwt.decode(
            token,
            SECRET,
            algorithms=[ALGORITHM],
            subject=USERNAME,
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            401, "Недействительный токен", headers={"WWW-Authenticate": "Bearer"}
        ) from exc
    return str(payload["sub"])
