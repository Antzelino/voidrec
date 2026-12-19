# To do

Things agreed on but not done yet.

- **voidrec.exe on GitHub Releases, built automatically.** Each new version gets a page on the repo's *Releases* tab with
  `voidrec.exe` to download, so people don't need Python. A GitHub Actions workflow builds it on a Windows machine at GitHub
  and attaches it, with nothing done by hand. Use *Releases*, not Actions "artifacts": artifacts expire after at most 90 days and
  only signed-in GitHub users can download them. Details to get right:
  - *When to release.* The version goes up with every commit, so a release on every push would be noisy, and once the
    update check exists it would nag everyone all the time. Better: release when the owner says so (push a tag like `v0.52`,
    or a "Run workflow" button on GitHub). Every push could still get a test build as an artifact.
  - *The version number.* `version.py` counts commits, and GitHub's checkout fetches only the last commit by default
    (it would say 0.1). The workflow needs the whole history (`fetch-depth: 0`).
  - *The slim ffmpeg.* The 19 MB exe needs our own ffmpeg (`tools/ffmpeg-build`, built with MSYS2, slow). Either build it in
    the workflow and keep it between runs, or keep a built copy as a file on a release and download it. Without it the exe is
    53 MB.
  - *Tests before release.* GitHub's machines have no graphics card, no League and no screen, so only part of
    `run_all.py` can run there (the logic/API suites, building and starting the exe). The full run stays on the owner's PC
    before tagging.
  - *Release notes* written from the commits since the last release, and a SHA-256 checksum next to the exe.
  - This is what the update check (see the installer item) asks: "is there a newer release than mine?".

- **Sign voidrec.exe.** An unsigned exe downloaded from the internet gets Windows' blue "Windows protected your PC" screen
  (SmartScreen), and some antivirus programs flag single-file PyInstaller programs. Most people stop there. A code-signing
  certificate puts a verified publisher name on the exe; the warnings fade as signed downloads build up a reputation.
  - Options: Microsoft's *Trusted Signing* (Azure, about $10 a month after an identity check; check who it accepts by then:
    at first it took only companies and individuals in the US and Canada), or a classic certificate from a certificate seller
    (a few hundred euros a year, kept on a USB key or in the seller's cloud). Free signing (e.g. SignPath) is only for
    open-source projects. An "EV" certificate no longer skips the SmartScreen warning, so it is not worth its higher price.
  - Signing belongs in the automatic release build (first item), so every released exe is signed; the installer too, later.
  - Until then: a line in the README on what to click (*More info* > *Run anyway*), and report false alarms to the antivirus
    makers (Microsoft Defender has a form for it).

- **Finish the new name, Voidrec** (chosen Dec 2026; the code, app, data folder, docs and GitHub repo are
  renamed). Looked up 2026-12-19 in TMview (US, EU and international registers): nothing contains "Voidrec"; "Void" alone is
  registered by others for software/electronics (e.g. Corsair headsets, Void Acoustics speakers), none by Riot (not legal
  advice). Still open: register a web address (`voidrec.app`, `.gg` and `.net` were free; `.com` is taken). Riot's rules don't allow their trademarks ("LoL", "League", "League of Legends", "Riot") in a
  product's name, website address or social media accounts, which is why lolrec was renamed. Changing a name
  later is expensive: the name is built into every user's PC.
- **Register with Riot.** Riot's rules say products built around League must be registered on the Riot Developer Portal
  (developer.riotgames.com) before going public, even though Voidrec only uses the game's local Live Client Data API and needs
  no API key. Do it under the name Voidrec, ask whether "Void" (a word from League's lore) is a problem, and do it before the first public release.
  - Making money from it needs Riot's *Approved* or *Acknowledged* status and a free tier. The ways to charge that Riot lists
    are subscriptions and donations/crowdfunding; a one-time purchase is not listed, so ask Riot before deciding the price model.
  - Riot's "isn't endorsed by Riot Games..." disclaimer must be visible: it is at the bottom of the README, but not yet in the
    app itself (e.g. the corner of Settings) or on a future website.
  - Ask whether showing Riot's champion pictures (Data Dragon) and the game's own pictures (Community Dragon) is fine for this use.

- **An installer, then updates.** A minimal installer around `voidrec.exe` (per user, no admin rights): Start-menu entry,
  start with Windows, an uninstaller. It must never touch the games folder or `%LOCALAPPDATA%\voidrec`. After that, a check
  for updates when Voidrec starts (against the GitHub releases, first item). See `PLAN-native-app.md`, item 1.

- **Voice chat in the recording.** Today the recording has only League's own sound. Riot's voice chat is played by another
  program; a second "process loopback" of that program could be mixed in, as an option. See `PLAN-native-app.md`, item 2.

- **An in-game bookmark key.** Press a key while playing to drop a marker on the timeline, for moments that are not kills
  (a funny fight, a misplay). It must work while League has the keyboard (a global hotkey, nothing injected into the game)
  and show up as its own marker type.

- **New champions, modes and monsters show up properly.** What already works: champion icons come from Riot's Data
  Dragon (`voidrec/icons.py`), and a champion name voidrec does not know makes it fetch Riot's champion list again, so a
  new champion's icon usually appears without a voidrec update. Without an icon the viewer shows the initials. What is missing:
  - *Patch-day delay.* Data Dragon is often updated hours after the patch is live. A failed icon is retried only every
    10 minutes, and the page keeps showing initials until it is reloaded (`noArt` in `app.js`). Make it retry later by
    itself (e.g. when the window gets focus again), and don't let the browser remember the missing icon.
  - *Other client languages.* The Live Client API's `championName` is in the player's language, but the lookup uses
    the English list, so on a non-English client every icon could fall back to initials. Store the language-independent
    id as well (`rawChampionName`, e.g. `game_character_displayname_MonkeyKing`) and look the icon up by that.
    Check this on a non-English client before sharing voidrec.
  - *New game modes and map objects* (`voidrec/names.py`: `GAME_MODES`, `MONSTERS`) are written into voidrec by hand.
    A new mode shows its internal code (e.g. "KIWI"), and a new monster shows a guessed name until someone adds a line and
    ships a new version, so this depends on the update check (first item). Log unknown codes/names once, so they are easy
    to spot. Fetching Riot's own lists would also work, but those lag behind (see the comment there).
  - *Updated art.* A cached icon is kept forever. Re-download icons when Riot's version changes, so reworked
    champions get their new picture.
  - *A test.* No test covers this. Add one where the fake Data Dragon learns a champion only after the game was saved,
    and the icon then appears in the viewer.
