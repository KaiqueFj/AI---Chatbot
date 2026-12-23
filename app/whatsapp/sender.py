"""Send one queued reply through the WhatsApp Cloud Messages API."""

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil

import httpx

from app.whatsapp.delivery import META_MESSAGE_ID_PATTERN
from app.whatsapp.outbox import (
    CONFIRMATION_BUTTON_PATTERN, MAX_INTERACTIVE_BODY, Delivery, PermanentDeliveryError, RetryableDeliveryError,
)


GRAPH_URL = 'https://graph.facebook.com'
SEND_TIMEOUT_SECONDS = 10.0
MAX_TEXT_LENGTH = 4096
RETRYABLE_META_CODES = frozenset({4, 80007, 130429, 131056, 131016})


class MetaSendError(RetryableDeliveryError):
    """A queued reply was not acknowledged by the Messages API."""


class MetaPermanentSendError(MetaSendError, PermanentDeliveryError):
    """The queued reply needs review before it can be sent again."""


class MetaWindowExpired(MetaPermanentSendError):
    reason = 'expired'


class InvalidDelivery(MetaPermanentSendError):
    reason = 'invalid_reply'


def _retry_after(value: str) -> int:
    if re.fullmatch(r'[0-9]{1,10}', value):
        return int(value)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is not None:
            return max(0, ceil((when - datetime.now(timezone.utc)).total_seconds()))
    except (ValueError, OverflowError):
        pass
    return 0


def _send_error(response: httpx.Response) -> MetaSendError:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    details = payload.get('error') if isinstance(payload, dict) else None
    retryable = response.status_code in {408, 429} or response.is_server_error
    if isinstance(details, dict):
        code = details.get('code')
        if code == 131047:
            return MetaWindowExpired('The WhatsApp customer service window expired.')
        retryable = retryable or details.get('is_transient') is True or (
            type(code) is int and code in RETRYABLE_META_CODES
        )
    error_type = MetaSendError if retryable else MetaPermanentSendError
    return error_type(f'WhatsApp API declined the reply (HTTP {response.status_code}).',
                      retry_after=_retry_after(response.headers.get('Retry-After', '')) if retryable else 0)


class MetaWhatsAppSender:
    def __init__(
        self, client: httpx.Client, *, api_version: str, phone_number_id: str, access_token: str,
    ):
        if (not re.fullmatch(r'v[1-9][0-9]{0,2}\.[0-9]{1,3}', api_version)
                or not re.fullmatch(r'[0-9]{1,32}', phone_number_id)
                or not re.fullmatch(r'[!-~]{1,4096}', access_token)):
            raise ValueError('Invalid WhatsApp sender configuration.')
        self._client = client
        self._phone_number_id = phone_number_id
        self._endpoint = f'{GRAPH_URL}/{api_version}/{phone_number_id}/messages'
        self._access_token = access_token

    def send(self, delivery: Delivery) -> str:
        if delivery.phone_number_id != self._phone_number_id:
            raise InvalidDelivery('Queued reply does not belong to this WhatsApp sender.')
        if not delivery.text.strip() or len(delivery.text) > MAX_TEXT_LENGTH:
            raise InvalidDelivery('Invalid WhatsApp reply length.')
        if delivery.recipient_kind == 'phone' and re.fullmatch(r'[1-9][0-9]{5,14}', delivery.recipient):
            recipient = {'to': f'+{delivery.recipient}'}
        elif (delivery.recipient_kind == 'business_scoped_id'
                and re.fullmatch(r'[A-Za-z0-9._-]{1,128}', delivery.recipient)):
            recipient = {'recipient': delivery.recipient}
        else:
            raise InvalidDelivery('Invalid WhatsApp reply recipient.')

        body = {
            'messaging_product': 'whatsapp',
            'recipient_type': 'individual',
            **recipient,
        }
        if delivery.confirmation_button_id is not None:
            if (not re.fullmatch(CONFIRMATION_BUTTON_PATTERN, delivery.confirmation_button_id)
                    or len(delivery.text) > MAX_INTERACTIVE_BODY):
                raise InvalidDelivery('Invalid WhatsApp confirmation button.')
            body.update(type='interactive', interactive={
                'type': 'button',
                'body': {'text': delivery.text},
                'action': {'buttons': [{
                    'type': 'reply',
                    'reply': {'id': delivery.confirmation_button_id, 'title': 'Confirmar'},
                }]},
            })
        else:
            body.update(type='text', text={'body': delivery.text})
        if delivery.callback_token is not None:
            body['biz_opaque_callback_data'] = delivery.callback_token
        try:
            response = self._client.post(
                self._endpoint,
                headers={'Authorization': f'Bearer {self._access_token}'},
                json=body,
                auth=None,
                timeout=SEND_TIMEOUT_SECONDS,
                follow_redirects=False,
            )
        except httpx.RequestError:
            raise MetaSendError('WhatsApp API request failed.') from None
        if not response.is_success:
            raise _send_error(response)
        try:
            result = response.json()
        except ValueError:
            raise MetaSendError('Invalid WhatsApp API acknowledgment.') from None
        if not isinstance(result, dict) or 'error' in result:
            raise MetaSendError('Invalid WhatsApp API acknowledgment.')
        messages = result.get('messages')
        if not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0], dict):
            raise MetaSendError('Invalid WhatsApp API acknowledgment.')
        message_id = messages[0].get('id')
        if not isinstance(message_id, str) or not re.fullmatch(META_MESSAGE_ID_PATTERN, message_id):
            raise MetaSendError('Invalid WhatsApp API acknowledgment.')
        return message_id
