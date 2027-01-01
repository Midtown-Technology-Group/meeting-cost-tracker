"""
Cost calculation engine for meetings.
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .config import CostRates
from .graph_client import Meeting, MeetingAttendee


@dataclass
class MeetingCost:
    """Calculated cost for a meeting."""
    meeting: Meeting
    total_cost: float
    duration_hours: float
    attendee_count: int
    cost_breakdown: Dict[str, float]  # email or meeting-local label -> cost
    unassigned_attendees: List[str]  # Participants without rates
    
    @property
    def cost_per_hour(self) -> float:
        """Calculate hourly cost rate for this meeting."""
        if self.duration_hours > 0:
            return self.total_cost / self.duration_hours
        return 0.0
    
    @property
    def cost_per_attendee_hour(self) -> float:
        """Calculate cost per attendee-hour."""
        attendee_hours = self.duration_hours * self.attendee_count
        if attendee_hours > 0:
            return self.total_cost / attendee_hours
        return 0.0


@dataclass
class CostAnalytics:
    """Aggregated cost analytics."""
    total_cost: float
    total_meetings: int
    total_meeting_hours: float
    total_attendee_hours: float
    average_meeting_cost: float
    average_meeting_duration: float  # hours
    average_attendees_per_meeting: float
    most_expensive_meetings: List[MeetingCost]
    top_attendees_by_cost: List[Tuple[str, float, int]]  # (email, total_cost, meeting_count)
    cost_by_day: Dict[str, float]  # date -> cost
    cost_by_org: Dict[str, float]  # domain -> cost
    potential_savings_30min: float  # If all meetings were 30 min
    potential_savings_15min: float  # If all meetings were 15 min shorter


class CostCalculator:
    """Calculate meeting costs based on configured rates."""
    
    def __init__(self, rates: CostRates):
        self.rates = rates
    
    def get_rate_for_attendee(self, attendee: MeetingAttendee) -> float:
        """Prefer a person rate, then the email domain, then the default."""
        email = attendee.normalized_email
        if email and email in self.rates.person_rates:
            return self.rates.person_rates[email]
        if "@" in email:
            domain = email.rsplit("@", 1)[1]
            return self.rates.org_rates.get(domain, self.rates.default_rate)
        return self.rates.default_rate

    @staticmethod
    def _participants(meeting: Meeting) -> dict[str, MeetingAttendee]:
        """Include the organizer once and ignore declines before matching addresses."""
        participants = {}
        if meeting.organizer:
            participants[meeting.organizer.normalized_email or "organizer"] = meeting.organizer

        for index, attendee in enumerate(meeting.attendees, start=1):
            if (attendee.response_status or "").lower() == "declined":
                continue
            email = attendee.normalized_email
            if email:
                participants.setdefault(email, attendee)
            else:
                # Display names must neither merge people nor supply an email domain.
                name = attendee.name if attendee.name and "@" not in attendee.name else "attendee"
                participants[f"{name} (#{index})"] = attendee
        return participants

    def calculate_meeting_cost(self, meeting: Meeting) -> MeetingCost:
        """Calculate cost and participant time from the same set of people."""
        duration_hours = meeting.duration_minutes / 60
        participants = self._participants(meeting)
        cost_breakdown = {}
        unassigned = []
        for label, participant in participants.items():
            rate = self.get_rate_for_attendee(participant)
            if rate:
                cost_breakdown[label] = rate * duration_hours
            else:
                unassigned.append(label)

        return MeetingCost(
            meeting=meeting,
            total_cost=sum(cost_breakdown.values(), 0.0),
            duration_hours=duration_hours,
            attendee_count=len(participants),
            cost_breakdown=cost_breakdown,
            unassigned_attendees=unassigned,
        )

    def calculate_analytics(self, meeting_costs: List[MeetingCost]) -> CostAnalytics:
        """Calculate aggregated analytics from meeting costs."""
        if not meeting_costs:
            return CostAnalytics(
                total_cost=0.0,
                total_meetings=0,
                total_meeting_hours=0.0,
                total_attendee_hours=0.0,
                average_meeting_cost=0.0,
                average_meeting_duration=0.0,
                average_attendees_per_meeting=0.0,
                most_expensive_meetings=[],
                top_attendees_by_cost=[],
                cost_by_day={},
                cost_by_org={},
                potential_savings_30min=0.0,
                potential_savings_15min=0.0,
            )
        
        total_cost = sum(mc.total_cost for mc in meeting_costs)
        total_meetings = len(meeting_costs)
        total_meeting_hours = sum(mc.duration_hours for mc in meeting_costs)
        total_attendee_hours = sum(
            mc.duration_hours * mc.attendee_count for mc in meeting_costs
        )
        
        # Sort by cost for most expensive
        sorted_by_cost = sorted(meeting_costs, key=lambda x: x.total_cost, reverse=True)
        most_expensive = sorted_by_cost[:10]  # Top 10
        
        # Only an email address can identify a participant across meetings.
        attendee_costs: dict[str, tuple[float, int]] = {}
        cost_by_org: dict[str, float] = {}
        for number, mc in enumerate(meeting_costs, start=1):
            for label, cost in mc.cost_breakdown.items():
                if "@" in label:
                    domain = label.rsplit("@", 1)[1]
                    cost_by_org[domain] = cost_by_org.get(domain, 0.0) + cost
                else:
                    label = f"{label} (meeting {number})"
                current = attendee_costs.get(label, (0.0, 0))
                attendee_costs[label] = (current[0] + cost, current[1] + 1)
        
        top_attendees = sorted(
            [(email, cost, count) for email, (cost, count) in attendee_costs.items()],
            key=lambda x: x[1],
            reverse=True,
        )[:10]  # Top 10
        
        # Cost by day
        cost_by_day: Dict[str, float] = {}
        for mc in meeting_costs:
            day = mc.meeting.start_time.strftime("%Y-%m-%d")
            cost_by_day[day] = cost_by_day.get(day, 0.0) + mc.total_cost
        
        # Potential savings calculations
        potential_savings_30min = 0.0
        potential_savings_15min = 0.0
        
        for mc in meeting_costs:
            duration = mc.duration_hours
            cost_per_hour = mc.cost_per_hour
            
            # If meeting > 30 min, what if it was 30 min?
            if duration > 0.5:
                time_saved = duration - 0.5
                potential_savings_30min += cost_per_hour * time_saved
            
            # If meeting > 15 min, what if it was 15 min shorter?
            if duration > 0.25:
                time_saved = 0.25  # 15 minutes
                potential_savings_15min += cost_per_hour * time_saved
        
        return CostAnalytics(
            total_cost=total_cost,
            total_meetings=total_meetings,
            total_meeting_hours=total_meeting_hours,
            total_attendee_hours=total_attendee_hours,
            average_meeting_cost=total_cost / total_meetings,
            average_meeting_duration=total_meeting_hours / total_meetings,
            average_attendees_per_meeting=sum(mc.attendee_count for mc in meeting_costs) / total_meetings,
            most_expensive_meetings=most_expensive,
            top_attendees_by_cost=top_attendees,
            cost_by_day=cost_by_day,
            cost_by_org=cost_by_org,
            potential_savings_30min=potential_savings_30min,
            potential_savings_15min=potential_savings_15min,
        )
