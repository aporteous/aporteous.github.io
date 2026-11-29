"""Brand CRUD plus nested competitors, personas, intents, pages and proposition profiles."""

from __future__ import annotations

from ava_core.db import Brand, Competitor, Intent, Page, Persona, PropositionProfile
from ava_core.schemas.entities import (
    BrandCreate,
    BrandRead,
    BrandUpdate,
    CompetitorCreate,
    CompetitorRead,
    IntentCreate,
    IntentRead,
    PageRead,
    PersonaCreate,
    PersonaRead,
    PropositionProfileRead,
)
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ava_api.deps import BrandDep, DbSession

router = APIRouter(prefix="/brands", tags=["brands"])


@router.get("", response_model=list[BrandRead])
def list_brands(session: DbSession) -> list[Brand]:
    return list(session.scalars(select(Brand).order_by(Brand.name)))


@router.post("", response_model=BrandRead, status_code=status.HTTP_201_CREATED)
def create_brand(body: BrandCreate, session: DbSession) -> Brand:
    brand = Brand(**body.model_dump())
    session.add(brand)
    try:
        session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "slug already exists") from exc
    session.refresh(brand)
    return brand


@router.get("/{brand_id}", response_model=BrandRead)
def get_brand(brand: BrandDep) -> Brand:
    return brand


@router.patch("/{brand_id}", response_model=BrandRead)
def update_brand(body: BrandUpdate, brand: BrandDep, session: DbSession) -> Brand:
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(brand, key, value)
    session.flush()
    return brand


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_brand(brand: BrandDep, session: DbSession) -> None:
    session.delete(brand)


# --- nested resources ---------------------------------------------------------


@router.get("/{brand_id}/competitors", response_model=list[CompetitorRead])
def list_competitors(brand: BrandDep) -> list[Competitor]:
    return brand.competitors


@router.post(
    "/{brand_id}/competitors", response_model=CompetitorRead, status_code=status.HTTP_201_CREATED
)
def add_competitor(body: CompetitorCreate, brand: BrandDep, session: DbSession) -> Competitor:
    competitor = Competitor(brand_id=brand.id, **body.model_dump())
    session.add(competitor)
    session.flush()
    return competitor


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


@router.get("/{brand_id}/proposition", response_model=PropositionProfileRead)
def current_proposition(brand: BrandDep, session: DbSession) -> PropositionProfile:
    profile = session.scalar(
        select(PropositionProfile).where(
            PropositionProfile.brand_id == brand.id, PropositionProfile.is_current.is_(True)
        )
    )
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no proposition profile yet — run Build")
    return profile
