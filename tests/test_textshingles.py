"""Tests for `irr_common.textshingles` (M9-06 D22): the outside-the-input match."""

from irr_common.textshingles import MIN_SHINGLES, match_outside, text_shingles

from tests.textmatch_fixtures import INDEPENDENT, POST, REWRITTEN, WIRE


def test_two_copies_of_one_text_quoting_the_input_match_outside_it() -> None:
    """Shared words of their own: a match (two copies of one debunk)."""
    page = text_shingles("A post reads: " + POST + "\nWhat we found: " + INDEPENDENT)
    copy = text_shingles("Republished. " + POST + "\n" + INDEPENDENT + " End.")
    assert match_outside(page, copy, text_shingles(POST))


def test_two_texts_sharing_only_the_input_do_not_match() -> None:
    """Shared words are the input's: no match (two independent debunks quoting the post)."""
    first = text_shingles("A post reads: " + POST + "\nWhat we found: " + INDEPENDENT)
    second = text_shingles("The viral text says: " + POST + "\nOur reporting: " + REWRITTEN)
    assert not match_outside(first, second, text_shingles(POST))


def test_a_repost_has_too_little_outside_the_input_to_match() -> None:
    """A text that is mostly the input keeps under MIN_SHINGLES outside it: no match, even
    with a page holding the same few extra words."""
    repost = text_shingles("Shared again: " + POST)
    other = text_shingles("Shared again: " + POST + " " + WIRE)
    assert len(repost - text_shingles(POST)) < MIN_SHINGLES
    assert not match_outside(repost, other, text_shingles(POST))


def test_a_page_holds_a_short_input_by_its_own_shingles() -> None:
    """`holds` measures the share of the input's shingles, whatever its length: a post under
    40 words is held by a page quoting it, and by none that does not."""
    from irr_common.textshingles import holds

    short = "Officials say the bridge at Riverton collapsed overnight and the town is cut off"
    assert holds(text_shingles("Repost: " + short + " Share this now."), text_shingles(short))
    assert not holds(text_shingles(INDEPENDENT), text_shingles(short))
    assert not holds(text_shingles(INDEPENDENT), text_shingles("Too short"))
