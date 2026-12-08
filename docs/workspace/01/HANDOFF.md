# 01 - Handoff

## Meta test-phone regression

Started December 8, 2026 on `feature/conversation-reliability`. The rehearsal uses the fictional Barbearia Ponto Certo catalog, demo interpretation, local Whisper base, and fresh SQLite on Windows.

- The fresh temporary HTTPS callback echoed the disposable verification challenge with HTTP 200, rejected unsigned POSTs with HTTP 403, and returned HTTP 404 for the private appointments route. A second unsigned probe confirmed the route remained reachable while waiting for the handset.
- The WhatsApp, business-profile and FAQ suite passed 144 tests with 24 skips. The separate [fictional shop recovery rehearsal](../../PILOT_ONBOARDING.md#fictional-shop-recovery-results) verified backup restore, replay, and operator pause and resume with mocked Meta.
- No Meta setup request or handset event reached either temporary callback. SQLite contained zero inbound messages, outbound replies and appointments. Live pricing, availability, audio, confirmation, operator actions and replay of the live click are pending.
- The temporary tunnel and runtime were stopped, port 8001 was closed, and the disposable token was removed. Resume by opening a fresh callback, saving it in the Meta test app with `messages` subscribed, and sending the first price and hours question from the designated phone.

### Live handset follow-up

On December 8, 2026, a new callback passed the verification challenge, unsigned-request rejection, and private route checks. The designated phone received the configured haircut price and duration (R$ 45, 30 minutes) and Wednesday opening hours (Monday through Saturday, 09:00–20:00). Signed delivery events marked both replies as read. Both incoming text events completed on their first attempt and SQLite contained zero appointments at this point.

The availability reply listed 10:00, 10:30 and 11:00 with Pedro for Wednesday, December 9. The first Portuguese voice note completed on its first attempt, and the phone displayed the **Confirmar** button. SQLite still contained zero appointments. An intervening text cleared the pending proposal, so the booking check continued with a fresh voice note.

The earlier button was rejected without changing the database. Two further voice notes elicited a clarification and availability. A subsequent voice note produced a fresh 10:00 proposal, and tapping its **Confirmar** button saved exactly one confirmed haircut with Pedro for December 9 at 10:00–10:30, priced at R$ 45. Meta marked the confirmation as read. A signed reconstruction using the successful click's original Meta message ID was deduplicated on a SQLite snapshot, with zero new inbound work, replies or appointments.

The handset requested an attendant and received the queue acknowledgment. The private authenticated takeover route returned HTTP 204 and the queue showed the conversation paused. A new text reached the inbox with zero processing attempts and no outbound reply. The private resume route returned HTTP 204 and closed the ticket. A fresh beard-price question received one reply (R$ 35, 30 minutes), marked read by Meta. The final database had 13 inbound events, 12 replies marked read and the same one confirmed appointment.

The test-phone regression passed with demo interpretation and local Whisper. The runtime and tunnel were stopped, port 8001 was closed, and the one-time token was removed. The operator was asked to restore the previous Meta callback. Hosted staging recovery and intended-shop approval are tracked separately under pilot readiness.

## WhatsApp voice notes

`whatsapp-voice-notes` completed locally on 2026-12-08 in `feature/conversation-reliability` at `C:/dev/coding/barber-ai-mvp`.

- Whisper base on Windows transcribed synthetic Brazilian Portuguese Ogg/Opus audio. With mocked Meta and disposable SQLite, the runtime proposed the requested 10:00 slot, saved one appointment after a quoted text confirmation and rejected replay without a duplicate. Invalid Ogg was rejected locally.
- Mocked runtime tests verified that a transcribed “sim” could never confirm a proposal, including after signed delivery evidence. Tests covered duplicate callbacks, media host and size checks, and text fallback.
- The Windows offline suite passed 471 tests with 57 skips using `python -X utf8 -m pytest -xq -p no:cacheprovider --tb=short --basetemp <workspace-test-directory>`. Live voice-note delivery remains pending.
