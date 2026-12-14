# Output object
<Owner: agents/research.md § Output>
<Read when: Workflow step 5, building the returned JSON.>

---

Line 1 is the header `[research · model: <word>]`, then the six sections of `rules/core.md § Handoff contract`, then one fenced `json` block holding:

```jsonc
{ "status": "completed|needs_revision|failed",
  "sources": [{ "url_or_lib": "url or library@version", "claim": "string", "quote_or_line": "verbatim quote, or the cache line it came from",
                "tool": "cache|context7|Bash|WebFetch|kindly|WebSearch", "verified": true }],
  "cache_refs": ["research-cache/<file>"], "cache_pending": ["path of the entry this spawn wrote"],
  "ambiguities": [{ "what": "string", "evidence": "URL or cache line" }],
  "expansion_needed": [{ "evidence": "URL", "points_to": "URL", "why": "string" }],
  "confidence": 0.0, "reason": "input_incomplete:<field>|repo_content_in_brief|string|null" }
```
