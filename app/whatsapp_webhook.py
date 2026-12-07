"""Validate signed Meta WhatsApp text notifications before routing them to a shop."""

import re
from dataclasses import dataclass, field
from functools import partial
from hmac import compare_digest, digest
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from .conversation import ConversationStore
from .whatsapp_outbox import RecipientKind, WhatsAppOutbox


MAX_WEBHOOK_BYTES = 1_048_576
PHONE_NUMBER_ID_PATTERN = r'^[0-9]{1,32}$'
PhoneNumberId = Annotated[str, StringConstraints(pattern=PHONE_NUMBER_ID_PATTERN)]
SenderPhone = Annotated[str, StringConstraints(pattern=r'^[1-9][0-9]{5,14}$')]
BusinessScopedId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9._-]{1,128}$')]
MessageId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9._+=/-]{1,256}$')]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class WebhookAuthenticationError(ValueError):
    pass


class WebhookPayloadError(ValueError):
    pass


class Change(BaseModel):
    field: str
    value: dict[str, object]


class Entry(BaseModel):
    changes: list[Change]


class Notification(BaseModel):
    object: Literal['whatsapp_business_account']
    entry: list[Entry]


class Destination(BaseModel):
    phone_number_id: PhoneNumberId


class MessageChange(BaseModel):
    metadata: Destination
    messages: list[dict[str, object]] = Field(default_factory=list)


class TextBody(BaseModel):
    body: Text


class TextMessage(BaseModel):
    id: MessageId
    from_user_id: BusinessScopedId | None = Field(default=None, repr=False)
    from_phone: SenderPhone | None = Field(default=None, alias='from', repr=False)
    text: TextBody = Field(repr=False)


@dataclass(frozen=True)
class WhatsAppReply:
    recipient: str = field(repr=False)
    recipient_kind: RecipientKind
    message_id: str = field(repr=False)
    text: str = field(repr=False)


class WhatsAppWebhook:
    def __init__(
        self, conversations: ConversationStore, *, app_secret: bytes, verify_token: str,
        phone_number_id: str, identity_key: bytes,
    ):
        if (not app_secret or not verify_token or len(identity_key) < 32
                or not re.fullmatch(PHONE_NUMBER_ID_PATTERN, phone_number_id)):
            raise ValueError('Invalid WhatsApp webhook configuration.')
        self.conversations = conversations
        self.outbox = WhatsAppOutbox(conversations.store)
        self.app_secret = app_secret
        self.verify_token = verify_token.encode()
        self.phone_number_id = phone_number_id
        self.identity_key = identity_key

    def verify_subscription(self, mode: str, token: str, challenge: str) -> str:
        if (mode != 'subscribe' or not compare_digest(token.encode(), self.verify_token)
                or not re.fullmatch(r'[0-9]{1,64}', challenge)):
            raise WebhookAuthenticationError('Invalid WhatsApp webhook verification.')
        return challenge

    def receive(self, body: bytes, signature: str | None) -> list[WhatsAppReply]:
        """Queue replies and return a preview for the local rehearsal."""
        if len(body) > MAX_WEBHOOK_BYTES:
            raise WebhookPayloadError('WhatsApp webhook payload is too large.')
        if signature is None or not re.fullmatch(r'sha256=[0-9a-fA-F]{64}', signature):
            raise WebhookAuthenticationError('Invalid WhatsApp webhook signature.')
        expected = digest(self.app_secret, body, 'sha256')
        if not compare_digest(bytes.fromhex(signature[7:]), expected):
            raise WebhookAuthenticationError('Invalid WhatsApp webhook signature.')

        messages = self._validated_messages(body)
        replies = []
        for message, sender, sender_kind in messages:
            scoped_id = f'{self.phone_number_id}\0{sender_kind}\0{sender}'.encode()
            session_id = 'wa:' + digest(self.identity_key, scoped_id, 'sha256').hex()
            request_id = digest(self.identity_key, f'wamid\0{message.id}'.encode(), 'sha256').hex()
            recipient_kind: RecipientKind = 'phone' if message.from_phone is not None else sender_kind
            recipient = message.from_phone or sender
            persist_reply = partial(
                self.outbox.enqueue, session_id=session_id, request_id=request_id,
                phone_number_id=self.phone_number_id, recipient_kind=recipient_kind, recipient=recipient,
            )
            result = self.conversations.process_turn(
                session_id, message.text.body, request_id,
                persist_reply=persist_reply,
            )
            if not result.replayed:
                replies.append(WhatsAppReply(recipient, recipient_kind, message.id, result.text))
        return replies

    def _validated_messages(self, body: bytes) -> list[tuple[TextMessage, str, RecipientKind]]:
        messages = []
        try:
            notification = Notification.model_validate_json(body)
            for entry in notification.entry:
                for change in entry.changes:
                    if change.field != 'messages':
                        continue
                    value = MessageChange.model_validate(change.value)
                    if value.metadata.phone_number_id != self.phone_number_id:
                        continue
                    for raw in value.messages:
                        if not isinstance(raw.get('type'), str):
                            raise WebhookPayloadError('Invalid WhatsApp message type.')
                        if raw['type'] != 'text':
                            continue
                        message = TextMessage.model_validate(raw)
                        if message.from_user_id is not None:
                            messages.append((message, message.from_user_id, 'business_scoped_id'))
                        elif message.from_phone is not None:
                            messages.append((message, message.from_phone, 'phone'))
                        else:
                            raise WebhookPayloadError('Missing WhatsApp message sender.')
        except ValidationError:
            raise WebhookPayloadError('Invalid WhatsApp webhook payload.') from None
        return messages
