# Business examples

Use UTF-8 for all files. Set `BUSINESS_CATALOG_PATH` to a catalog and, when supplied, `BUSINESS_SCHEDULE_PATH` to the schedule in the same directory.

| Directory | Purpose | Files |
| --- | --- | --- |
| barbershop_profile | Profile editor and booking rehearsal | [Catalog](barbershop_profile/catalog.json), [schedule](barbershop_profile/schedule.json), [policy review checklist](barbershop_profile/policies_to_review.json) |
| barbershop_voice | Conversation rehearsal with the default schedule | [Catalog](barbershop_voice/catalog.json), [messages](barbershop_voice/messages.jsonl) |
| martial_arts_gym | Exercise another business type | [Catalog](martial_arts_gym/catalog.json), [schedule](martial_arts_gym/schedule.json), [messages](martial_arts_gym/messages.jsonl) |

The checklist records questions for an operator. Only confirmed policies belong in a deployed catalog. Keep the [test catalog](../tests/fixtures/barbershop_catalog.json) independent so example edits do not change test expectations.

Each simulator line contains one fictional event with `sender`, `message_id` and `text`. Reuse an ID for the same sender only to replay identical text. See [local development](../docs/LOCAL_DEVELOPMENT.md).
