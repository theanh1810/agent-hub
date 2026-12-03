# The four checks in detail

Read before the first case of a run: what each check observes, per screen, flow, endpoint or step.

**UI surface**, per screen or route in scope: visible elements (buttons, inputs, labels, errors, modals, tooltips, badges); states (empty, loading, success, error, disabled, focused, hovered); the `{viewport}` list of `agents/test.md` § Evidence storage, plus portrait and landscape where rotation is supported; a11y (aria-label, role, focus order, tab trap, contrast ≥ AA, touch target ≥44pt iOS / 48dp Android); a visual baseline per state per breakpoint. One observation per (element, state, viewport) a derived case reaches.

**Keyboard and console.** Every interactive element works by keyboard; focus lands right in dialogs and dynamic content; an error message is tied to its field. A production page has no console error or warning.

**Flow**, per user goal from the covered scenarios and `Done when:`: entry point (URL, deep link, cold start); step sequence (action → UI state → network → next screen); happy path, each error branch, each cancel or back path; persistence (refresh mid-flow, kill-app mid-flow on mobile, browser back and forward).

**API watch**, per flow, from `browser_network_requests` (web) or proxy / Charles / `adb shell tcpdump` (mobile): URL and method; request headers (auth, content-type), body shape, params; response status, body shape against the spec, p50/p95 latency, retries; side effects (cookies, localStorage, websocket frames); 4xx/5xx classified expected or not, timeouts, network failure.

**UI ↔ API binding**, per step: click → which endpoint fires (cite step and endpoint); response field → which element renders it (`response.field` → selector or testID); error response → which UI error state (status → toast, banner, inline); a spinner between request and response; spam-click does not double-fire; an optimistic update reverts on 4xx/5xx.
