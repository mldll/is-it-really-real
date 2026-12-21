"""Declarations for `irr.search/1` (ADR-0036 section 5; M9-07).

A search record is discovery only: search links built from the agent's query, or the result
addresses the agent recorded from its own web search. Everything in it is the agent's, so every
item citing it carries the origin `agent`; it declares no predicates and no families (it cannot
be cited as `computed` and gives no gate tag), and `read` items never quote it
(`board_gates.READ_REFUSED_SCHEMAS`). The agent fetches a result (`fetch.py --candidates`) and
quotes the page.
"""

from irr_common.board_gates import register_families, register_origin

SCHEMA = "irr.search/1"

register_families(SCHEMA, ())
register_origin(SCHEMA, "agent")
