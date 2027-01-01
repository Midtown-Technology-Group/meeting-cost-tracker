# Meeting Cost Tracker

Estimate Microsoft Teams meeting costs from scheduled participant time and hourly rates.

## Installation

```bash
pip install meeting-cost-tracker
```

## Quick Start

Set your own Microsoft Graph client ID in the configuration below before running analysis.

```bash
# Analyze last 4 weeks
mct analyze --weeks 4

# Custom date range
mct analyze --start 2026-01-01 --end 2026-01-31

# Override default rate
mct analyze --weeks 2 --rate 150

# Export to Excel
mct analyze --weeks 4 --export report.xlsx

# Show savings opportunities
mct analyze --weeks 4 --savings
```

## Configuration

Create `~/.meeting-cost-tracker/config.yaml` and keep it private.

```yaml
client_id: "your-client-id"  # Required for calendar access
tenant_id: "common"         # Default for multi-tenant use
costs:
  default_rate: 100.0  # Default hourly rate
  
  # Per-person rates
  person_rates:
    john.smith@company.com: 150.0
    jane.doe@company.com: 200.0
  
  # Organization rates (by email domain)
  org_rates:
    company.com: 125.0
    client.com: 150.0
```

The calculator matches email addresses and domains case-insensitively. A person rate
takes priority over a domain rate, then the default applies. `--rate` overrides only
the default. Rates must be finite and nonnegative. A zero rate counts time without
adding cost. Calendar events supply no job role, so `role_rates` do not affect estimates.
Keep `mct config` output private because it lists individual rates.

## Features

- 📊 **Cost Analysis**: Estimates meeting costs from duration and participant rates
- 🔍 **Microsoft Graph Integration**: Pulls calendar data from your Outlook/Teams
- 💰 **Flexible Cost Models**: Per-person, organization and default rates
- 📈 **Analytics**: Top expensive meetings, attendees by cost, daily trends
- 💡 **Savings Analysis**: "What if meetings were 30 min or 15 min shorter?"
- 📤 **Export**: CSV or Excel with charts
- 🔒 **Privacy**: Only accesses your calendar, no data leaves your machine

## Cost Calculation

`Meeting Cost = Duration (hours) × Sum of participant hourly rates`

Count the organizer and each non-declining invitee once per email address. Each
entry without an address counts separately at the default rate. These estimates
use invitations and responses, so actual attendance can differ.

A 60-minute meeting with 8 people, including the organizer, at $150/hr costs **$1,200**.

## License

AGPL-3.0

## Windows MSI

Tagged releases build a per-machine Windows MSI that installs `mct.exe` under `Program Files` and adds that install directory to the system PATH. Installing or uninstalling the MSI requires an elevated prompt.
