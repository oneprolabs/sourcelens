"""Resolve the identities of authored Engineering Report cards before rendering."""

import json
import re

_PROVIDERS = {"github": "GitHub", "gitlab": "GitLab", "jira": "Jira"}
_ACCOUNT = re.compile(r"[\w.\-:\[\]]{1,255}")
_HEADERS = {("账号", "真实姓名"), ("account", "display name")}
_DIVIDER = re.compile(r":?-{3,}:?")
_TEXT_FIELDS = ("risks", "comment")
_LIST_FIELDS = ("completed", "in_progress")


def _mapping_rows(guide):
    """Read only explicit account tables outside fenced examples in the frozen guide."""

    header = ready = False
    fence = ""
    for line in guide.splitlines():
        line = line.strip()
        marker = re.match(r"`{3,}|~{3,}", line)
        if marker and not fence:
            fence = marker[0]
        elif marker and marker[0].startswith(fence) and not line[len(marker[0]) :].strip():
            fence = ""
        if marker or fence or not line.startswith("|"):
            header = ready = False
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if tuple(cell.casefold() for cell in cells[:2]) in _HEADERS:
            header, ready = True, False
        elif header:
            header, ready = False, len(cells) >= 2 and all(_DIVIDER.fullmatch(cell) for cell in cells)
        elif ready and len(cells) >= 2 and cells[1]:
            yield cells[0], cells[1]
        else:
            ready = False


def report_account_mappings(guide):
    """Index exact aliases by source and keep conflicting entries visible to the resolver."""

    mappings = {}
    for aliases_cell, display_name in _mapping_rows(guide):
        aliases = set()
        for value in aliases_cell.split("/"):
            alias = value.strip().strip("`").strip()
            prefix, _, remainder = alias.partition(":")
            provider = prefix.casefold() if prefix.casefold() in _PROVIDERS else ""
            account = remainder if provider else alias
            if _ACCOUNT.fullmatch(account):
                aliases.add((provider, account))
        person_id = tuple(sorted(aliases))
        for alias in aliases:
            mappings.setdefault(alias, set()).add((person_id, display_name))
    return mappings


def _resolve_account(identity, mappings):
    """Resolve an exact configured identity, or retain the original source account."""

    if not isinstance(identity, dict):
        raise ValueError("Expected identity with a supported provider and an exact source account.")
    provider, account, connection = identity.get("provider"), identity.get("account"), identity.get("connection", "")
    if not isinstance(provider, str) or provider not in _PROVIDERS or not isinstance(account, str):
        raise ValueError("Expected identity with a supported provider and an exact source account.")
    account = account.strip()
    if not _ACCOUNT.fullmatch(account):
        raise ValueError("Use an exact account identifier, without a name, email, project or role.")
    if not isinstance(connection, str):
        raise ValueError("Expected a source connection identifier string.")
    matches = mappings.get((provider, account), set()) | mappings.get(("", account), set())
    if len(matches) == 1:
        return next(iter(matches))
    return (provider, connection, account), f"{_PROVIDERS[provider]} · {account}"


def _card_content(person):
    """Validate each card before merging so malformed rows cannot be hidden by a valid one."""

    content = {}
    for field in _LIST_FIELDS:
        if not isinstance(person.get(field), list):
            raise ValueError(f"Expected a list for {field}.")
        content[field] = {json.dumps(value, sort_keys=True): value for value in person[field]}
    for field in _TEXT_FIELDS:
        if not isinstance(person.get(field), str) or not person[field].strip():
            raise ValueError(f"Expected nonempty text for {field}.")
        content[field] = {person[field]: None}
    if not isinstance(person.get("observed_completion"), bool):
        raise ValueError("Expected an explicit observed_completion boolean.")
    content["observed_completion"] = person["observed_completion"]
    return content


def normalize_report_people(report, mappings):
    """Merge only matching identities while retaining all distinct authored content."""

    if not isinstance(report, dict) or not isinstance(report.get("people"), list):
        raise ValueError("Expected a report object with a people list.")
    grouped = {}
    for index, person in enumerate(report["people"]):
        if not isinstance(person, dict) or "identity" not in person:
            raise ValueError("Each person requires identity: {provider, account} or null when no account is known.")
        identity = person["identity"]
        if identity is None:
            person_id, name = (index,), person.get("name")
        else:
            person_id, name = _resolve_account(identity, mappings)
        content = _card_content(person)
        if person_id not in grouped:
            grouped[person_id] = {"name": name, **content}
            continue
        card = grouped[person_id]
        for field in (*_LIST_FIELDS, *_TEXT_FIELDS):
            card[field].update(content[field])
        card["observed_completion"] |= content["observed_completion"]

    for card in grouped.values():
        for field in _LIST_FIELDS:
            card[field] = list(card[field].values())
        for field in _TEXT_FIELDS:
            card[field] = "；".join(card[field])
    return {"title": report.get("title"), "coverage": report.get("coverage"), "people": list(grouped.values())}
