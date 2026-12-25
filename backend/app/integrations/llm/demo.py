"""Deterministic simulated AI for demo mode. Always labelled as simulated, never as Gemini."""

from typing import Any, TypeVar

from pydantic import BaseModel

from app.integrations.llm.base import LLMResult, Tool

T = TypeVar("T", bound=BaseModel)

INDUSTRY_NOTES: dict[str, tuple[str, list[str], list[str]]] = {
    "SaaS": ("Growth efficiency and net revenue retention usually drive buying decisions.",
             ["May be under pressure to grow pipeline without adding headcount",
              "Could have customer data split across several tools"],
             ["Reps may lose time on manual CRM updates", "Lead response times may be slow"]),
    "Fintech": ("Compliance, auditability and trust usually shape every vendor decision.",
                ["May need audit trails for customer data changes", "Could face long security reviews"],
                ["Manual onboarding checks may slow down sales", "Reporting may rely on spreadsheets"]),
    "Healthcare": ("Privacy requirements and long buying cycles are typical.",
                   ["May need strict access controls", "Could have many stakeholders per purchase"],
                   ["Coordinating large buying groups may be difficult", "Contact data may go stale quickly"]),
    "Cybersecurity": ("Buyers usually expect technical depth and proof.",
                      ["May compete in a crowded market", "Could need sharper account prioritisation"],
                      ["Outbound may be hard to personalise at scale", "Intent data may not reach reps in time"]),
}
DEFAULT_NOTES = ("Buyers in this industry usually look for measurable efficiency gains.",
                 ["May be modernising older processes", "Could have limited revenue operations capacity"],
                 ["Teams may re-enter the same data in several systems", "Follow-up may be inconsistent"])


class DemoProvider:
    name = "demo"
    model = "simulated-v1"

    def generate(self, operation: str, context: dict[str, Any], schema: type[T], *,
                 grounded: bool = False, tools: list[Tool] | None = None) -> LLMResult[T]:
        payload = getattr(self, f"_{operation}")(context)
        return LLMResult(schema.model_validate(payload), self.name, self.model)

    def _research(self, c: dict[str, Any]) -> dict[str, Any]:
        company, industry = c["company_name"], c.get("industry") or "Unknown"
        product = c.get("product") or "the product"
        analysis, challenges, pains = INDUSTRY_NOTES.get(industry, DEFAULT_NOTES)
        account = c.get("account") or {}
        facts = [{"statement": f"{label}: {value}", "source": "workspace", "evidence": "medium"}
                 for label, value in (("Industry", c.get("industry")), ("Website", c.get("website")),
                                      ("Company size band", account.get("company_size")),
                                      ("Country", account.get("country"))) if value]
        signals = [{"signal_type": s["signal_type"], "description": s["description"], "source": "workspace",
                    "confidence": s["confidence"]} for s in c.get("signals", [])
                   if s["signal_type"] in ("funding", "expansion", "hiring", "leadership_change", "product_launch")][:5]
        fit = "high" if c.get("target_industry") else "medium" if industry != "Unknown" else "low"
        role = c.get("contact_title")
        return {
            "company_overview": f"{company} is recorded in this workspace"
                                + (f" as a {industry} company." if industry != "Unknown" else ". Its industry is Unknown.")
                                + " Demo mode does not look up public sources.",
            "industry_analysis": analysis, "products_and_services": ["Unknown"],
            "target_customers": ["Unknown"], "verified_facts": facts, "business_challenges": challenges,
            "pain_points": pains, "buying_signals": signals,
            "decision_maker_roles": list(dict.fromkeys(filter(None, [role, "VP of Sales", "Head of Revenue Operations", "Chief Revenue Officer"])))[:4],
            "product_fit_rating": fit,
            "product_fit_analysis": f"{product} could be a {fit} fit, based on the industry and company data in this workspace.",
            "recommended_approach": "Lead with the recorded buying signal and ask how the team handles it today." if signals
                                    else "Start with a short discovery question about manual sales work before presenting the product.",
            "outreach_suggestions": [f"Ask how {company} prioritises inbound leads today",
                                     "Offer a short walkthrough using their own process as the example"],
            "discovery_questions": ["How do leads reach your sales team today?", "Which CRM updates are still manual?",
                                    "How do you decide which accounts to contact first?", "Who else is involved in choosing a new tool?"],
        }

    def _outreach(self, c: dict[str, Any]) -> dict[str, Any]:
        first, company = c.get("first_name") or "there", c.get("company_name") or "your company"
        product, cta = c.get("product") or "our product", c.get("call_to_action") or "Would a 20-minute call next week be useful?"
        pains = c.get("pain_points") or DEFAULT_NOTES[2]
        tone, length, kind = c.get("tone", "professional"), c.get("length", "medium"), c.get("draft_type", "cold_email")
        greeting = {"friendly": f"Hi {first},", "concise": f"{first},"}.get(tone, f"Hello {first},")
        signal = (c.get("signals") or [{}])[0].get("signal_type", "").replace("_", " ")
        openers = [f"I am reaching out because {company} looks like a team that depends on well-run sales operations.",
                   f"I have a question about how {company} manages its sales process.",
                   f"I am writing to you as {c.get('job_title') or 'a leader'} at {company}."]
        if signal:
            openers[0] = f"I noted a recent {signal} at {company} and wanted to get in touch."
        out = []
        for i in range(c.get("variations", 2)):
            pain = pains[i % len(pains)].rstrip(".")
            pain_line = f"Teams in a similar position often tell us this matters: {pain[0].lower()}{pain[1:]}."
            value = f"{product[0].upper()}{product[1:]} is designed to reduce that manual work."
            middle = [openers[i % 3], pain_line, value]
            if length == "long":
                middle.append("I can share how the setup works, what data it needs, and where it may not be a fit.")
            if length == "short" or tone == "concise":
                middle = [openers[i % 3], value]
            body = self._layout(kind, greeting, middle, cta, company)
            subjects = [f"{company}: a question about sales operations", f"Idea for {company}", f"{first}, a quick question"]
            out.append({"subject": subjects[i % 3] if "email" in kind or kind == "proposal" else "",
                        "introduction": openers[i % 3], "pain_point": pain_line,
                        "value_proposition": value, "call_to_action": cta, "body": body})
        return {"variations": out}

    @staticmethod
    def _layout(kind: str, greeting: str, middle: list[str], cta: str, company: str) -> str:
        if kind == "linkedin_message":
            return f"{greeting} {middle[0]} {cta}"
        if kind == "discovery_script":
            return "\n".join(["Opening", middle[0], "", "Questions", "1. How do you handle this today?",
                              "2. What happens when it goes wrong?", "3. What would a good outcome look like?", "", "Close", cta])
        if kind in ("meeting_notes", "account_summary", "crm_note"):
            heading = {"meeting_notes": "Meeting preparation", "account_summary": "Account summary", "crm_note": "CRM note"}[kind]
            return "\n".join([f"{heading}: {company}", "", *[f"- {m}" for m in middle], f"- Next step: {cta}"])
        if kind == "proposal":
            return "\n\n".join([f"Proposal for {company}", "Situation\n" + " ".join(middle[:2]), "Approach\n" + middle[-1],
                                "Scope, pricing and timeline\nTo be agreed after discovery.", "Next step\n" + cta])
        prefix = ["I wanted to follow up on my earlier note."] if kind == "follow_up_email" else []
        return "\n\n".join([greeting, *prefix, *middle, cta, "Best regards"])

    def _score_explanation(self, c: dict[str, Any]) -> dict[str, Any]:
        factors = c["factors"]
        up = [f"{f['label']}: {f['reason']}" for f in factors if f["points"] >= 0.6 * f["max_points"]]
        down = [f"{f['label']}: {f['reason']}" for f in factors if f["points"] < 0.4 * f["max_points"]]
        best = max(factors, key=lambda f: f["points"])
        return {"summary": f"{c['name']} scored {c['score']} out of 100 ({c['classification']}). "
                           f"The largest contribution is {best['label'].lower()} with {best['points']} of {best['max_points']} points.",
                "increased_by": up, "held_back_by": down, "next_action": c["recommendation"]}

    def _next_step(self, c: dict[str, Any]) -> dict[str, Any]:
        steps = {"new_lead": "Send a first message and confirm the right contact",
                 "contacted": "Follow up and offer two time slots for a short call",
                 "qualified": "Book a discovery call with the main stakeholder",
                 "discovery": "Summarise the findings and agree the success criteria",
                 "proposal": "Review the proposal together and record open objections",
                 "negotiation": "Confirm the approval process and the target signature date",
                 "closed_won": "Hand over to onboarding and schedule a kickoff",
                 "closed_lost": "Record the loss reason and set a reminder to check in later"}
        idle = c.get("days_since_activity")
        why = f"The deal is in {c['stage'].replace('_', ' ')}" + (f" with no activity for {idle} days." if idle and idle > 7 else ".")
        return {"next_action": steps[c["stage"]], "rationale": why}
