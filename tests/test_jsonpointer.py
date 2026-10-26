"""Tests for irr_common.jsonpointer (task M1-02, acceptance criterion 5)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from irr_common.jsonpointer import PointerError, escape_token, parse_pointer, resolve_pointer

# The example document of RFC 6901 section 5.
RFC_DOC: dict[str, Any] = {
    "foo": ["bar", "baz"],
    "": 0,
    "a/b": 1,
    "c%d": 2,
    "e^f": 3,
    "g|h": 4,
    "i\\j": 5,
    'k"l': 6,
    " ": 7,
    "m~n": 8,
}


@pytest.mark.parametrize(
    ("pointer", "expected"),
    [
        ("", RFC_DOC),
        ("/foo", ["bar", "baz"]),
        ("/foo/0", "bar"),
        ("/", 0),
        ("/a~1b", 1),
        ("/c%d", 2),
        ("/e^f", 3),
        ("/g|h", 4),
        ("/i\\j", 5),
        ('/k"l', 6),
        ("/ ", 7),
        ("/m~0n", 8),
    ],
)
def test_rfc6901_examples_resolve(pointer: str, expected: object) -> None:
    assert resolve_pointer(RFC_DOC, pointer) == expected


def test_escapes_are_decoded_tilde_one_first() -> None:
    # "~01" is "~1" literally (decode ~1 after ~0 would wrongly give "/").
    doc = {"~1": "tilde-one", "/": "slash"}
    assert resolve_pointer(doc, "/~01") == "tilde-one"
    assert resolve_pointer(doc, "/~1") == "slash"


def test_array_indices_and_nesting() -> None:
    doc = {"result": {"candidates": [{"url": "a"}, {"url": "b"}]}}
    assert resolve_pointer(doc, "/result/candidates/1/url") == "b"
    assert resolve_pointer(doc, "/result/candidates/0") == {"url": "a"}


@pytest.mark.parametrize(
    "pointer",
    [
        "/foo/-",  # "-" names the element after the last one: never an existing value
        "/foo/2",  # out of range
        "/foo/-1",
        "/foo/01",  # leading zero
        "/foo/+1",
        "/foo/1.0",
        "/foo/\u0661",  # Arabic-Indic digit one: not an ASCII index
        "/foo/0/x",  # descending into a string
        "/missing",
        "foo",  # must start with "/"
        "/m~2n",  # invalid escape
        "/m~",  # dangling tilde
        "/foo/" + "1" * 5000,  # over Python's int digit limit: still a PointerError
    ],
)
def test_unresolvable_pointers_raise(pointer: str) -> None:
    with pytest.raises(PointerError):
        resolve_pointer(RFC_DOC, pointer)


def test_numeric_token_on_object_is_a_key() -> None:
    assert resolve_pointer({"0": "zero"}, "/0") == "zero"


def test_scalars_and_booleans_have_no_children() -> None:
    with pytest.raises(PointerError):
        resolve_pointer({"a": True}, "/a/0")
    with pytest.raises(PointerError):
        resolve_pointer({"a": None}, "/a/x")


def test_parse_pointer_tokens() -> None:
    assert parse_pointer("") == []
    assert parse_pointer("/") == [""]
    assert parse_pointer("/a~1b/~0/0") == ["a/b", "~", "0"]


@given(st.lists(st.text(max_size=8), max_size=5))
def test_escape_round_trip(tokens: list[str]) -> None:
    pointer = "".join("/" + escape_token(t) for t in tokens)
    assert parse_pointer(pointer) == tokens
    doc: object = "leaf"
    for token in reversed(tokens):
        doc = {token: doc}
    assert resolve_pointer(doc, pointer) == "leaf"
