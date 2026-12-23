"""Validate signed WhatsApp messages and delivery updates for the configured shop."""

import json
import re
from dataclasses import dataclass
from hmac import compare_digest, digest
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, ValidationError

from app.dialogue.conversation import ConversationStore
from app.whatsapp.audio import MEDIA_ID_PATTERN
from app.whatsapp.delivery import META_MESSAGE_ID_PATTERN, DeliveryEvent, record_delivery
from app.whatsapp.inbox import InboundMessage, WhatsAppInbox
from app.whatsapp.outbox import CONFIRMATION_BUTTON_PATTERN, RecipientKind, WhatsAppOutbox


MAX_WEBHOOK_BYTES = 1_048_576
PHONE_NUMBER_ID_PATTERN = r'^[0-9]{1,32}$'
PhoneNumberId = Annotated[str, StringConstraints(pattern=PHONE_NUMBER_ID_PATTERN)]
SenderPhone = Annotated[str, StringConstraints(pattern=r'^[1-9][0-9]{5,14}$')]
BusinessScopedId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9._-]{1,128}$')]
MessageId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9._+=/-]{1,256}$')]
MetaMessageId = Annotated[str, StringConstraints(pattern=META_MESSAGE_ID_PATTERN)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def _epoch_seconds(value: object) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,12}', value):
        return int(value)
    raise ValueError('Invalid WhatsApp timestamp.')


Timestamp = Annotated[int, Field(ge=1, le=253402300799), BeforeValidator(_epoch_seconds)]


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
    statuses: list[dict[str, object]] = Field(default_factory=list)


class TextBody(BaseModel):
    body: Text


class TextContext(BaseModel):
    id: MetaMessageId | None = Field(default=None, repr=False)


class IncomingMessage(BaseModel):
    id: MessageId
    from_user_id: BusinessScopedId | None = Field(default=None, repr=False)
    from_phone: SenderPhone | None = Field(default=None, alias='from', repr=False)
    timestamp: Timestamp | None = None
    context: TextContext | None = Field(default=None, repr=False)


class TextMessage(IncomingMessage):
    text: TextBody = Field(repr=False)


class ButtonReply(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class InteractiveBody(BaseModel):
    type: Literal['button_reply']
    button_reply: ButtonReply = Field(repr=False)


class InteractiveMessage(IncomingMessage):
    interactive: InteractiveBody = Field(repr=False)


class AudioMedia(BaseModel):
    id: Annotated[str, StringConstraints(pattern=MEDIA_ID_PATTERN)] = Field(repr=False)


class AudioMessage(IncomingMessage):
    audio: AudioMedia = Field(repr=False)


class StatusMessage(BaseModel):
    id: MetaMessageId = Field(repr=False)
    status: Literal['sent', 'delivered', 'read', 'failed']
    timestamp: Timestamp
    biz_opaque_callback_data: Annotated[str, StringConstraints(max_length=512)] | None = Field(
        default=None, repr=False,
    )


@dataclass(frozen=True)
class WebhookReceipt:
    accepted: int
    duplicates: int
    delivery_states: tuple[str, ...] = ()


class WhatsAppWebhook:
    def __init__(
        self, conversations: ConversationStore, *, app_secret: bytes, verify_token: str,
        phone_number_id: str, identity_key: bytes,
    ):
        if (not app_secret or not verify_token or len(identity_key) < 32
                or not re.fullmatch(PHONE_NUMBER_ID_PATTERN, phone_number_id)):
            raise ValueError('Invalid WhatsApp webhook configuration.')
        self.inbox = WhatsAppInbox(conversations, phone_number_id)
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

    def receive(self, body: bytes, signature: str | None) -> WebhookReceipt:
        """Verify the complete notification and commit its supported inbound messages."""
        if len(body) > MAX_WEBHOOK_BYTES:
            raise WebhookPayloadError('WhatsApp webhook payload is too large.')
        if signature is None or not re.fullmatch(r'sha256=[0-9a-fA-F]{64}', signature):
            raise WebhookAuthenticationError('Invalid WhatsApp webhook signature.')
        expected = digest(self.app_secret, body, 'sha256')
        if not compare_digest(bytes.fromhex(signature[7:]), expected):
            raise WebhookAuthenticationError('Invalid WhatsApp webhook signature.')

        inbound, statuses = self._validated_events(body)
        messages = []
        for message, sender, sender_kind in inbound:
            scoped_id = f'{self.phone_number_id}\0{sender_kind}\0{sender}'.encode()
            session_id = 'wa:' + digest(self.identity_key, scoped_id, 'sha256').hex()
            request_id = digest(self.identity_key, f'wamid\0{message.id}'.encode(), 'sha256').hex()
            recipient_kind: RecipientKind = 'phone' if message.from_phone is not None else sender_kind
            recipient = message.from_phone or sender
            reply_to = message.context.id if message.context is not None else None
            if isinstance(message, InteractiveMessage):
                message_type, payload = 'button_reply', message.interactive.button_reply.id
            elif isinstance(message, AudioMessage):
                message_type, payload = 'audio', message.audio.id
            elif reply_to is not None:
                message_type, payload = 'text_reply', json.dumps((message.text.body, reply_to), ensure_ascii=False)
            else:
                message_type, payload = 'text', message.text.body
            messages.append(InboundMessage(
                message.id, session_id, request_id, message_type, payload, recipient_kind, recipient,
                message.timestamp,
            ))
        if not statuses:
            accepted = self.inbox.enqueue(messages)
            return WebhookReceipt(accepted, len(messages) - accepted)
        states = []
        with self.outbox.store.connect(write=True) as db:
            accepted = self.inbox.enqueue(messages, db=db)
            now = int(self.outbox.clock())
            for event in statuses:
                if state := record_delivery(db, self.phone_number_id, event, now):
                    states.append(state)
        return WebhookReceipt(accepted, len(messages) - accepted, tuple(states))

    def _validated_events(
        self, body: bytes,
    ) -> tuple[list[tuple[TextMessage | InteractiveMessage | AudioMessage, str, RecipientKind]], list[DeliveryEvent]]:
        messages = []
        statuses = []
        try:
            notification = Notification.model_validate_json(body)
            for entry in notification.entry:
                for change in entry.changes:
                    if change.field != 'messages':
                        continue
                    value = MessageChange.model_validate(change.value)
                    if value.metadata.phone_number_id != self.phone_number_id:
                        continue
                    for raw in value.statuses:
                        try:
                            status = StatusMessage.model_validate(raw)
                        except ValidationError:
                            continue
                        statuses.append(DeliveryEvent(
                            status.id, status.status, status.timestamp, status.biz_opaque_callback_data,
                        ))
                    for raw in value.messages:
                        if not isinstance(raw.get('type'), str):
                            raise WebhookPayloadError('Invalid WhatsApp message type.')
                        message: TextMessage | InteractiveMessage | AudioMessage
                        if raw['type'] == 'text':
                            message = TextMessage.model_validate(raw)
                        elif raw['type'] == 'audio':
                            message = AudioMessage.model_validate(raw)
                        elif raw['type'] == 'interactive':
                            interactive = raw.get('interactive')
                            if not isinstance(interactive, dict) or not isinstance(interactive.get('type'), str):
                                raise WebhookPayloadError('Invalid WhatsApp interactive message.')
                            if interactive['type'] != 'button_reply':
                                continue
                            message = InteractiveMessage.model_validate(raw)
                            if not re.fullmatch(CONFIRMATION_BUTTON_PATTERN, message.interactive.button_reply.id):
                                continue
                        else:
                            continue
                        if message.from_user_id is not None:
                            messages.append((message, message.from_user_id, 'business_scoped_id'))
                        elif message.from_phone is not None:
                            messages.append((message, message.from_phone, 'phone'))
                        else:
                            raise WebhookPayloadError('Missing WhatsApp message sender.')
        except ValidationError:
            raise WebhookPayloadError('Invalid WhatsApp webhook payload.') from None
        return messages, statuses
