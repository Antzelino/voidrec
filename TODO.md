# To do

Things agreed on but not done yet.

## Making the app

- **An in-game bookmark key.** Press a key while playing to drop a marker on the timeline, for moments that are not kills
  (a funny fight, a misplay). It must work while League has the keyboard (a global hotkey, nothing injected into the game)
  and show up as its own marker type.

- **New champions, modes and monsters show up properly.** What already works: champion icons come from Riot's Data
  Dragon (`voidrec/icons.py`), and a champion name voidrec does not know makes it fetch Riot's champion list again, so a
  new champion's icon usually appears without a voidrec update. Without an icon the viewer shows the initials. What is missing:
  - *Patch-day delay.* Data Dragon is often updated hours after the patch is live. A failed icon is retried only every
    10 minutes, and the page keeps showing initials until it is reloaded (`noArt` in `app.js`). Make it retry later by
    itself (e.g. when the window gets focus again), and don't let the browser remember the missing icon.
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

- **Sharing a clip at the right size.** Not decided yet how; work it out with the owner first (their thoughts, 2026-12-31). Today the
  size is chosen before a clip is made (*Quality* > *Fit under N MB*), without knowing how big it will be or where it will be sent.
  - *The idea:* save every clip once, at decent quality, and choose a size limit when sharing it, in the open clip's window: Voidrec
    then makes a smaller copy that fits.
  - *What complicates it:* the Clips list has a *Copy file* button of its own (and clips can be dragged out of it), with no place to
    choose a size. Where do the smaller copies go, and for how long? Making one takes a moment, and copying is instant today.
  - *Not only Discord:* also Messenger, WhatsApp, Instagram and maybe more, each probably with its own limit. Look them up when
    building this, they change: Discord's free limit went from 10 to 20 MB in August 2026 (Dexerto), and *Fit under* has no 20.
  - *For scale:* a clip of 10 to 15 s at the owner's settings (1440p, 50 fps, Sharp) is 12 to 27 MB as *Balanced*.

- **As few dependencies as possible.** Go through everything Voidrec needs and remove or replace what can be, as far as it
  reasonably goes: the Python packages (`requirements.txt`: requests, flask, psutil, imageio-ffmpeg; also
  `requirements-build.txt` and `requirements-dev.txt`) and what else ends up inside `voidrec.exe`. Less to install and
  update, a smaller exe, shorter license texts. Note what each one is used for first; keep one only where replacing it
  would cost more than it saves. ffmpeg itself stays (our build is already cut down to what Voidrec uses).

- **Themes** (low priority). Let users change the viewer's colours. Colours only: layout, sizes, fonts and the logo stay.
  Chosen in Settings, seen at once, kept with the viewer's preferences. Three levels, each building on the one before:
  1. *Ready-made themes.* A short list, each fixing every colour: today's look (the default), a light one, and a few others.
  2. *Accent colour.* Keep a theme and change only its shared highlight colour (today gold): primary buttons, selected
     rows, bars, focus outlines. Text on it stays readable by itself (dark or light).
  3. *Custom.* Start from a theme and set each colour, grouped in plain words: backgrounds, borders, text, accent,
     warning and delete, and the event colours (kill, death, assist, others') on the timeline and in the list.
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

- **Riot: what is left after registering.** Voidrec is registered on the Riot Developer Portal as a *personal* product (App ID
  932731, 2026-12-30). It said "approved" straight after sending, so probably no person has read it. Still open:
  - The three questions in its description have no answer yet: is "Void" (a word from League's lore) fine in the name, are the
    game's own pictures (Community Dragon) fine, and may Voidrec be sold for a one-time price (Riot lists only subscriptions and
    donations/crowdfunding). Ask Riot's developer support before deciding the price model.
  - Riot means *personal* for the developer or a small private group. Before a wider or paid release, apply for *production*: that needs
    a website on a domain of our own, with terms of service and a privacy policy.
  - Never write that Riot approves of Voidrec (their rules forbid it, registered or not). Riot's "isn't endorsed by Riot Games..."
    disclaimer must stay visible: at the bottom of the README, of Settings and of the website
    (https://antzelino.github.io/voidrec-website/).
  - The portal also made an API key. Voidrec does not use it: never put it in the code or the repo.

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
