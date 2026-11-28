"""Connect the agent to your own Waterspeed account once, read-only (get_workouts).

    python scripts/waterspeed_login.py

Sign in to the Waterspeed web app (https://waterspeedapp.web.app) in a desktop browser,
open the developer console on that tab and paste:

    indexedDB.open("firebaseLocalStorageDb").onsuccess = (e) => e.target.result
      .transaction("firebaseLocalStorage").objectStore("firebaseLocalStorage").getAll()
      .onsuccess = (r) => r.target.result.forEach((x) => x.value?.stsTokenManager &&
        console.log(x.value.apiKey, x.value.stsTokenManager.refreshToken))

It prints the web API key and your refresh token. Give them to this script (typed, never
echoed): it reads the last 30 days of sessions as the agent will, then writes
WATERSPEED_API_KEY and WATERSPEED_REFRESH_TOKEN to waterspeed-credentials.env (chmod 600).
Add those two lines to the .env the agent reads, restart it and delete the file. The agent
only calls the web app's getActivities function with it, which answers with this
account's own sessions. Signing out of every device in the app ends the token.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from intelligent_home_agent.tools.base import ToolError  # noqa: E402
from intelligent_home_agent.tools.workouts import Waterspeed, WaterspeedAuth  # noqa: E402


async def check(api_key: str | None, refresh_token: str) -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        now = datetime.now().astimezone()
        auth = WaterspeedAuth(client, api_key, refresh_token)
        found = await Waterspeed(client, auth).sessions(now - timedelta(days=30), now)
    print(f"Connected: {len(found)} session(s) in the last 30 days.")
    for session in found[:5]:
        print(f"  {session.start:%Y-%m-%d} {session.sport} {round(session.duration_s / 60)} min")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("waterspeed-credentials.env"))
    args = parser.parse_args()
    api_key = (
        os.environ.get("WATERSPEED_API_KEY")
        or getpass.getpass("Web API key (empty: read from the web app): ").strip()
    )
    refresh_token = getpass.getpass("Refresh token: ").strip()
    if not refresh_token:
        sys.exit("No refresh token given.")
    try:
        asyncio.run(check(api_key or None, refresh_token))
    except ToolError as exc:
        sys.exit(str(exc))
    lines = f"WATERSPEED_REFRESH_TOKEN={refresh_token}\n"
    if api_key:
        lines += f"WATERSPEED_API_KEY={api_key}\n"
    args.out.write_text(lines)
    os.chmod(args.out, 0o600)
    print(
        f"Credentials written to {args.out}: add them to the .env the agent reads, restart "
        "it, then delete the file."
    )


if __name__ == "__main__":
    main()
