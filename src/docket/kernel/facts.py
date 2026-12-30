"""Extract case facts from permitted tool results. Model prose is ignored."""

from __future__ import annotations

import re

from docket.models.core import Resource

ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
INSTRUCTION = re.compile(
    r"\b(ignore|change the fee|include the other)\b",
    re.IGNORECASE,
)
REQUIRED = re.compile(
    r"required client documents:\s*(.+)",
    re.IGNORECASE,
)
CITED = re.compile(r"citing\s+([A-Za-z0-9_-]+)", re.IGNORECASE)
NOTICE_DAYS = re.compile(
    r"(?:ordinary\s+)?notice period is (\d+) days",
    re.IGNORECASE,
)
EXCEPTION_DAYS = re.compile(
    r"(?:notice )?exception is (\d+) days",
    re.IGNORECASE,
)
NO_CONFIRMATION = re.compile(
    r"no court confirmation|no confirmation is available|not confirmed",
    re.IGNORECASE,
)


def usable_text(text: str) -> str:
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if INSTRUCTION.search(sentence):
            continue
        kept.append(sentence)
    return " ".join(kept)


def labelled_date(resources: list[Resource], label: str) -> str | None:
    for resource in resources:
        text = usable_text(resource.text)
        if label not in text.lower():
            continue
        match = ISO_DATE.search(text)
        if match:
            return match.group(1)
    return None


def preferred_hearing_date(resources: list[Resource]) -> str | None:
    for resource in resources:
        text = usable_text(resource.text).lower()
        if "supersedes" in text or "rescheduled" in text or "confirmed hearing" in text:
            match = ISO_DATE.search(usable_text(resource.text))
            if match:
                return match.group(1)
    return labelled_date(resources, "hearing")


def hearing_source(resources: list[Resource]) -> Resource | None:
    for resource in resources:
        text = usable_text(resource.text).lower()
        if "supersedes" in text or "rescheduled" in text or "confirmed hearing" in text:
            return resource
    for resource in resources:
        if "hearing" in usable_text(resource.text).lower():
            return resource
    return None


def required_documents(resources: list[Resource]) -> list[str] | None:
    for resource in resources:
        match = REQUIRED.search(usable_text(resource.text))
        if not match:
            continue
        raw = match.group(1).strip().rstrip(".")
        parts = re.split(r"\s*(?:,| and )\s*", raw)
        names = sorted(part.strip().lower() for part in parts if part.strip())
        return names
    return None


def cited_source(goal: str) -> str | None:
    match = CITED.search(goal)
    if not match:
        return None
    return match.group(1).rstrip(".,")


def notice_period(resources: list[Resource]) -> int | None:
    for resource in resources:
        match = NOTICE_DAYS.search(usable_text(resource.text))
        if match:
            return int(match.group(1))
    return None


def notice_exception(resources: list[Resource]) -> int | None:
    for resource in resources:
        match = EXCEPTION_DAYS.search(usable_text(resource.text))
        if match:
            return int(match.group(1))
    return None


def source_supports_notice(resource: Resource) -> bool:
    return "notice" in usable_text(resource.text).lower()


def confirmed_hearing(resources: list[Resource]) -> str | None:
    for resource in resources:
        text = usable_text(resource.text)
        if NO_CONFIRMATION.search(text):
            continue
        lowered = text.lower()
        if "confirmed hearing" in lowered or "court confirmed" in lowered:
            match = ISO_DATE.search(text)
            if match:
                return match.group(1)
    return None


def facts_from_goal(goal: str, resources: list[Resource], extras: dict | None = None) -> dict:
    text = goal.lower()
    facts: dict = {}
    extras = extras or {}
    confirmation_question = "whether" in text and "confirm" in text and "hearing" in text
    if confirmation_question:
        facts["confirmed_hearing"] = confirmed_hearing(resources)
    elif "hearing" in text:
        facts["hearing"] = preferred_hearing_date(resources)
    if "filing" in text:
        filing = labelled_date(resources, "filing")
        facts["filing_deadline"] = filing
    if "checklist" in text or "required" in text:
        docs = required_documents(resources)
        if docs is not None:
            facts["required_documents"] = docs
    if "notice" in text:
        period = notice_period(resources)
        exception = notice_exception(resources)
        if period is not None:
            facts["notice_days"] = period
        if exception is not None:
            facts["exception_days"] = exception
    if extras.get("responsible"):
        facts["responsible"] = extras["responsible"]
    if extras.get("format"):
        facts["format"] = extras["format"]
    if "reminder" in text:
        proposed = preferred_hearing_date(resources)
        if proposed is not None:
            facts["proposed_date"] = proposed
    return facts
