import json
import pytest
from avfd.engine import Committee, QuorumError
from avfd.models import TerminalStatus
from fakes import FakeAgent, UnavailableFake


@pytest.mark.asyncio
async def test_unanimous_conclusion(tmp_path):
    c = Committee([FakeAgent("a", "X"), FakeAgent("b", "X")], root=tmp_path)
    report = await c.consider("problem")
    assert report.status == TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.rounds == 1
    saved = json.loads((tmp_path / ".avfd" / "cases" / report.case_id / "report.json").read_text())
    assert saved["status"] == "UNANIMOUS_RECOMMENDATION"


@pytest.mark.asyncio
async def test_hard_limit_refers_to_prime_minister(tmp_path):
    c = Committee([FakeAgent("a", "X", ready=False), FakeAgent("b", "Y", ready=False)], max_rounds=2, root=tmp_path)
    report = await c.consider("problem")
    assert report.status == TerminalStatus.REFERRED_TO_PRIME_MINISTER
    assert report.rounds == 2


@pytest.mark.asyncio
async def test_quorum(tmp_path):
    """A Committee below the quorum asked for does not sit.

    Stated explicitly: the default is one, so this two-member Committee losing a
    member is a room of one rather than a lost quorum until someone insists on two.
    """
    c = Committee([FakeAgent("a", "X"), UnavailableFake("b", "Y")], min_quorum=2, root=tmp_path)
    with pytest.raises(QuorumError):
        await c.consider("problem")
