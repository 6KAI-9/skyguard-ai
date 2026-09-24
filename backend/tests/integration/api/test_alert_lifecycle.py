"""P7.5: an alert is a fault episode, and it closes when the sensor recovers (ADR-0062).

Until now every flagged reading raised its own alert, so a ten-hour drift put
ten alerts in the Command Centre, and no alert ever closed. §16.1's matrix asks
for the opposite on both counts — "sensor recovers after fault window: health
recovers, alert closes" — and the human set the rules:

- **One alert per episode, per faulty variable.** While a station has an open
  alert for a variable, further flags on that variable extend it. A flag on a
  different variable opens its own alert.
- **An alert closes after `CLEAN_VERDICTS_TO_CLOSE` consecutive verdicts at the
  station that are not a flag on its variable.** Counted in verdicts, not wall
  hours: a station that goes silent has not recovered, it has stopped talking.
- **Closure is a row, never an UPDATE** (§13.3). `alerts` stays exactly as
  raised; `alert_closures` records when and why it closed.

Detection is untouched. The per-reading flag is still `score >= threshold`,
which is what every false-alarm number in `benchmarks/results/` describes; what
changed is how many alerts a run of flags becomes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import canonical_fixtures as fixtures
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.db.repositories.verdicts import store_verdict
from app.schemas.common import Variable, severity_for
from app.schemas.inference import InferenceVerdict
from app.services.alerting import CLEAN_VERDICTS_TO_CLOSE, AlertingOutcome, apply_alerting
from main import app

STATION = "AWS-001"
AT = datetime(2026, 9, 15, 0, 0, tzinfo=UTC)
THRESHOLD = 0.5
VERSION = "test-lifecycle"

FLAG = 0.9
CLEAN = 0.05


def _verdict(at: datetime, score: float, variable: Variable | None) -> InferenceVerdict:
    """The canonical §15.1 verdict, rebased, re-scored and re-attributed — validated."""
    data = fixtures.CANONICAL_VERDICT.model_dump(mode="json")
    data["station_id"] = STATION
    data["timestamp"] = at.isoformat()
    data["anomaly"]["score"] = score
    data["anomaly"]["flagged"] = score >= THRESHOLD
    data["anomaly"]["severity"] = severity_for(score, flagged=score >= THRESHOLD).value
    data["root_cause"]["faulty_variable"] = None if variable is None else variable.value
    return InferenceVerdict.model_validate(data)


async def _hour(
    index: int, score: float, variable: Variable | None = Variable.TEMPERATURE
) -> str | None:
    """Store one hourly reading and its verdict, then run alerting on it, as ingest does."""
    at = AT + timedelta(hours=index)
    verdict = _verdict(at, score, variable if score >= THRESHOLD else None)

    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:s, :at, 30.0, 1006.0, 'MSL', 70.0, 'test')"
            ),
            {"s": STATION, "at": at},
        )
        observation_id = await session.scalar(
            text("SELECT id FROM observations WHERE station_id = :s AND observed_at = :at"),
            {"s": STATION, "at": at},
        )
        verdict_id = await store_verdict(
            session, observation_id=int(observation_id), verdict=verdict, model_version=VERSION
        )
        outcome = await apply_alerting(
            session,
            verdict_id=verdict_id,
            verdict=verdict,
            threshold=THRESHOLD,
            model_version=VERSION,
        )
        await session.commit()
    _outcomes.append(outcome)
    return outcome.raised


#: Every alerting outcome in this test, in order — reset per test by the fixture.
_outcomes: list[AlertingOutcome] = []


@pytest.fixture(autouse=True)
def _fresh_outcomes() -> None:
    _outcomes.clear()


async def _alerts() -> list[tuple[str, str | None]]:
    """Every alert with its closure time, oldest first."""
    async with app.state.runtime.session_factory() as session:
        rows = await session.execute(
            text(
                "SELECT a.id, c.closed_at FROM alerts a "
                "LEFT JOIN alert_closures c ON c.alert_id = a.id ORDER BY a.raised_at"
            )
        )
        return [(row.id, row.closed_at) for row in rows]


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


# ---------------------------------------------------------------------------
# Raising: one alert per episode, per variable
# ---------------------------------------------------------------------------


async def test_a_flag_with_no_open_alert_raises_one() -> None:
    raised = await _hour(0, FLAG)

    assert raised is not None
    assert [alert_id for alert_id, _ in await _alerts()] == [raised]


async def test_a_run_of_flags_on_one_variable_is_one_alert() -> None:
    """The ten-hour drift that used to be ten alerts."""
    first = await _hour(0, FLAG)
    later = [await _hour(index, FLAG) for index in range(1, 5)]

    assert first is not None
    assert later == [None, None, None, None], "a flag inside an open episode extends it"
    assert len(await _alerts()) == 1


async def test_a_flag_on_another_variable_opens_its_own_alert() -> None:
    """A thermometer fault and a hygrometer fault are two things to fix."""
    await _hour(0, FLAG, Variable.TEMPERATURE)
    second = await _hour(1, FLAG, Variable.HUMIDITY)

    assert second is not None
    assert len(await _alerts()) == 2


async def test_a_clean_reading_raises_nothing() -> None:
    assert await _hour(0, CLEAN) is None
    assert await _alerts() == []


# ---------------------------------------------------------------------------
# Closing: after enough clean verdicts, and never by UPDATE
# ---------------------------------------------------------------------------


async def test_an_alert_stays_open_one_verdict_short_of_the_rule() -> None:
    await _hour(0, FLAG)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE):
        await _hour(index, CLEAN)

    [(_, closed_at)] = await _alerts()
    assert closed_at is None


async def test_an_alert_closes_at_the_verdict_that_completes_the_clean_run() -> None:
    await _hour(0, FLAG)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, CLEAN)

    [(_, closed_at)] = await _alerts()
    assert closed_at is not None
    assert datetime.fromisoformat(str(closed_at)) == AT + timedelta(hours=CLEAN_VERDICTS_TO_CLOSE)


async def test_a_relapse_inside_the_clean_run_restarts_the_count() -> None:
    """An intermittent fault must not close between its flaps."""
    await _hour(0, FLAG)
    await _hour(1, CLEAN)
    await _hour(2, FLAG)
    for index in range(3, 3 + CLEAN_VERDICTS_TO_CLOSE - 1):
        await _hour(index, CLEAN)

    [(_, closed_at)] = await _alerts()
    assert closed_at is None


async def test_a_flag_on_another_variable_does_not_hold_this_alert_open() -> None:
    """Recovery is per variable: the thermometer is fine even if the hygrometer is not."""
    await _hour(0, FLAG, Variable.TEMPERATURE)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, FLAG, Variable.HUMIDITY)

    closures = dict(await _alerts())
    temperature, humidity = list(closures)
    assert closures[temperature] is not None
    assert closures[humidity] is None


async def test_a_flag_after_closure_opens_a_new_episode() -> None:
    first = await _hour(0, FLAG)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, CLEAN)
    second = await _hour(CLEAN_VERDICTS_TO_CLOSE + 1, FLAG)

    assert second is not None
    assert second != first
    assert len(await _alerts()) == 2


async def test_a_closure_cannot_be_updated() -> None:
    """§13.3: closing an alert writes a row, and that row is history too."""
    await _hour(0, FLAG)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, CLEAN)

    async with app.state.runtime.session_factory() as session:
        with pytest.raises(DatabaseError, match="append-only"):
            await session.execute(text("UPDATE alert_closures SET closed_at = NULL"))


# ---------------------------------------------------------------------------
# The contract: `closed_at`, and `?status=`
# ---------------------------------------------------------------------------


async def _one_open_one_closed() -> tuple[str, str]:
    closed = await _hour(0, FLAG, Variable.TEMPERATURE)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, CLEAN)
    still_open = await _hour(CLEAN_VERDICTS_TO_CLOSE + 1, FLAG, Variable.HUMIDITY)
    assert closed is not None and still_open is not None
    return closed, still_open


async def test_the_list_reports_when_an_alert_closed() -> None:
    closed, still_open = await _one_open_one_closed()

    async with _client() as client:
        body = (await client.get("/api/v1/alerts")).json()

    by_id = {alert["id"]: alert for alert in body["alerts"]}
    assert by_id[still_open]["closed_at"] is None
    assert datetime.fromisoformat(by_id[closed]["closed_at"]) == AT + timedelta(
        hours=CLEAN_VERDICTS_TO_CLOSE
    )


@pytest.mark.parametrize("status", ["open", "closed"])
async def test_the_status_filter_selects_by_closure(status: str) -> None:
    closed, still_open = await _one_open_one_closed()

    async with _client() as client:
        body = (await client.get("/api/v1/alerts", params={"status": status})).json()

    expected = still_open if status == "open" else closed
    assert [alert["id"] for alert in body["alerts"]] == [expected]
    assert body["total"] == 1


async def test_the_detail_reports_closure_too() -> None:
    closed, _ = await _one_open_one_closed()

    async with _client() as client:
        body = (await client.get(f"/api/v1/alerts/{closed}")).json()

    assert body["alert"]["closed_at"] is not None


async def test_the_closing_verdict_reports_which_alert_it_closed() -> None:
    """The live stream publishes a closure, so alerting must say which alert closed."""
    raised = await _hour(0, FLAG)
    for index in range(1, CLEAN_VERDICTS_TO_CLOSE + 1):
        await _hour(index, CLEAN)

    assert [outcome.closed for outcome in _outcomes] == [()] * CLEAN_VERDICTS_TO_CLOSE + [(raised,)]
