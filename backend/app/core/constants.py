"""Allowlisted vocabulary shared by validation, scoring, automations and the UI."""

ROLES = ("admin", "sales_manager", "account_executive", "bdr")
LEAD_STATUSES = ("new", "contacted", "qualified", "nurture", "converted", "disqualified")
LEAD_SOURCES = (
    "website", "referral", "linkedin", "event", "cold_outbound", "content", "partner",
    "csv_import", "json_import", "rest_api", "webhook", "hubspot", "manual",
)
COMPANY_SIZES = ("1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5000+")
REVENUE_RANGES = ("<$1M", "$1M-$10M", "$10M-$50M", "$50M-$100M", "$100M-$500M", "$500M+")
INDUSTRIES = (
    "SaaS", "Fintech", "Healthcare", "E-commerce", "Manufacturing", "Logistics",
    "Cybersecurity", "Education", "Media", "Energy", "Professional Services", "Real Estate",
)
SIGNAL_TYPES = (
    "funding", "expansion", "hiring", "leadership_change", "product_launch",
    "form_submission", "demo_request", "content_download", "repeated_engagement", "crm_change",
)
HIGH_INTENT_SIGNALS = ("demo_request", "funding", "form_submission")
STAGES = (
    "new_lead", "contacted", "qualified", "discovery", "proposal", "negotiation",
    "closed_won", "closed_lost",
)
STAGE_PROBABILITY = {
    "new_lead": 5, "contacted": 10, "qualified": 25, "discovery": 40, "proposal": 60,
    "negotiation": 80, "closed_won": 100, "closed_lost": 0,
}
DRAFT_TYPES = (
    "cold_email", "follow_up_email", "linkedin_message", "discovery_script",
    "meeting_notes", "proposal", "account_summary", "crm_note",
)
TONES = ("professional", "friendly", "concise", "consultative")
CURRENCIES = ("USD", "EUR", "GBP", "INR", "AED")
