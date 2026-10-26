# Regression cases

End-to-end cases used to check that the skill still reaches the right outcome. Introduced in M3;
expanded into the public benchmark in M7.

## Layout

```
cases/<case-id>/
  case.json         # required
  recorded/         # optional: recorded HTTP responses and page texts for offline replay
  media/            # optional, git-ignored: local copies fetched by the maintainer
```

## `case.json`

```json
{
  "id": "ooc-0001",
  "title": "Short neutral description",
  "media": [{"url": "https://...", "sha256": "...", "license": "unknown"}],
  "claimed_context": "Neutral statement of the claim that accompanied the media",
  "expected": {"verdict": "OUT_OF_CONTEXT", "key_gates": ["EARLIER_COPY"]},
  "checkpoints": ["match.py ranks the earlier copy in the top 5"],
  "sources": ["https://link-to-published-fact-check"],
  "offline": true
}
```

## Rules

- Media is referenced by URL and sha256; it is committed only when its licence allows it, with
  the licence recorded.
- Prefer cases with a published, sourced fact-check so the expected outcome is not our own opinion.
- No private individuals as subjects; no minors; no graphic content.
- A change to core scripts or evidence rules must not regress any offline case.
