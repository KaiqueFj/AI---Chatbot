import re
import unicodedata
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


def normalize(text: str) -> str:
    return ''.join(
        char for char in unicodedata.normalize('NFD', text.lower())
        if unicodedata.category(char) != 'Mn'
    ).strip()


CatalogLabel = Annotated[str, Field(min_length=1, max_length=80)]
ServiceId = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_-]{0,39}$')]


class BookingTerms(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    price: int = Field(strict=True, ge=0, le=1_000_000)
    minutes: int = Field(strict=True, ge=1, le=1440)


class Service(BookingTerms):
    name: CatalogLabel
    aliases: tuple[CatalogLabel, ...] = Field(default=(), max_length=12)

    def terms(self) -> BookingTerms:
        return BookingTerms(price=self.price, minutes=self.minutes)


class Catalog(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    services: dict[ServiceId, Service] = Field(min_length=1, max_length=30)
    professionals: tuple[CatalogLabel, ...] = Field(min_length=1, max_length=30)

    @model_validator(mode='after')
    def validate_labels(self) -> Self:
        identifiers: dict[str, str] = {}
        for service_id, service in self.services.items():
            for label in (service.name, *service.aliases):
                key = self.label_key(label)
                if identifiers.setdefault(key, service_id) != service_id:
                    raise ValueError('service names and aliases must identify a single service')
        if len({self.label_key(name) for name in self.professionals}) != len(self.professionals):
            raise ValueError('professional names must be unique')
        return self

    @staticmethod
    def label_key(label: str) -> str:
        if label != label.strip() or not label.isprintable() or not any(c.isalpha() for c in label):
            raise ValueError('catalog labels must contain letters and have no surrounding whitespace')
        return normalize(label)

    def explicit_service(self, message: str) -> str | None:
        matches = [
            (len(phrase), service_id)
            for service_id, service in self.services.items()
            for phrase in map(normalize, (service.name, *service.aliases))
            if re.search(rf'(?<!\w){re.escape(phrase)}(?!\w)', message)
        ]
        if not matches:
            return None
        longest = max(length for length, _ in matches)
        candidates = {service_id for length, service_id in matches if length == longest}
        return candidates.pop() if len(candidates) == 1 else None

    def professional(self, name: str) -> str | None:
        key = normalize(name)
        return next((candidate for candidate in self.professionals if normalize(candidate) == key), None)

    def service_name(self, service_id: str) -> str:
        service = self.services.get(service_id) or DEFAULT_CATALOG.services.get(service_id)
        return service.name if service else service_id


DEFAULT_CATALOG = Catalog(
    services={
        'corte': Service(name='Corte de cabelo', price=45, minutes=30),
        'barba': Service(name='Barba', price=35, minutes=30),
        'combo': Service(name='Cabelo e barba', price=70, minutes=60),
    },
    professionals=('Lucas', 'Pedro'),
)


def load_catalog(path: str | None) -> Catalog:
    if not path:
        return DEFAULT_CATALOG
    try:
        contents = Path(path).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as exc:
        raise ValueError('Could not read BUSINESS_CATALOG_PATH as UTF-8 JSON') from exc
    try:
        return Catalog.model_validate_json(contents)
    except ValidationError as exc:
        kinds = ', '.join(sorted({error['type'] for error in exc.errors(include_input=False)}))
        raise ValueError(f'Invalid BUSINESS_CATALOG_PATH configuration: {kinds}') from None
