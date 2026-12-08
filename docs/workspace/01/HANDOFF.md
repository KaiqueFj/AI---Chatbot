# 01 - Handoff

## WhatsApp voice notes

`whatsapp-voice-notes` completed locally on 2026-12-08 in `feature/conversation-reliability` at `C:/dev/coding/barber-ai-mvp`.

- Whisper base on Windows transcribed synthetic Brazilian Portuguese Ogg/Opus audio. With mocked Meta and disposable SQLite, the runtime proposed the requested 10:00 slot, saved one appointment after a quoted text confirmation and rejected replay without a duplicate. Invalid Ogg was rejected locally.
- Mocked runtime tests verified that a transcribed “sim” could never confirm a proposal, including after signed delivery evidence. Tests covered duplicate callbacks, media host and size checks, and text fallback.
- The Windows offline suite passed 471 tests with 57 skips using `python -X utf8 -m pytest -xq -p no:cacheprovider --tb=short --basetemp <workspace-test-directory>`. Live voice-note delivery remains pending.
