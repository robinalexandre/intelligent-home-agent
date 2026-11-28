#!/bin/sh
# What a bot check sees of the remote browser (docs/browser.md), read through the agent's
# own connection, from its container: the browser's own signals, then, with a url, a
# detection page opened in a tab of its own, left open for you to read from the browser's
# page.
#   scripts/browser-signals.sh
#   scripts/browser-signals.sh https://bot.sannysoft.com/
#   scripts/browser-signals.sh https://www.browserscan.net/bot-detection
# UPDATE_COMPOSE names another compose command ("podman compose", "docker-compose").
set -eu
cd "$(dirname "$0")/.."
compose=${UPDATE_COMPOSE:-docker compose}
exec $compose exec -T agent python -m intelligent_home_agent.browser_signals "$@"
