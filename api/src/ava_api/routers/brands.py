"""Brands: onboarding (POST starts ingestion), profile, competitors, personas, intents, pages."""

from __future__ import annotations

import uuid
from typing import Annotated

from ava_core.db import Brand, Competitor, IngestionJob, Intent, Page, Persona, PropositionProfile
from ava_core.funnel import CompetitorStatus, RunStatus
from ava_core.schemas.entities import (
    BrandCreate,
    BrandCreated,
    BrandRead,
    BrandUpdate,
    CompetitorCreate,
    CompetitorRead,
    CompetitorUpdate,
    IngestionCreate,
    IngestionJobRead,
    IntentCreate,
    IntentRead,
    PageRead,
    PersonaCreate,
    PersonaRead,
    ProfileRead,
)
from ava_core.urls import name_from_host, normalise_url, site_host, slugify
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ava_api.deps import BrandDep, CeleryClient, DbSession
from ava_api.enqueue import enqueue_ingestion

router = APIRouter(prefix="/brands", tags=["brands"])


def _unique_slug(session: DbSession, base: str) -> str:
    slug, n = base, 1
    while session.scalar(select(Brand.id).where(Brand.slug == slug)) is not None:
        n += 1
        slug = f"{base[:110]}-{n}"
    return slug


def _new_job(
    session: DbSession, brand: Brand, *, max_pages: int, suggest: bool, derived: bool
) -> IngestionJob:
    job = IngestionJob(
        brand_id=brand.id,
        status=RunStatus.QUEUED,
        root_url=brand.root_url or f"https://{brand.primary_domain}/",
        max_pages=max_pages,
        config={
            "market": {"country": brand.country, "language": brand.language}
            if (brand.country or brand.language)
            else None,
            "suggest_competitors": suggest,
            "name_was_derived": derived,
        },
    )
    session.add(job)
    session.flush()
    return job


@router.get("", response_model=list[BrandRead])
def list_brands(session: DbSession) -> list[Brand]:
    return list(session.scalars(select(Brand).order_by(Brand.name)))


@router.post("", response_model=BrandCreated, status_code=status.HTTP_201_CREATED)
def create_brand(body: BrandCreate, session: DbSession, celery: CeleryClient) -> BrandCreated:
    """Create a brand from its root URL (+ optional market) and start ingestion."""
    root = normalise_url(str(body.root_url))
    if root is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "root_url must be http(s)")
    host = site_host(root)
    brand = Brand(
        name=body.name or name_from_host(host),
        slug=body.slug or _unique_slug(session, slugify(host)),
        primary_domain=host,
        root_url=root,
        country=body.market.country if body.market else None,
        language=body.market.language if body.market else None,
        description=body.description,
        market_description=body.market_description,
        aliases=body.aliases,
    )
    session.add(brand)
    try:
        session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "slug already exists") from exc
    job = None
    if body.ingest:
        job = _new_job(
            session, brand, max_pages=body.max_pages, suggest=True, derived=body.name is None
        )
        enqueue_ingestion(session, celery, job)
    session.refresh(brand)
    return BrandCreated(
        brand=BrandRead.model_validate(brand),
        ingestion=IngestionJobRead.model_validate(job) if job else None,
    )


@router.get("/{brand_id}", response_model=BrandRead)
def get_brand(brand: BrandDep) -> Brand:
    return brand


@router.patch("/{brand_id}", response_model=BrandRead)
def update_brand(body: BrandUpdate, brand: BrandDep, session: DbSession) -> Brand:
    data = body.model_dump(exclude_unset=True, exclude={"market", "root_url"})
    for key, value in data.items():
        setattr(brand, key, value)
    if body.root_url is not None:
        root = normalise_url(str(body.root_url))
        if root is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "root_url must be http(s)")
        brand.root_url, brand.primary_domain = root, site_host(root)
    if "market" in body.model_fields_set:
        brand.country = body.market.country if body.market else None
        brand.language = body.market.language if body.market else None
    session.flush()
    return brand


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brand(brand: BrandDep, session: DbSession) -> None:
    session.delete(brand)


# --- ingestion & profile ------------------------------------------------------


@router.post(
    "/{brand_id}/ingestions",
    response_model=IngestionJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_ingestion(
    body: IngestionCreate, brand: BrandDep, session: DbSession, celery: CeleryClient
) -> IngestionJob:
    job = _new_job(
        session, brand, max_pages=body.max_pages, suggest=body.suggest_competitors, derived=False
    )
    enqueue_ingestion(session, celery, job)
    return job


@router.get("/{brand_id}/ingestions", response_model=list[IngestionJobRead])
def list_ingestions(brand: BrandDep, session: DbSession) -> list[IngestionJob]:
    return list(
        session.scalars(
            select(IngestionJob)
            .where(IngestionJob.brand_id == brand.id)
            .order_by(IngestionJob.created_at.desc())
        )
    )


@router.get("/{brand_id}/profile", response_model=ProfileRead)
def get_profile(brand: BrandDep, session: DbSession) -> PropositionProfile:
    """The current PropositionProfile. Every fact in `data` cites the page URL(s) it came from."""
    profile = session.scalar(
        select(PropositionProfile).where(
            PropositionProfile.brand_id == brand.id, PropositionProfile.is_current.is_(True)
        )
    )
    if profile is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "no profile yet — ingestion pending or failed"
        )
    return profile


# --- competitors ----------------------------------------------------------------


@router.get("/{brand_id}/competitors", response_model=list[CompetitorRead])
def list_competitors(
    brand: BrandDep,
    session: DbSession,
    status_: Annotated[CompetitorStatus | None, Query(alias="status")] = None,
) -> list[Competitor]:
    query = select(Competitor).where(Competitor.brand_id == brand.id)
    if status_ is not None:
        query = query.where(Competitor.status == status_.value)
    return list(session.scalars(query.order_by(Competitor.status, Competitor.name)))


@router.post(
    "/{brand_id}/competitors", response_model=CompetitorRead, status_code=status.HTTP_201_CREATED
)
def add_competitor(body: CompetitorCreate, brand: BrandDep, session: DbSession) -> Competitor:
    competitor = Competitor(
        brand_id=brand.id,
        status=CompetitorStatus.CONFIRMED.value,
        source="user",
        **body.model_dump(),
    )
    session.add(competitor)
    try:
        session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "competitor already exists") from exc
    session.refresh(competitor)
    return competitor


def _get_competitor(session: DbSession, brand: Brand, competitor_id: uuid.UUID) -> Competitor:
    competitor = session.get(Competitor, competitor_id)
    if competitor is None or competitor.brand_id != brand.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "competitor not found")
    return competitor


@router.patch("/{brand_id}/competitors/{competitor_id}", response_model=CompetitorRead)
def update_competitor(
    competitor_id: uuid.UUID, body: CompetitorUpdate, brand: BrandDep, session: DbSession
) -> Competitor:
    """Edit a competitor, or confirm/reject a suggestion via `status`."""
    competitor = _get_competitor(session, brand, competitor_id)
    for key, value in body.model_dump(exclude_unset=True, mode="json").items():
        setattr(competitor, key, value)
    try:
        session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "another competitor has that name") from exc
    return competitor


@router.delete("/{brand_id}/competitors/{competitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_competitor(competitor_id: uuid.UUID, brand: BrandDep, session: DbSession) -> None:
    session.delete(_get_competitor(session, brand, competitor_id))


# --- personas, intents, pages ---------------------------------------------------


@router.get("/{brand_id}/personas", response_model=list[PersonaRead])
def list_personas(brand: BrandDep) -> list[Persona]:
    return brand.personas


@router.post(
    "/{brand_id}/personas", response_model=PersonaRead, status_code=status.HTTP_201_CREATED
)
def add_persona(body: PersonaCreate, brand: BrandDep, session: DbSession) -> Persona:
    persona = Persona(brand_id=brand.id, **body.model_dump())
    session.add(persona)
    session.flush()
    return persona


@router.get("/{brand_id}/intents", response_model=list[IntentRead])
def list_intents(brand: BrandDep) -> list[Intent]:
    return brand.intents


@router.post("/{brand_id}/intents", response_model=IntentRead, status_code=status.HTTP_201_CREATED)
def add_intent(body: IntentCreate, brand: BrandDep, session: DbSession) -> Intent:
    intent = Intent(brand_id=brand.id, **body.model_dump(mode="json"))
    session.add(intent)
    session.flush()
    session.refresh(intent)
    return intent


@router.get("/{brand_id}/pages", response_model=list[PageRead])
def list_pages(brand: BrandDep, session: DbSession) -> list[Page]:
    return list(session.scalars(select(Page).where(Page.brand_id == brand.id).order_by(Page.url)))
