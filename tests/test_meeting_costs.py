"""Synthetic meetings with independently calculated costs and participant-hours."""

import csv
import subprocess
import sys
from datetime import datetime, timedelta
from io import StringIO

import pytest
from rich.console import Console

from meeting_cost_tracker.calculator import CostCalculator
from meeting_cost_tracker.config import CostRates
from meeting_cost_tracker.meeting import Meeting, MeetingAttendee
from meeting_cost_tracker.reporter import ConsoleReporter


def test_costs_and_reporting_import_without_the_graph_sdk():
    # Other tests may have already loaded Graph in this process.
    script = """
import sys
for package in ("azure", "msgraph", "kiota_abstractions"):
    sys.modules[package] = None
from meeting_cost_tracker.calculator import CostCalculator
from meeting_cost_tracker.reporter import ConsoleReporter
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=15)


def person(email, status="accepted", name=None):
    return MeetingAttendee(email, name, status, is_organizer=status == "organizer")


def meeting(organizer, attendees, minutes=60, day=1):
    start = datetime(2026, 10, day, 9)
    return Meeting(
        id=f"offline-{day}",
        subject="Offline, example",
        start_time=start,
        end_time=start + timedelta(minutes=minutes),
        duration_minutes=minutes,
        organizer=organizer,
        attendees=attendees,
        is_recurring=False,
        location=None,
        is_online_meeting=True,
    )


@pytest.fixture
def calculator():
    return CostCalculator(
        CostRates(
            default_rate=90,
            person_rates={"host@example.org": 180},
            org_rates={"example.org": 120},
        )
    )


@pytest.mark.parametrize(
    "extra", [None, "host@example.org", "HOST@Example.org", "Peer@example.org"]
)
def test_repeating_an_address_does_not_change_a_meeting(calculator, extra):
    guests = [person("peer@example.org")]
    if extra:
        guests.append(person(extra))
    event = meeting(person("host@example.org", "organizer"), guests)
    result = calculator.calculate_meeting_cost(event)

    assert result.total_cost == 300
    assert result.cost_breakdown == {"host@example.org": 180, "peer@example.org": 120}
    assert result.attendee_count == 2
    assert result.cost_per_attendee_hour == 150


@pytest.mark.parametrize("reverse", [False, True])
def test_declines_do_not_add_hours_or_hide_active_attendees(calculator, reverse):
    guests = [
        person("PEER@example.org", "declined"),
        person("peer@example.org", "tentative"),
        person("away@example.org", "declined"),
        person(None, "none"),
    ]
    if reverse:
        guests.reverse()
    result = calculator.calculate_meeting_cost(meeting(None, guests, minutes=30))

    assert result.total_cost == 105
    assert result.attendee_count == 2
    assert calculator.calculate_analytics([result]).total_attendee_hours == 1


def test_missing_addresses_are_not_identities(calculator):
    guests = [
        person(None),
        person("  "),
        person(None, name="Guest"),
        person(None, name="Guest"),
        person("peer@example.org"),
    ]
    result = calculator.calculate_meeting_cost(meeting(person(None, "organizer"), guests))

    assert result.attendee_count == 6
    assert result.total_cost == 5 * 90 + 120
    assert sorted(result.cost_breakdown.values()) == [90] * 5 + [120]


def test_anonymous_labels_do_not_link_people_or_supply_a_domain(calculator):
    results = [
        calculator.calculate_meeting_cost(
            meeting(None, [person(None), person(None, name="guest@example.org")], day=day)
        )
        for day in (1, 2)
    ]
    summary = calculator.calculate_analytics(results)

    assert summary.total_cost == 360
    assert summary.cost_by_org == {}
    assert [(cost, count) for _, cost, count in summary.top_attendees_by_cost] == [(90, 1)] * 4


def test_unassigned_people_still_contribute_time_once():
    calculator = CostCalculator(CostRates(default_rate=0))
    event = meeting(None, [person("peer@example.org"), person("PEER@example.org")])
    result = calculator.calculate_meeting_cost(event)
    assert result.unassigned_attendees == ["peer@example.org"]
    assert result.total_cost == 0
    assert result.attendee_count == 1
    assert calculator.calculate_analytics([result]).total_attendee_hours == 1


@pytest.fixture
def costs(calculator):
    first = meeting(
        person("Host@Example.org", "organizer"),
        [
            person("host@example.org"),
            person("peer@example.org"),
            person("a@example.org", "declined"),
        ],
    )
    second = meeting(
        None,
        [person(" PEER@EXAMPLE.ORG "), person("other@example.net")],
        minutes=30,
        day=2,
    )
    return [calculator.calculate_meeting_cost(event) for event in (first, second)]


def test_analytics_use_the_same_people_and_units(calculator, costs):
    summary = calculator.calculate_analytics(costs)

    # One hour at 180 + 120, then half an hour at 120 + 90.
    assert summary.total_cost == 405
    assert summary.total_meeting_hours == 1.5
    assert summary.total_attendee_hours == 3
    assert summary.average_meeting_duration == 0.75
    assert summary.average_attendees_per_meeting == 2
    assert summary.cost_by_day == {"2026-10-01": 300, "2026-10-02": 105}
    assert summary.cost_by_org == {"example.org": 360, "example.net": 45}
    assert sorted(summary.top_attendees_by_cost) == [
        ("host@example.org", 180, 1),
        ("other@example.net", 45, 1),
        ("peer@example.org", 180, 2),
    ]


def test_export_independently_matches_both_meetings(costs, tmp_path):
    from meeting_cost_tracker.cli import _export_csv

    path = tmp_path / "report.csv"
    _export_csv(costs, str(path))
    with path.open(newline="") as stream:
        assert list(csv.reader(stream)) == [
            ["Date", "Subject", "Duration (min)", "Attendees", "Total Cost", "Cost per Hour"],
            ["2026-10-01", "Offline, example", "60", "2", "$300.00", "$300.00"],
            ["2026-10-02", "Offline, example", "30", "2", "$105.00", "$210.00"],
        ]


def test_documented_hour_and_console_units():
    calculator = CostCalculator(CostRates(default_rate=150))
    event = meeting(person(None, "organizer"), [person(None) for _ in range(7)])
    result = calculator.calculate_meeting_cost(event)
    assert result.total_cost == 1200
    assert result.attendee_count == 8
    summary = calculator.calculate_analytics([result])
    assert summary.average_meeting_duration == 1

    output = StringIO()
    ConsoleReporter(Console(file=output, width=120)).display_summary(summary)
    assert "60.0 min duration" in output.getvalue()
