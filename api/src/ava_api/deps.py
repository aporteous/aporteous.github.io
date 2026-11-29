"""FastAPI dependencies."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from ava_core.db import Brand, get_session
from ava_core.settings import get_settings
from celery import Celery
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session


def db_session() -> Iterator[Session]:
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


DbSession = Annotated[Session, Depends(db_session)]


@lru_cache(maxsize=1)
def celery_client() -> Celery:
    settings = get_settings()
    return Celery("ava-api", broker=settings.broker_url, backend=settings.result_backend)


CeleryClient = Annotated[Celery, Depends(celery_client)]


def get_brand_or_404(brand_id: uuid.UUID, session: DbSession) -> Brand:
    brand = session.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "brand not found")
    return brand


BrandDep = Annotated[Brand, Depends(get_brand_or_404)]
