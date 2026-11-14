"""Coverage check: do the reports that did NOT become findings look like a fair exclusion?

Screening (triage.screening) says what happened to each retrieved report. This module reads
the text of the excluded ones and flags the patterns that usually mean the analyst's report
is resting on less of the evidence than it appears to:

- Most reports were skipped by the keyword pre-filter because the entity is spelled differently
  in the press than in the project ("Hezbollah" for "Lebanese Hezbollah"). The model never read
  them, and nothing else in the app says so.
- Reports the model judged not relevant that nonetheless mention the entity many times.
- Reports with no verdict yet, or no readable text.

Pure functions over plain data (no database or file access), so the rules are easy to test.
"""

from __future__ import annotations

import re

# Words that are part of many entity names but don't identify one ("Sinaloa Cartel", "Islamic
# State"): never offered as an alias suggestion, because they'd match unrelated reports.
GENERIC_WORDS = frozenset({
    "the", "and", "of", "for", "cartel", "group", "front", "party", "army", "state", "islamic", "forces",
    "movement", "organization", "organisation", "brigade", "corps", "guard", "revolutionary", "national",
    "people", "popular", "council", "united", "new", "free", "militia", "gang", "network", "clan",
})

MIN_SKIPPED = 2           # fewer skipped reports than this is noise ...
MIN_SKIPPED_SHARE = 0.25  # ... unless they make up at least this share of what was retrieved
MIN_ALIAS_MENTIONS = 3    # or one skipped report uses the suggested alias at least this often
SECOND_LOOK_MENTIONS = 5  # an excluded report naming the entity this often is worth a look
SECOND_LOOK_LIMIT = 3


def count_mentions(text: str, names: list[str]) -> int:
    return sum(len(re.findall(re.escape(n), text, re.I)) for n in names if n)


def suggest_alias(entity_name: str, aliases: list[str], texts: list[str]) -> dict | None:
    """The one distinctive word of the entity's name that the given reports actually use, if
    there is one -- "Hezbollah" for "Lebanese Hezbollah". It must appear in at least half of the
    reports, and the most-used such word wins. Returns {alias, total, min, max} (counts per
    report that use it) or None."""
    if not texts:
        return None
    known = {entity_name.lower(), *(a.lower() for a in aliases)}
    words = [w for w in re.findall(r"[^\W\d_]{4,}", entity_name) if w.lower() not in GENERIC_WORDS and w.lower() not in known]
    best = None
    for word in dict.fromkeys(words):
        counts = [len(re.findall(r"\b" + re.escape(word) + r"\b", t, re.I)) for t in texts]
        users = [c for c in counts if c]
        if len(users) * 2 < len(texts):
            continue
        candidate = {"alias": word, "total": sum(counts), "min": min(users), "max": max(users)}
        if best is None or candidate["total"] > best["total"]:
            best = candidate
    return best


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def build_notes(entity_name: str, aliases: list[str], funnel: dict, excluded: list[dict]) -> list[dict]:
    """The coverage notes for a project. `excluded` has one dict per report that wasn't used:
    {document_id, title, outcome, text, action}. Each note is
    {kind, severity ('warn'|'info'), text, detail, document_ids, action, alias?, items?}."""
    total = funnel["total"]
    notes: list[dict] = []
    names = [entity_name, *aliases]

    skipped = [e for e in excluded if e["outcome"] == "skipped"]
    if skipped:
        suggestion = suggest_alias(entity_name, aliases, [e["text"] for e in skipped])
        share = len(skipped) / total if total else 0
        material = (len(skipped) >= MIN_SKIPPED and share >= MIN_SKIPPED_SHARE) or \
                   (suggestion is not None and suggestion["max"] >= MIN_ALIAS_MENTIONS)
        if material:
            if suggestion:
                span = f"{suggestion['min']}" if suggestion["min"] == suggestion["max"] else f"{suggestion['min']}–{suggestion['max']}"
                detail = (f"They do use the word “{suggestion['alias']}”, {span} times each ({suggestion['total']} in all). "
                          f"Add it as an alias in your next search so they aren't skipped, or ask the model about them now.")
            else:
                detail = "A variant spelling is the usual cause. Ask the model about them to be sure."
            notes.append({
                "kind": "skipped", "severity": "warn",
                "text": f"{len(skipped)} of {total} reports were skipped without the model reading them: "
                        f"neither “{entity_name}” nor its aliases appears in their text.",
                "detail": detail,
                "document_ids": [e["document_id"] for e in skipped],
                "action": "ask_model",
                "alias": suggestion["alias"] if suggestion else None,
            })

    looked_at = []
    for e in excluded:
        if e["outcome"] in ("not_relevant", "no_findings"):
            n = count_mentions(e["text"], names)
            if n >= SECOND_LOOK_MENTIONS:
                looked_at.append({"document_id": e["document_id"], "title": e["title"], "mentions": n})
    if looked_at:
        looked_at.sort(key=lambda x: -x["mentions"])
        notes.append({
            "kind": "second_look", "severity": "info",
            "text": f"{_plural(len(looked_at), 'report', 'reports')} the model judged not relevant "
                    f"{'name' if len(looked_at) != 1 else 'names'} “{entity_name}” {SECOND_LOOK_MENTIONS} or more times.",
            "detail": "That can be right (it names the group but says nothing about your indicators), but they're the ones most worth a second look.",
            "document_ids": [x["document_id"] for x in looked_at],
            "action": None,
            "items": looked_at[:SECOND_LOOK_LIMIT],
        })

    unjudged = [e for e in excluded if e["outcome"] == "unjudged"]
    if unjudged:
        notes.append({
            "kind": "unjudged", "severity": "warn",
            "text": f"{_plural(len(unjudged), 'report has', 'reports have')} no verdict yet.",
            "detail": "A run may still be going, or the model call for them failed.",
            "document_ids": [e["document_id"] for e in unjudged],
            "action": "ask_model",
        })

    unreadable = [e for e in excluded if e["outcome"] == "unreadable"]
    if unreadable:
        notes.append({
            "kind": "unreadable", "severity": "info",
            "text": f"{_plural(len(unreadable), 'file', 'files')} had no readable text.",
            "detail": "Scanned images and some PDFs have no text layer to read.",
            "document_ids": [e["document_id"] for e in unreadable],
            "action": None,
        })
    return notes
