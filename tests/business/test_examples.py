import json
from pathlib import Path

import pytest

from app.business.catalog import load_catalog
from app.business.schedule import load_schedule
from scripts.simulations.whatsapp_simulator import InboundMessage


ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / 'examples'


@pytest.mark.parametrize('profile', ['barbershop_profile', 'barbershop_voice', 'martial_arts_gym'])
def test_example_profile(profile: str) -> None:
    folder = EXAMPLES / profile
    load_catalog(str(folder / 'catalog.json'))
    if profile != 'barbershop_voice':
        load_schedule(str(folder / 'schedule.json'))
    if profile == 'barbershop_profile':
        checklist = json.loads((folder / 'policies_to_review.json').read_text(encoding='utf-8'))
        assert {'cancellation', 'rescheduling', 'other'} <= checklist.keys()
        return

    messages = {}
    for line in (folder / 'messages.jsonl').read_text(encoding='utf-8').splitlines():
        if line.strip():
            event = InboundMessage.model_validate_json(line)
            key = (event.sender, event.message_id)
            assert messages.setdefault(key, event.text) == event.text
    assert messages


def test_rehearsal_catalog() -> None:
    load_catalog(str(ROOT / 'tests/fixtures/barbershop_catalog.json'))
