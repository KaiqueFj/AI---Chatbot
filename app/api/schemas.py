from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, StrictInt

from app.whatsapp.operations import RecoveryKind


class Message(BaseModel):
    session_id: UUID | None = None
    message: str = Field(min_length=1,max_length=1000)
    request_id: UUID | None = None


class SessionRequest(BaseModel):
    session_id: UUID | None = None


class CustomerHistoryRequest(SessionRequest):
    before_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)


class SignInRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^@\s]+@[^@\s]+$')
    password: SecretStr = Field(min_length=1, max_length=1024)


class HandoffResolution(BaseModel):
    ticket_id: StrictInt = Field(gt=0, le=2**63 - 1)


class WhatsAppRequeue(BaseModel):
    kind: RecoveryKind
    id: Annotated[str, Field(pattern=r'^[1-9][0-9]{0,18}$')]
    version: Annotated[StrictInt, Field(ge=0, lt=2**31 - 1)]
