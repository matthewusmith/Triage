from triage.grounding import check_grounding
from triage.schema import GroundingStatus

SOURCE = (
    "Group Alpha has reportedly lost access to two of its primary funding channels "
    "in the past quarter following a series of asset freezes by regional banks."
)


def test_exact_match():
    status, score = check_grounding(
        "lost access to two of its primary funding channels", SOURCE
    )
    assert status == GroundingStatus.CONFIRMED
    assert score == 1.0


def test_smart_quote_and_case_noise_still_matches():
    quoted = "“lost access to two of its primary funding channels”"
    status, _ = check_grounding(quoted.strip("“”").upper(), SOURCE)
    assert status == GroundingStatus.CONFIRMED


def test_whitespace_noise_still_matches():
    noisy = "lost   access to two of\nits primary funding channels"
    status, _ = check_grounding(noisy, SOURCE)
    assert status == GroundingStatus.CONFIRMED


def test_fuzzy_near_match_above_threshold():
    # A hyphenation break from PDF line-wrapping -- not a substring of the source, but
    # close enough to pass the 0.9 fuzzy threshold.
    near = "lost access to two of its pri-mary funding channels"
    status, score = check_grounding(near, SOURCE)
    assert status == GroundingStatus.FUZZY_MATCH
    assert score is not None and score >= 0.9


def test_fuzzy_near_match_below_threshold_is_not_found():
    # A real word substitution (not just PDF noise) drops similarity below 0.9 --
    # this is exactly the "paraphrased rather than verbatim" case that should be
    # flagged, not silently accepted.
    near = "lost access to two of its main funding channels"  # primary -> main
    status, score = check_grounding(near, SOURCE)
    assert status == GroundingStatus.NOT_FOUND
    assert score is not None and score < 0.9


def test_unrelated_quote_not_found():
    status, _ = check_grounding("the sky was clear and blue that day", SOURCE)
    assert status == GroundingStatus.NOT_FOUND


def test_empty_quote_not_found():
    status, score = check_grounding("", SOURCE)
    assert status == GroundingStatus.NOT_FOUND
    assert score is None

# --- locating a quote in the original text ---------------------------------------------------

from triage.grounding import locate_quote  # noqa: E402
from triage.text_normalize import normalize_for_matching, normalize_with_offsets  # noqa: E402


def _slice(text, span):
    return text[span[0]:span[1]]


def test_locate_exact_quote():
    span = locate_quote("lost access to two of its primary funding channels", SOURCE)
    assert _slice(SOURCE, span) == "lost access to two of its primary funding channels"


def test_locate_maps_back_through_smart_quotes_case_and_whitespace():
    text = "Intro.\n\nThe MEK’s Resistance Units  grew\nquickly this   year.\n\nOutro."
    span = locate_quote("the MEK's resistance units grew quickly", text)
    assert _slice(text, span) == "The MEK’s Resistance Units  grew\nquickly"


def test_locate_can_span_a_paragraph_break():
    text = "First part of a sentence\n\ncontinues here."
    span = locate_quote("sentence continues here", text)
    assert _slice(text, span) == "sentence\n\ncontinues here"


def test_locate_agrees_with_the_grounding_status():
    # Anything grounding calls found (confirmed or fuzzy) can be located; not_found cannot.
    for quote in ["lost access to two of its primary funding channels", "lost acess to two of its primary funding channels"]:
        status, _ = check_grounding(quote, SOURCE)
        assert status != GroundingStatus.NOT_FOUND
        assert locate_quote(quote, SOURCE) is not None
    status, _ = check_grounding("something the report never says at all", SOURCE)
    assert status == GroundingStatus.NOT_FOUND
    assert locate_quote("something the report never says at all", SOURCE) is None


def test_locate_empty_inputs():
    assert locate_quote("", SOURCE) is None
    assert locate_quote("anything", "") is None


def test_normalize_with_offsets_matches_normalize_for_matching():
    for text in [SOURCE, "  Leading\tand   trailing  \n", "“Quoted” — dash ‘x’", ""]:
        normalized, origin = normalize_with_offsets(text)
        assert normalized == normalize_for_matching(text)
        assert len(origin) == len(normalized)
        assert origin == sorted(origin)
