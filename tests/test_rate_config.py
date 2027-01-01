"""Exercise settings and the CLI with an isolated home and a fake calendar."""

import csv
import os
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest
from msgraph.generated.models.attendee import Attendee
from msgraph.generated.models.date_time_time_zone import DateTimeTimeZone
from msgraph.generated.models.email_address import EmailAddress
from msgraph.generated.models.event import Event
from msgraph.generated.models.recipient import Recipient
from msgraph.generated.models.response_status import ResponseStatus
from msgraph.generated.models.response_type import ResponseType
from rich.text import Text
from typer.testing import CliRunner

from meeting_cost_tracker import cli
from meeting_cost_tracker.calculator import CostCalculator
from meeting_cost_tracker.config import AppConfig, CostRates, load_config
from meeting_cost_tracker.graph_client import GraphMeetingClient, MeetingAttendee


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in os.environ.copy():
        if key.lower() in AppConfig.model_fields:
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    folder = tmp_path / ".meeting-cost-tracker"
    folder.mkdir()
    return folder / "config.yaml"


YAML = """\
client_id: offline-client
tenant_id: offline-tenant
costs:
  default_rate: "90"
  person_rates:
    Host@Example.org: 180
  org_rates:
    EXAMPLE.ORG: 120
"""


def test_missing_file_uses_defaults_and_still_requires_client_id(config_path):
    config = load_config()
    assert config.costs == CostRates()
    assert config.tenant_id == "common"
    with pytest.raises(ValueError, match="client_id is required"):
        GraphMeetingClient(client_id=config.client_id)


def test_yaml_matches_explicit_rates_and_retains_overrides(config_path, tmp_path, monkeypatch):
    config_path.write_text(YAML, encoding="utf-8")
    explicit = CostRates(
        default_rate=90, person_rates={"host@example.org": 180}, org_rates={"example.org": 120}
    )
    config = load_config()
    assert config.costs == explicit
    calculator = CostCalculator(config.costs)
    assert [
        calculator.get_rate_for_attendee(MeetingAttendee(address, None, "accepted"))
        for address in ("HOST@example.org", "Peer@Example.org", "other@example.net", None)
    ] == [180, 120, 90, 90]

    (tmp_path / ".env").write_text("TENANT_ID=dotenv-tenant\n", encoding="utf-8")
    assert load_config().tenant_id == "dotenv-tenant"
    monkeypatch.setenv("COSTS", '{"default_rate": 75}')
    monkeypatch.setenv("TENANT_ID", "environment-tenant")
    config = load_config()
    assert config.costs.default_rate == 75
    assert config.costs.person_rates == explicit.person_rates
    assert config.tenant_id == "environment-tenant"
    assert AppConfig(costs=CostRates(default_rate=85)).costs.default_rate == 85


def test_commented_out_rate_tables_do_not_invalidate_the_default(config_path):
    config_path.write_text(
        "costs:\n  default_rate: 95\n  person_rates:\n    # guest@example.org: 150\n  org_rates:\n",
        encoding="utf-8",
    )
    assert load_config().costs == CostRates(default_rate=95)


def test_source_precedence_applies_to_normalized_rate_keys(config_path, tmp_path, monkeypatch):
    config_path.write_text(
        "costs:\n  person_rates: {host@example.org: 60}\n  org_rates: {example.org: 40}\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        """COSTS='{"person_rates":{"HOST@EXAMPLE.ORG":70},"org_rates":{"EXAMPLE.ORG":45}}'\n""",
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "COSTS", '{"person_rates":{"host@example.org":180},"org_rates":{"example.org":120}}'
    )
    rates = load_config().costs
    assert rates.person_rates == {"host@example.org": 180}
    assert rates.org_rates == {"example.org": 120}
    assert AppConfig(costs={"org_rates": {"Example.Org": 80}}).costs.org_rates == {
        "example.org": 80
    }


@pytest.mark.parametrize(
    "invalid",
    [
        "costs: [",
        "costs: {default_rate: invalid}",
        "costs: {default_rate: .nan}",
        "costs: {default_rate: true}",
        "costs: {person_rates: {host@example.org: -44}}",
        "costs: {org_rates: {example.org: .inf}}",
    ],
)
def test_invalid_file_does_not_silently_use_defaults(config_path, invalid):
    config_path.write_text(invalid, encoding="utf-8")
    with pytest.raises(ValueError, match="config") as error:
        load_config()
    assert "host@example.org" not in str(error.value)


@pytest.mark.parametrize("rate", ["nan", "inf", "-44"])
def test_invalid_override_stops_before_calendar_access(config_path, monkeypatch, rate):
    factory = Mock()
    monkeypatch.setattr(cli, "create_graph_client", factory)
    result = CliRunner().invoke(cli.app, ["analyze", "--rate", rate])
    factory.assert_not_called()
    assert result.exit_code == 2
    assert "--rate" in Text.from_ansi(result.output).plain


@pytest.mark.parametrize(
    "rate, total, hourly",
    [("80", "$190.00", "$380.00"), ("0", "$150.00", "$300.00")],
)
def test_offline_analysis_applies_rate_only_as_fallback(
    config_path, tmp_path, monkeypatch, rate, total, hourly
):
    config_path.write_text(YAML, encoding="utf-8")
    event = Event(
        id="offline",
        subject="Offline",
        start=DateTimeTimeZone(date_time="2026-10-01T09:00:00"),
        end=DateTimeTimeZone(date_time="2026-10-01T09:30:00"),
        organizer=Recipient(email_address=EmailAddress(address="host@example.org")),
        attendees=[
            Attendee(email_address=EmailAddress(address="HOST@example.org")),
            Attendee(email_address=EmailAddress(address="peer@example.org")),
            Attendee(email_address=EmailAddress(address="other@example.net")),
            Attendee(status=ResponseStatus(response=ResponseType.Declined)),
        ],
    )
    meeting = GraphMeetingClient(client_id="offline")._parse_event(event)
    factory = Mock()
    factory.return_value.get_meetings = AsyncMock(return_value=[meeting])
    monkeypatch.setattr(cli, "create_graph_client", factory)
    path = tmp_path / "report.csv"
    args = ["analyze", "--start", "2026-10-01", "--end", "2026-10-02", "--rate", rate]
    result = CliRunner().invoke(cli.app, [*args, "--export", str(path)])

    assert result.exit_code == 0, result.output
    factory.assert_called_once_with(client_id="offline-client", tenant_id="offline-tenant")
    factory.return_value.get_meetings.assert_awaited_once_with(
        datetime(2026, 10, 1), datetime(2026, 10, 2)
    )
    # Half an hour at the person, domain and overridden default rates.
    with path.open(newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["Total Cost"] == total
    assert row["Cost per Hour"] == hourly
    assert row["Attendees"] == "3"
