# To do

Things agreed on but not done yet.

## Making the app

- **Recording quality: release it, then the website.** Smoothness and picture quality are in Settings, and 50 fps is the default.
  The owner picked the three qualities by eye on 2026-12-27 (one 1440p game at 32 qualities): Smaller files 48, Normal 36, Sharp 25.
  They are in the app, its docs and its tests, and `dist\voidrec.exe` has them.

  **Where it stands** (tick off as it happens):
  - [x] 2026-12-27: the test game, the comparison, the picks, and the picks in the app. The owner's own values are back in
    `config.json` (`video_quality` 25, which is Sharp, and `video_bitrate_mbps` 20).
  - [ ] The owner looks at a 50 fps recording on the 60 Hz screen: is it smooth enough to stay the default?
  - [ ] The owner deletes the big test game (`2026-12-26_23-20-10_Ashe`, 11.1 GB), if they don't want it.
  - [ ] Release. Say in the notes that 50 fps is now the default and the picture is compressed more: for who never changed anything,
    files get about 25% smaller (1080p: from 2.3 to about 1.7 GB per hour). Once it is out, changing what a name means needs
    `config._migrate` (see `voidrec/quality.py`).
  - [ ] The website (`C:\Users\j-one\voidrec-website`, `index.html`, under "What it does"), after the release: new GB per hour
    figures for the new defaults (measured, not calculated), and say that quality and fps can be changed in Settings. Same figures
    in `docs/guide.md`. Then delete this item.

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
    ships a new version; users get it through a new release. Log unknown codes/names once, so they are easy
    to spot. Fetching Riot's own lists would also work, but those lag behind (see the comment there).
  - *Updated art.* A cached icon is kept forever. Re-download icons when Riot's version changes, so reworked
    champions get their new picture.
  - *A test.* No test covers this. Add one where the fake Data Dragon learns a champion only after the game was saved,
    and the icon then appears in the viewer.

- **Voice chat in the recording.** Today the recording has only League's own sound. Riot's voice chat is played by another
  program; a second "process loopback" of that program could be mixed in, as an option. See `PLAN-native-app.md`, item 2.

- **Themes** (low priority). Let users change the viewer's colours. Colours only: layout, sizes, fonts and the logo stay.
  Chosen in Settings, seen at once, kept with the viewer's preferences. Three levels, each building on the one before:
  1. *Ready-made themes.* A short list, each fixing every colour: today's look (the default), a light one, and a few others.
  2. *Accent colour.* Keep a theme and change only its shared highlight colour (today gold): primary buttons, selected
     rows, bars, focus outlines. Text on it stays readable by itself (dark or light).
  3. *Custom.* Start from a theme and set each colour, grouped in plain words: backgrounds, borders, text, accent,
     warning and delete, and the event colours (kill, death, assist, multikill, others') on the timeline and in the list.
     With "back to the theme's colours"; several saved custom themes or sharing them only if asked for.
  - *First step:* every colour in `web/style.css` and `web/app.js` comes from a named variable (today only the main ones
    do). Check each theme by screenshot, and that warnings, event colours and greyed-out things can still be told apart.
  - To decide then: whether the window's title bar and the install card follow the theme, and whether to follow Windows'
    light/dark setting.

## Later, when releasing it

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
  - Riot's "isn't endorsed by Riot Games..." disclaimer must be visible: it is at the bottom of the README, of Settings
    and of the website (https://antzelino.github.io/voidrec-website/).
  - Ask whether showing Riot's champion pictures (Data Dragon) and the game's own pictures (Community Dragon) is fine for this use.

- **Sign voidrec.exe.** An unsigned exe downloaded from the internet gets Windows' blue "Windows protected your PC" screen
  (SmartScreen), and some antivirus programs flag single-file PyInstaller programs. Most people stop there. A code-signing
  certificate puts a verified publisher name on the exe; the warnings fade as signed downloads build up a reputation.
  - Options: Microsoft's *Trusted Signing* (Azure, about $10 a month after an identity check; check who it accepts by then:
    at first it took only companies and individuals in the US and Canada), or a classic certificate from a certificate seller
    (a few hundred euros a year, kept on a USB key or in the seller's cloud). Free signing (e.g. SignPath) is only for
    open-source projects. An "EV" certificate no longer skips the SmartScreen warning, so it is not worth its higher price.
  - Signing belongs in the Release workflow (`.github/workflows/release.yml`), so every released exe is signed; the installer too, later.
    Sign with a **timestamp** from a timestamp server, so old releases stay valid after the certificate expires.
  - **The updater must verify the signature** (part of the same job, not an extra): before swapping in a downloaded exe,
    `voidrec/update.py` checks that Windows accepts its signature *and* that the signer is us (any validly signed exe is not
    enough). It guards against a taken-over GitHub account or release, which the SHA-256 in `latest.json` cannot (whoever can
    replace the exe can replace that too). The first signed release must already carry the check. Plan for a renewed
    certificate (match the publisher's name, not one certificate's fingerprint). Worth advertising. The signing key must not be
    something the GitHub account alone can use freely, or a takeover signs the bad exe too (e.g. releases need the owner's approval).
  - Until then: a line in the README on what to click (*More info* > *Run anyway*), and report false alarms to the antivirus
    makers (Microsoft Defender has a form for it).
