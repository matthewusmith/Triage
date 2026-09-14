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
