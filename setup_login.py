#!/usr/bin/env python3
"""One-time setup: opens the agent's Chrome profile so you can log in.

Log into devpost.com and github.com in the window that opens, then close it.
The sessions persist in browser_profile/ and every future cycle reuses them.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot.browser import make_browser  # noqa: E402


async def main() -> None:
    browser = make_browser(headless=False)
    await browser.start()
    page = await browser.new_page("https://devpost.com/users/login")
    print()
    print("A Chrome window is open. Please:")
    print("  1. Log into Devpost")
    print("  2. Open a new tab, go to github.com, and log in there too")
    print("  3. Open a new tab, go to youtube.com, and log into your Google account")
    print("     (needed only for auto-uploading demo videos as Unlisted)")
    print("  4. Come back here and press Enter")
    print()
    await asyncio.get_event_loop().run_in_executor(None, input, "Press Enter when done... ")
    await browser.kill()
    print("Done. Sessions saved to browser_profile/.")
    _ = page


if __name__ == "__main__":
    asyncio.run(main())
