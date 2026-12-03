# DRAFT, not installed. Paste into ~/.zshrc only after the user's go.
# claude(): route this one invocation through astra-proxy when its health probe answers 200;
# otherwise warn once and run unproxied (fail-open). ASTRA_OFF=1 disables. No global export.
claude() {
  local port="${ASTRA_PROXY_PORT:-47821}"
  if [[ "${ASTRA_OFF:-}" == 1 ]]; then
    command claude "$@"; return $?
  fi
  local code
  code=$(command curl -s -o /dev/null -w '%{http_code}' --max-time 1 "http://127.0.0.1:${port}/_astra/health" 2>/dev/null)
  if [[ "$code" == 200 ]]; then
    ANTHROPIC_BASE_URL="http://127.0.0.1:${port}" command claude "$@"
  else
    print -u2 "claude: astra-proxy not answering on 127.0.0.1:${port} (health=${code:-none}); running unproxied (ASTRA_OFF=1 silences this)"
    command claude "$@"
  fi
}
