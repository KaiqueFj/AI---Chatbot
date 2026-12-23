import re
import unicodedata
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator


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
    aliases: tuple[CatalogLabel, ...] = Field(default=(), max_length=16)

    def terms(self) -> BookingTerms:
        return BookingTerms(price=self.price, minutes=self.minutes)


class BusinessFAQ(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    questions: tuple[CatalogLabel, ...] = Field(min_length=1, max_length=12)
    answer: str | None = Field(default=None, min_length=1, max_length=1000)
    source: Literal['hours', 'duration'] | None = None
    service: ServiceId | None = None

    @model_validator(mode='after')
    def validate_answer(self) -> Self:
        if self.answer is not None:
            if not self.answer.strip() or self.source is not None or self.service is not None:
                raise ValueError('a literal FAQ requires answer text only')
        elif self.source is None or (self.source == 'duration') != (self.service is not None):
            raise ValueError('a sourced FAQ requires hours or a service duration')
        return self


VoiceLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class AssistantVoice(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    greeting: VoiceLine | None = None
    fallback: VoiceLine | None = None
    ask_service: VoiceLine | None = None
    ask_day: VoiceLine | None = None
    ask_professional: VoiceLine | None = None
    ask_slot: VoiceLine | None = None
    no_availability: VoiceLine | None = None
    booking_proposal: VoiceLine | None = None
    reschedule_proposal: VoiceLine | None = None
    cancellation_proposal: VoiceLine | None = None
    booking_success: VoiceLine | None = None
    reschedule_success: VoiceLine | None = None
    cancellation_success: VoiceLine | None = None
    focused_information: bool = Field(default=False, strict=True)


class Catalog(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    services: dict[ServiceId, Service] = Field(min_length=1, max_length=30)
    professionals: tuple[CatalogLabel, ...] = Field(min_length=1, max_length=30)
    business_name: CatalogLabel | None = None
    address: str | None = Field(default=None, min_length=1, max_length=200)
    faqs: tuple[BusinessFAQ, ...] = Field(default=(), max_length=60)
    voice: AssistantVoice = Field(default_factory=AssistantVoice)

    @model_validator(mode='after')
    def validate_labels(self) -> Self:
        identifiers: dict[str, str] = {}
        for service_id, service in self.services.items():
            for label in (service.name, *service.aliases):
                key = self.service_key(self.label_key(label))
                if identifiers.setdefault(key, service_id) != service_id:
                    raise ValueError('service names and aliases must identify a single service')
        if len({self.label_key(name) for name in self.professionals}) != len(self.professionals):
            raise ValueError('professional names must be unique')
        if self.business_name is not None:
            self.label_key(self.business_name)
        questions = set()
        for faq in self.faqs:
            if faq.service is not None and faq.service not in self.services:
                raise ValueError('FAQ duration must reference a configured service')
            for question in faq.questions:
                key = self.question_key(self.label_key(question))
                if key in questions:
                    raise ValueError('FAQ questions must be unique')
                questions.add(key)
        return self

    @staticmethod
    def label_key(label: str) -> str:
        if label != label.strip() or not label.isprintable() or not any(c.isalpha() for c in label):
            raise ValueError('catalog labels must contain letters and have no surrounding whitespace')
        return normalize(label)

    @staticmethod
    def question_key(text: str) -> str:
        return ' '.join(normalize(text).rstrip(' .!?').split())

    def find_faq(self, message: str) -> BusinessFAQ | None:
        if not self.faqs:
            return None
        key = self.question_key(message)
        for faq in self.faqs:
            if any(self.question_key(question) == key for question in faq.questions):
                return faq
        return None

    def faq_answer(self, message: str) -> str | None:
        faq = self.find_faq(message)
        return faq.answer if faq else None

    @staticmethod
    def service_key(text: str) -> str:
        return ' '.join(normalize(text).replace(',', ' ').split())

    def service_candidates(self, message: str) -> set[str]:
        text = self.service_key(message)
        matches = [
            (match.start(), match.end(), service_id)
            for service_id, service in self.services.items()
            for phrase in map(self.service_key, (service.name, *service.aliases))
            for match in re.finditer(rf'(?<!\w){re.escape(phrase)}(?!\w)', text)
        ]
        candidates = set()
        furthest_end = -1
        for _, end, service_id in sorted(matches, key=lambda span: (span[0], -span[1])):
            # A package covers its component mentions only inside the same phrase.
            if end > furthest_end:
                candidates.add(service_id)
                furthest_end = end
        return candidates

    def explicit_service(self, message: str) -> str | None:
        candidates = self.service_candidates(message)
        return next(iter(candidates)) if len(candidates) == 1 else None

    def professional(self, name: str) -> str | None:
        key = normalize(name)
        return next((candidate for candidate in self.professionals if normalize(candidate) == key), None)

    def service_name(self, service_id: str) -> str:
        service = self.services.get(service_id) or DEFAULT_CATALOG.services.get(service_id)
        return service.name if service else service_id


DEFAULT_CATALOG = Catalog(
    services={
        'corte': Service(name='Corte de cabelo', price=45, minutes=30, aliases=('corte',)),
        'barba': Service(name='Barba', price=35, minutes=30,
                         aliases=('aparar os pelos do rosto', 'aparar pelos faciais', 'barbear')),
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
