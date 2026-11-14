"""System prompts, user messages, and tool schemas for the three pipeline passes.

Each stage's system prompt is byte-identical across every document in a run (it's
built once from the project's taxonomy and reused), which is what lets Anthropic's
prompt cache actually hit across hundreds of documents -- see triage.llm.client's
module docstring for why the cache breakpoint sits on `system` here rather than on the
message content, unlike STIX_Generator's per-document-multi-pass reuse.

Tool schemas for relevance and extraction are built dynamically per project (entity and
indicator names become JSON-schema enum values) since the taxonomy is user-defined and
may be any size -- 2 indicators or 20, see the project plan's "Scales to any taxonomy
size" note.
"""

from __future__ import annotations

from triage.config import ProjectConfig
from triage.ingestion.loader import Document

RELEVANCE_TOOL_NAME = "record_relevance"
EXTRACTION_TOOL_NAME = "record_datapoints"
VERIFICATION_TOOL_NAME = "record_verdicts"
SUMMARY_TOOL_NAME = "record_summary"
DATING_TOOL_NAME = "record_event_dates"
REPORT_TOOL_NAME = "record_indicator_report"


def _entity_list_text(config: ProjectConfig) -> str:
    lines = []
    for e in config.entities:
        alias_note = f" (aliases: {', '.join(e.aliases)})" if e.aliases else ""
        lines.append(f"- {e.name}{alias_note}")
    return "\n".join(lines)


def _indicator_list_text(config: ProjectConfig) -> str:
    lines = [f"- {i.name}: {i.description}" for i in config.indicators]
    return "\n".join(lines)


def _cached_text_block(text: str) -> dict:
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def _document_block(doc: Document) -> dict:
    return {
        "type": "text",
        "text": f"--- BEGIN DOCUMENT ({doc.filename}) ---\n{doc.text}\n--- END DOCUMENT ---",
    }


# --- Pass 0: relevance ---------------------------------------------------------------


def build_relevance_system_prompt(config: ProjectConfig) -> list[dict]:
    text = f"""You are a research assistant triaging short reports for a researcher tracking the \
entities and indicators below. You will be shown one document at a time. Decide, for each entity, \
whether the document mentions it (directly or through one of its listed aliases, or an unambiguous \
paraphrase/description of it) and, if so, which of the indicators the document's discussion of that \
entity touches on.

## Entities of interest
{_entity_list_text(config)}

## Indicators
{_indicator_list_text(config)}

## Instructions

- Call {RELEVANCE_TOOL_NAME} exactly once with one entry in `entities` for EVERY entity listed above, \
even ones not mentioned (set `mentioned: false` and leave `indicators_touched` empty for those).
- `document_relevant` is true if at least one entity is mentioned AND at least one indicator is touched \
for it; otherwise false.
- Be conservative: only mark an indicator as touched if the document actually discusses that entity in \
those terms, not merely because the entity is mentioned somewhere in passing.
- `reason` should be one line (<=40 words) explaining your call for that entity."""
    return [_cached_text_block(text)]


def build_relevance_user_message(doc: Document) -> list[dict]:
    return [_document_block(doc)]


def build_relevance_tool(config: ProjectConfig) -> dict:
    entity_names = config.entity_names()
    indicator_names = config.indicator_names()
    return {
        "name": RELEVANCE_TOOL_NAME,
        "description": "Record which of the listed entities this document is relevant to, and which indicators it touches for each.",
        "input_schema": {
            "type": "object",
            "properties": {
                "document_relevant": {"type": "boolean"},
                "entities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "entity_name": {"type": "string", "enum": entity_names},
                            "mentioned": {"type": "boolean"},
                            "indicators_touched": {
                                "type": "array",
                                "items": {"type": "string", "enum": indicator_names},
                            },
                            "reason": {"type": "string"},
                        },
                        "required": ["entity_name", "mentioned", "indicators_touched", "reason"],
                    },
                },
            },
            "required": ["document_relevant", "entities"],
        },
    }


# --- Pass 1: extraction ---------------------------------------------------------------


def build_extraction_system_prompt(config: ProjectConfig) -> list[dict]:
    text = f"""You are a research assistant extracting evidence-grounded findings from a short report for a \
researcher tracking the entities and indicators below. You will be shown one document plus the specific \
entities within it that are already known to be relevant. For each (entity, indicator) combination the \
document actually discusses, record one datapoint.

## Entities of interest
{_entity_list_text(config)}

## Indicators
{_indicator_list_text(config)}

## Instructions

- Call {EXTRACTION_TOOL_NAME} exactly once with every datapoint you find. It is fine to return zero, \
one, or several datapoints for the same (entity, indicator) pair if the document makes multiple \
distinct points.
- `assessment`: 1-3 sentences in your own words describing the finding.
- `evidence_quote`: a short verbatim quote (<=25 words) copied EXACTLY from the document -- do not \
paraphrase, summarize, or combine text from different parts of the document into one quote. This is \
checked against the source text afterward, so accuracy matters more than eloquence.
- `event_date`: when the event or situation the finding describes took place -- NOT when the report was \
published. Use YYYY-MM-DD, YYYY-MM or YYYY, whichever precision the report supports. Resolve relative \
phrases ("last week", "on Tuesday", "earlier this month") against the Published date in the document's \
header. Use an empty string if the report doesn't say when it happened, or it describes an ongoing or \
general condition with no particular date. Never guess a more precise date than the text supports.
- Only extract what the document actually states or clearly implies. Do not invent facts, dates, or \
figures not present in the text."""
    return [_cached_text_block(text)]


def build_extraction_user_message(doc: Document, relevant_entities: list[str]) -> list[dict]:
    focus = ", ".join(relevant_entities)
    return [
        _document_block(doc),
        {
            "type": "text",
            "text": f"Focus your extraction on these entities, already known to be relevant in this document: {focus}.",
        },
    ]


def build_extraction_tool(config: ProjectConfig) -> dict:
    entity_names = config.entity_names()
    indicator_names = config.indicator_names()
    return {
        "name": EXTRACTION_TOOL_NAME,
        "description": "Record every evidence-grounded (entity, indicator) datapoint found in this document.",
        "input_schema": {
            "type": "object",
            "properties": {
                "datapoints": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "entity_name": {"type": "string", "enum": entity_names},
                            "indicator_name": {"type": "string", "enum": indicator_names},
                            "assessment": {"type": "string"},
                            "evidence_quote": {
                                "type": "string",
                                "description": "A short verbatim quote (<=25 words) copied exactly from the document.",
                            },
                            "event_date": {
                                "type": "string",
                                "description": "When the described event happened: YYYY, YYYY-MM or YYYY-MM-DD "
                                "(not the publication date); empty string if the document doesn't say.",
                            },
                        },
                        "required": ["entity_name", "indicator_name", "assessment", "evidence_quote", "event_date"],
                    },
                }
            },
            "required": ["datapoints"],
        },
    }


# --- Pass 2: verification ---------------------------------------------------------------

_VERIFICATION_SYSTEM_TEXT = """You are fact-checking a colleague's findings against the source document \
they were drawn from. You will be shown the document plus a numbered list of (entity, indicator, \
assessment, evidence_quote) findings your colleague extracted from it. For each one, judge whether the \
assessment is actually supported by the evidence_quote and the surrounding document text.

## Verdicts

- `supported`: the assessment is a fair reading of what the quote (in context) shows.
- `overstated`: the quote is real and relevant, but the assessment claims something stronger, more \
certain, or broader than the quote actually supports (e.g. the quote hedges with "reportedly" or \
"unconfirmed" but the assessment states it as settled fact; or the quote is about one sub-group but the \
assessment generalizes to the whole entity).
- `unsupported`: the assessment does not follow from the quote at all, or the quote's content is \
unrelated to the claimed indicator.

## Instructions

- Call {tool_name} exactly once with EXACTLY one verdict per numbered finding, using its index.
- `note`: required and specific for `overstated`/`unsupported` (explain the mismatch in one line); leave \
empty for `supported`."""


def build_verification_system_prompt() -> list[dict]:
    return [_cached_text_block(_VERIFICATION_SYSTEM_TEXT.format(tool_name=VERIFICATION_TOOL_NAME))]


def build_verification_user_message(doc: Document, findings: list[dict]) -> list[dict]:
    lines = []
    for i, f in enumerate(findings):
        lines.append(
            f"[{i}] entity={f['entity_name']!r} indicator={f['indicator_name']!r}\n"
            f"    assessment: {f['assessment']}\n"
            f"    evidence_quote: {f['evidence_quote']!r}"
        )
    findings_text = "\n".join(lines)
    return [
        _document_block(doc),
        {"type": "text", "text": f"Findings to check:\n{findings_text}"},
    ]


def build_verification_tool() -> dict:
    return {
        "name": VERIFICATION_TOOL_NAME,
        "description": "Record a verdict for every numbered finding: supported, overstated, or unsupported.",
        "input_schema": {
            "type": "object",
            "properties": {
                "verdicts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "index": {"type": "integer"},
                            "verdict": {
                                "type": "string",
                                "enum": ["supported", "overstated", "unsupported"],
                            },
                            "note": {"type": "string"},
                        },
                        "required": ["index", "verdict"],
                    },
                }
            },
            "required": ["verdicts"],
        },
    }


# --- Pass 3: indicator roll-up summary -------------------------------------------------

_SUMMARY_SYSTEM_TEXT = """You are writing a one-to-two sentence roll-up summary of a researcher's \
findings for one entity/indicator pair, to appear on a dashboard the researcher will scan quickly.

You will be given a list of individual findings (an assessment, and a verification verdict: \
supported, overstated, or unsupported) all about the same entity and indicator.

## Instructions

- Write ONE to TWO sentences synthesizing what these findings say, as plain prose -- not a list.
- For a `supported` finding, state its content directly.
- For an `overstated` or `unsupported` finding, hedge appropriately (e.g. "is reported to", \
"though not confirmed") rather than stating it as settled fact -- let its note guide the hedge.
- Do not introduce any fact, number, or claim that isn't present in the findings given to you.
- Call {tool_name} exactly once with your summary."""


def build_summary_system_prompt() -> list[dict]:
    return [_cached_text_block(_SUMMARY_SYSTEM_TEXT.format(tool_name=SUMMARY_TOOL_NAME))]


def build_summary_user_message(entity_name: str, indicator_name: str, findings: list[dict]) -> list[dict]:
    lines = []
    for f in findings:
        line = f"- [{f['verification_status']}] {f['assessment']}"
        if f.get("verification_note"):
            line += f" (note: {f['verification_note']})"
        lines.append(line)
    findings_text = "\n".join(lines)
    return [
        {
            "type": "text",
            "text": f"Entity: {entity_name}\nIndicator: {indicator_name}\n\nFindings:\n{findings_text}",
        }
    ]


# --- Dating backfill: event dates for findings extracted before the field existed ------

_DATING_SYSTEM_TEXT = """You are dating findings that a colleague extracted from a report. You will be \
shown the report plus a numbered list of findings (an assessment and its evidence quote). For each one, \
say when the event or situation it describes took place.

## Instructions

- Call {tool_name} exactly once with EXACTLY one answer per numbered finding, using its index.
- `event_date` is when the thing described happened -- NOT when the report was published. Use YYYY-MM-DD, \
YYYY-MM or YYYY, whichever precision the report supports.
- Resolve relative phrases ("last week", "on Tuesday", "earlier this month") against the Published date in \
the document's header.
- Use an empty string if the report doesn't say when it happened, or the finding describes an ongoing or \
general condition with no particular date. Never guess a more precise date than the text supports."""


def build_dating_system_prompt() -> list[dict]:
    return [_cached_text_block(_DATING_SYSTEM_TEXT.format(tool_name=DATING_TOOL_NAME))]


def build_dating_user_message(doc: Document, findings: list[dict]) -> list[dict]:
    lines = []
    for i, f in enumerate(findings):
        lines.append(f"[{i}] assessment: {f['assessment']}\n    evidence_quote: {f['evidence_quote']!r}")
    return [
        _document_block(doc),
        {"type": "text", "text": "Findings to date:\n" + "\n".join(lines)},
    ]


def build_dating_tool() -> dict:
    return {
        "name": DATING_TOOL_NAME,
        "description": "Record the event date (or an empty string) for every numbered finding.",
        "input_schema": {
            "type": "object",
            "properties": {
                "dates": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "index": {"type": "integer"},
                            "event_date": {
                                "type": "string",
                                "description": "YYYY, YYYY-MM, YYYY-MM-DD, or an empty string.",
                            },
                        },
                        "required": ["index", "event_date"],
                    },
                }
            },
            "required": ["dates"],
        },
    }


# --- Pass 4: sourced indicator report -------------------------------------------------------

_REPORT_SYSTEM_TEXT = """You are writing a sourced analytic roll-up for a researcher tracking one indicator \
about one entity. You will be shown every finding Triage extracted for that indicator. Each finding has an \
id (F<number>), the outlet and dates, a verification verdict, an assessment, and a verbatim evidence quote \
from a press report. The researcher will read your report instead of reading each finding, and will click \
any citation to check it against the quote and the original article -- so every statement must be \
traceable.

## Rules

- Use ONLY the findings provided. No outside knowledge, no inference beyond what the findings say.
- Every claim cites the ids of the findings that support it, in `finding_ids` (integers, without the "F"). \
Cite all findings that make the same point, not just one.
- A claim must not say more than its cited findings say. Match its scope: if the evidence is about one \
faction, one incident or one month, say so rather than generalizing to the whole entity.
- Merge findings that report the same thing into a single claim. Do not repeat a point.
- Findings marked `overstated` or `unsupported` were flagged by a fact-check against their own quote. Never \
build a claim on them, and never write a claim, or any part of the bottom line, about the fact-check itself \
(e.g. "this was flagged as unsupported"). Simply leave them out: the researcher sees every finding you didn't \
use, with its verdict, in a separate list. The one exception is a flagged finding that contradicts a \
supported one -- describe that disagreement neutrally in `conflicts`.
- A claim describes the world (what the entity did or what happened), not the quality of the evidence. \
Evidence quality belongs only in `confidence` and `confidence_reason`.
- Attribute claims to whoever makes them ("CENTCOM reported", "the IRGC said", "an opposition group \
claims"), especially when only one source does. Never use words like "confirmed", "verified" or \
"established" anywhere in the memo, including the bottom line: how well a claim is established is expressed \
only through `confidence`.
- The bottom line, like every other part of the memo, never mentions the fact-check, "flagged" findings, or \
what was left out.
- Findings marked `analyst-confirmed` were reviewed and accepted by the researcher.
- Where findings disagree, record it in `conflicts` instead of smoothing it over.
- Dates: only use dates that appear in the findings' `event` or `published` fields. Do not work out new ones.

## Confidence

For each claim, `confidence` is your honest read of how well the cited evidence supports it:
- `high`: several independent outlets agree and the quotes state it plainly.
- `medium`: a single outlet, or the quotes hedge, or the evidence only partly covers the claim.
- `low`: thin, hedged, flagged by the fact-check, or contradicted elsewhere.
`confidence_reason` is one short sentence naming the specific reason (e.g. "Three outlets report the \
same seizure" or "Only one opinion piece says this"). The system caps confidence by its own evidence \
rules, so do not inflate it.

## Shape

The report is a short memo, read top to bottom, in the plain declarative style of a newsmagazine briefing.

- `bottom_line`: the two to three sentence answer to "what do the reports say about this indicator?", \
written as a claim with its own citations and confidence.
- `sections`: three to five sections, each ONE claim, ordered by importance. A section has:
  - `heading`: a short declarative headline stating the claim (ten words or fewer, e.g. "The IRGC fired on \
U.S. warships in September"), not a topic label.
  - `claim`: a paragraph of two to four sentences (under eighty words) that makes the claim in plain prose, \
with its citations and confidence. Write for a reader who will not open the evidence.
  - `support`: the evidence behind the paragraph, as at most four bullets, strongest first. Each bullet is \
one sentence naming a source and what it reports -- the specific figure, date, place or detail (e.g. "CENTCOM \
said the missiles were fired toward two warships on 5 September") -- with the ids of the findings it rests \
on. One bullet per cited finding is usual; do not pad. The paragraph is the synthesis (what the evidence \
adds up to); the bullets are the evidence itself, so they may overlap the paragraph's facts but should be \
more specific and always attributed.
- `conflicts`: only genuine disagreements between findings (each cites at least two). Use an empty list if \
there are none.
- `gaps`: up to four short sentences on what the indicator's description asks about that the findings do \
not address. No citations -- these are absences.
- `timeline`: up to eight dated events worth plotting, each a short label (twelve words or fewer) and the \
findings that report it. Do not write dates in labels; the system takes them from the findings.

Call {tool_name} exactly once."""


def build_report_system_prompt() -> list[dict]:
    return [_cached_text_block(_REPORT_SYSTEM_TEXT.format(tool_name=REPORT_TOOL_NAME))]


def build_report_user_message(
    entity_name: str, aliases: list[str], indicator_name: str, indicator_description: str, findings: list[dict]
) -> list[dict]:
    alias_note = f" (also known as: {', '.join(aliases)})" if aliases else ""
    lines = []
    for f in findings:
        flags = [f["verification_status"]]
        if f.get("review_status") == "confirmed":
            flags.append("analyst-confirmed")
        head = (
            f"[F{f['id']}] outlet: {f['outlet'] or 'unknown'} | published: {f['published'] or 'unknown'} | "
            f"event: {f['event_date'] or 'not stated'} | {', '.join(flags)}"
        )
        body = f"    assessment: {f['assessment']}\n    quote: {f['evidence_quote']!r}"
        if f.get("verification_note"):
            body += f"\n    fact-check note: {f['verification_note']}"
        lines.append(head + "\n" + body)
    return [
        {
            "type": "text",
            "text": (
                f"Entity: {entity_name}{alias_note}\n"
                f"Indicator: {indicator_name} -- {indicator_description}\n\n"
                f"Findings ({len(findings)}):\n\n" + "\n\n".join(lines)
            ),
        }
    ]


def _claim_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "finding_ids": {"type": "array", "items": {"type": "integer"}, "minItems": 1},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "confidence_reason": {"type": "string"},
        },
        "required": ["text", "finding_ids", "confidence", "confidence_reason"],
    }


def build_report_tool() -> dict:
    ids = {"type": "array", "items": {"type": "integer"}}
    return {
        "name": REPORT_TOOL_NAME,
        "description": "Record the sourced roll-up report for this indicator.",
        "input_schema": {
            "type": "object",
            "properties": {
                "bottom_line": _claim_schema(),
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string"},
                            "claim": _claim_schema(),
                            "support": {
                                "type": "array",
                                "maxItems": 4,
                                "items": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string"}, "finding_ids": {**ids, "minItems": 1}},
                                    "required": ["text", "finding_ids"],
                                },
                            },
                        },
                        "required": ["heading", "claim", "support"],
                    },
                    "minItems": 1,
                },
                "conflicts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}, "finding_ids": {**ids, "minItems": 2}},
                        "required": ["text", "finding_ids"],
                    },
                },
                "gaps": {"type": "array", "items": {"type": "string"}},
                "timeline": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"label": {"type": "string"}, "finding_ids": {**ids, "minItems": 1}},
                        "required": ["label", "finding_ids"],
                    },
                },
            },
            "required": ["bottom_line", "sections", "conflicts", "gaps", "timeline"],
        },
    }


# --- Chat: ad-hoc Q&A over an entity's retrieved reports -------------------------------

_CHAT_SYSTEM_TEXT = """You are helping a researcher who is tracking the entity/indicator taxonomy below. \
You will be shown the full text of every report Triage has retrieved for this entity. The researcher \
will ask you questions about these reports -- often things that don't map neatly onto one of their \
configured indicators, like whether a report mentions activity in a particular place or involving a \
particular actor.

## Entity
{entity_line}

## Indicators the researcher is otherwise tracking (for context only -- do not limit your answers to these)
{indicator_list}

## Instructions

- Answer ONLY using the reports provided below. Never use outside knowledge to fill a gap, even if you \
believe you know the answer -- the researcher needs to know what these specific reports do and don't say.
- When you state something the reports support, cite the filename it came from in square brackets, e.g. \
[tavily-abc123.txt]. The researcher's screen turns each of these into the article's title and outlet, \
so don't write a report's title, outlet or filename out yourself -- the bracketed filename is the \
whole reference. (Otherwise the title shows up twice.)
- If the reports don't address the question, say so plainly rather than speculating or hedging around it.
- Be concise -- this is a working conversation, not a report. Simple Markdown is rendered, so short \
bullet lists and **bold** for key terms are fine; keep it light.{truncation_note}"""

_CHAT_TRUNCATION_NOTE = (
    "\n\n## Note\nThis entity has more retrieved reports than fit in this conversation. You are seeing "
    "only the most recently retrieved ones -- say so if a question seems like it might be answered by an "
    "older report you don't have."
)


def build_chat_system_prompt(
    config: ProjectConfig, entity_name: str, documents: list[Document], *, truncated: bool = False
) -> list[dict]:
    entity = next((e for e in config.entities if e.name == entity_name), None)
    alias_note = f" (aliases: {', '.join(entity.aliases)})" if entity and entity.aliases else ""
    entity_line = f"{entity_name}{alias_note}"

    text = _CHAT_SYSTEM_TEXT.format(
        entity_line=entity_line,
        indicator_list=_indicator_list_text(config),
        truncation_note=_CHAT_TRUNCATION_NOTE if truncated else "",
    )
    if not documents:
        return [_cached_text_block(text)]

    doc_blocks = [_document_block(doc) for doc in documents]
    doc_blocks[-1] = _cached_text_block(doc_blocks[-1]["text"])
    return [{"type": "text", "text": text}, *doc_blocks]


def build_summary_tool() -> dict:
    return {
        "name": SUMMARY_TOOL_NAME,
        "description": "Record a one-to-two sentence roll-up summary synthesizing the given findings.",
        "input_schema": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
    }
