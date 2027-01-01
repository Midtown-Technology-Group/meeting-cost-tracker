"""Scheduled meetings and invitations shared by calendar readers and cost calculations."""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class MeetingAttendee:
    """Represents a meeting attendee."""

    email: str | None
    name: str | None
    response_status: str  # accepted, tentative, declined, none
    is_organizer: bool = False
    is_optional: bool = False

    @property
    def normalized_email(self) -> str:
        """Use the same address for matching participants and hourly rates."""
        return (self.email or "").strip().lower()


@dataclass
class Meeting:
    """Represents a calendar meeting."""

    id: str
    subject: str
    start_time: datetime
    end_time: datetime
    duration_minutes: float
    organizer: MeetingAttendee | None
    attendees: list[MeetingAttendee]
    is_recurring: bool
    location: str | None
    is_online_meeting: bool
