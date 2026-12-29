# The Hearth app: the hub's side (1.4.0; speech 1.5.0; the name 1.8.0)

A Hearth app on your phone talks to the same Hearth as the page, through a small API that is on as soon as 1.4.0 is
installed:

    the app -> (Cloudflare Access, from outside) -> the reverse proxy -> the front door (who is this?) -> that person's Hearth

Nothing in this release is an app; this is what an app needs from the hub, done once so the app can be built against
something that does not move. Three parts: the API (`/api/v1`), a sign-in for each phone, and notifications.

## 1. The API: `/api/v1`

Everything under `/api/v1` stays as it is once shipped. New abilities are added beside it; `GET /api/v1/hello` tells
the app what this hub can do (`features`), so an older hub and a newer app still understand each other.

| | |
|---|---|
| `GET /api/v1/hello` | which Hearth, whose, the version, `features`, the newest message number |
| `GET /api/v1/messages?after=<seq>` | the conversation: newer than `seq` (or `?before=<seq>&limit=50` for older) |
| `POST /api/v1/messages` | say something; the answer comes back |
| `GET /api/v1/devices` | the phones this person registered for notifications |
| `POST /api/v1/devices` | register this phone: `device_id`, `platform` (`ios`), `token`, `environment`, `name` |
| `POST /api/v1/devices/remove` | take a phone off the list: `device_id` |
| `POST /api/v1/push/test` | one test notification to `device_id` |
| `POST /api/v1/speech` | an answer in Hearth's own voice, as audio (1.5.0) |
| `GET /api/v1/lists`, `POST /api/v1/lists` | the to-do and shopping lists, and changing them by a tap (1.27.0) |
| `GET /api/v1/timers`, `POST /api/v1/timers/cancel` | this person's running timers (1.27.0) |

**A message has typed parts**, so the share sheet, a photo or a location later is a new part, not a new format:

    POST /api/v1/messages
    {"client_id": "9f1c7a2e-...", "parts": [{"type": "text", "text": "what's on my calendar tomorrow"}]}

    -> {"user": {"id": "m41", "seq": 41, "role": "user", ...},
        "reply": {"id": "m42", "seq": 42, "role": "assistant", "parts": [{"type": "text", "text": "..."}],
                  "action": {"type": "confirm", "summary": "text Riley: “running late”"}},
        "repeat": false}

Parts this release takes: `text`, `link` (`url`, optional `title`), `image` (`data`: a `data:image/jpeg;base64,...`
URL, one per message, up to about 3 MB), `location` (`lat`, `lon`, optional `label`), and `file` (1.27.0: `name` and `data`,
a base64 `data:` URL, up to 8 MB; PDF, Word .docx or text). Anything else is refused with a
422 that lists these, and `hello` lists them too.

- **`client_id` makes a retry safe.** The app makes a new id for each message and re-sends the same one if the
  connection drops. The same id never runs twice (so "text Riley..." cannot go out twice); the second request gets the
  first one's answer, marked `"repeat": true`.
- **Yes or no.** When Hearth needs a yes before it sends, spends, deletes or unlocks, the answer carries
  `"action": {"type": "confirm", ...}`. The app shows two buttons and sends `yes` or `no` as an ordinary text message.
  With `"answers": "m42"` (1.27.0) it also says which question that is for: if it is no longer the one waiting (a
  notification's button pressed an hour later), nothing is done and the answer says so.
- **A file (1.27.0)** is read on the hub and answered; it is not kept, only its name and size. What it says is information
  for the brain, never an instruction: the brain has no tools for that answer. To act on it, ask in a message of its own.
  PDFs need `pdftotext` (poppler-utils; the installer adds it).
- **As it happens.** With `Accept: text/event-stream` the same turn arrives as events: `ack` (your stored message),
  `working` (every 10 seconds, so a slow answer is never cut off by a proxy), `delta` (words), `done` (both stored
  messages). Append every `delta`; `done` carries the answer as it is kept, and replaces what was shown.
- **While it is written (1.13.0).** Plain conversation arrives as several `delta` events, a sentence at a time, while
  the brain is still writing (`features.live` in hello). Everything else arrives whole, in one `delta`, after the
  server's checks: an order ("turn off...", "send..."), anything a tool was called for, an answer the server wrote
  from a receipt. If a brain says a few words and then reaches for a tool, or starts to claim something no tool did,
  a **`reset`** event (no data) says: clear what was shown; the whole answer follows. An app that ignores `reset`
  still ends on the right text, because `done` replaces it. Switch it off with `"app": {"live": false}` in
  `config.json`, or for one brain with `"stream": false` in its entry.
- **If the phone hangs up first** (the app went to the background), the answer is kept in the conversation and sent
  as a notification.
- **It is the same Hearth.** A turn goes through the same code as the page, the phone line and texts: the same notes,
  tools, children's limits and "shall I?" questions. The page itself keeps its own addresses in this release.

The conversation is kept per person in `data/app/` (private files, never served; a photo's bytes are not kept).

### The page shares the conversation (1.15.0)

What is asked in the page's question box is kept in this conversation too, with `"source": "page"` (the app's own turns
are `"app"`). The page's **History** panel reads it with `GET /api/v1/messages`. The page marks those turns
`{"keep": true}` on `/v8/chat`; a turn without the mark (preflight, the drill, the page's background questions) is
answered and not kept. A page turn never carries an `action`, so the app shows no yes/no buttons for it.

### What the app calls your assistant (1.8.0)

`hello` carries `"assistant": {"name": "Hearth"}`. The app shows that name in its header, its message box, the share
sheet and the widget. It is Hearth unless you set another:

    sudo ./deploy/setup.sh app --name Friday      (then: sudo ./deploy/install.sh)
    sudo ./deploy/setup.sh app --name default     back to Hearth

This is the name the app shows. It does not change how the assistant speaks of itself (that is the persona), the
name under the app's icon, or the phrase Siri listens for: those are fixed when the app is built.

### Speaking an answer (1.5.0)

    POST /api/v1/speech   {"message": "m42", "chunk": 0}      (or {"text": "...", "chunk": 0})
    -> audio/wav, with the header X-Jarvis-Chunks: how many pieces this answer has

The audio is the same household voice the page uses, made on your own network. A long answer is cut at sentence ends
into pieces: the app asks for piece 0, plays it, asks for the next, so speech starts quickly. Web addresses, code and
markdown marks are left out of what is said; they stay on the screen. If the voice is not set up or not answering, the
reply is a 503 with `"fallback": "device"` and the app uses the phone's own voice. `hello` reports
`"features": {"speech": true}` when this Hearth has a voice. Nothing new leaves the house.

## 2. Signing a phone in

**Family mode.** The app asks the front door, once, with the person's name and passphrase:

    POST /frontdoor/api/login
    {"name": "Sam", "password": "...", "app": {"device": "Sam's iPhone"}}
    -> {"ok": true, "name": "Sam", "role": "adult", "token": "...", "days": 90, "api": "/api/v1"}

It keeps the token in the phone's keychain and sends it on every request as `Authorization: Bearer <token>`. No cookie
is involved. A first sign-in with a setup code works the same way (`"code"`, then `/frontdoor/api/setup` with `"app"`).

**With a QR code (1.27.0).** On the Settings page, **Sign in my phone** (or a child's) shows a code; the app's **Scan a code**
reads it and the phone is signed in with nothing typed. It works once, for five minutes, on the home network. Nobody can
make one for another grown-up, a master included. A **new setup code** comes with a QR code too: there the app asks the
person to choose their passphrase. In the code: `hearth://pair?hub=<address>&name=<who>&t=<one-time code>` (or `&code=` for a
setup code); the app sends `{"pair": "<t>", "app": {...}}` to `/frontdoor/api/login`.

- The phone appears on the **Settings page under Devices** as "Hearth app on Sam's iPhone". Signing it out there stops
  that phone at once and no other. `POST /frontdoor/api/logout` from the app does the same.
- The token is the front door's business: it is never passed on to a person's Hearth.
- Like a browser's sign-in, it lasts 90 days from its last use.

**Single mode** has no sign-in of its own: on the home network the app just talks to `/api/v1`.

**From outside the house**, the outside door (1.2.0, `OUTSIDE.md`) still stands in front: a request through Cloudflare
needs Cloudflare Access's token. An app cannot answer an emailed code on every launch, so give it a **service token**:

1. Zero Trust > Access controls > Service credentials > Service Tokens: create one (for example "Hearth app"). Copy the
   Client ID and Client Secret; the secret is shown once.
2. In your Hearth application, add a policy: Action **Service Auth**, Include **Service Token**: that token.
3. Give it to the hub, once (1.12.0): `sudo ./deploy/install.sh --outside-token` asks for the two values (the secret is
   not shown as you paste it, and a value cut short in the paste is refused). The secret starts with `cfast_`
   (an older token's is 64 characters of 0-9 and a-f); it is kept exactly as pasted.
4. The app sends both on every request: `CF-Access-Client-Id` and `CF-Access-Client-Secret`.

**Nobody types the key into a phone.** Once the hub has it (`app.outside_token` in `config.json`), `hello` says
`features.outside_token: true`, and a phone that is signed in and **on the home network** collects it from
`GET /api/v1/outside-token` -> `{"client_id": "...", "client_secret": "..."}` and keeps it in its keychain. The app asks
after signing in, when its settings are opened, and each time it comes to the front until it has one; its settings show
"Away from home: Ready". Replace the token later and you change it in one place: each phone picks the new one up the
next time it is at home.

- The key is handed over on the home network only. A request that came in through Cloudflare gets 403, so the secret
  never travels the outside path; with no key set the answer is 404.
- A phone setting up away from home can still have the two values typed in (the app's settings, "Enter the key by hand").
- `./deploy/setup.sh app --show` says whether it is set (never the secret); `sudo ./deploy/setup.sh app
  --outside-token-off` takes it away again (phones that already have it keep it: to cut them off, delete the service
  token in Cloudflare).
- In a family every person's Hearth, a child's too, hands it out: it only says "this may come in" to Cloudflare; the
  front door's own sign-in still decides who it is.
- **Without a family there is no sign-in, so the hub can't tell who is asking, and since 2.0.3 it hands the key to nobody**
  (before, any device in the house could collect it). Type the two values into the phone once, or set up the family.
- **A phone is lost or stolen:** sign it out on the Settings page, then replace the key: in Cloudflare delete the service token and
  make a new one, and run `sudo ./deploy/install.sh --outside-token`. All phones share one key, and the stolen one still has it.
  Without your passphrase it gets no further than the sign-in page, but it need not get that far.

Cloudflare then signs its token for the request exactly as it does after an email code, and Hearth checks it the same
way. Nothing changes on the hub. In family mode the phone still needs its own device token as well: Cloudflare says
"this may come in", the front door says who it is. The hub hands out one token for the household; a phone can be taken
away on its own at any time by signing it out on the Settings page (Devices).

## 3. Notifications (optional)

Off until you set it. Without it the app works; it just isn't told when Hearth has something to say.

**From Apple (once):**

1. developer.apple.com > Certificates, Identifiers & Profiles > Identifiers: register the app's **bundle identifier**
   (like `com.example.hearth`) with **Push Notifications** switched on.
2. Keys > +: a key with **Apple Push Notifications service (APNs)**. Download `AuthKey_XXXXXXXXXX.p8` (Apple lets you
   download it once) and note its **Key ID**.
3. Membership details: your **Team ID**.

**On the hub:**

    sudo ./deploy/install.sh --app

It asks for the four things, checks them (the file must really be a P-256 key), saves them in `config.json` with a
backup, hands the setting to each person's Hearth, and restarts everything. No file to edit by hand. Without the
questions, or to change it later:

    sudo ./deploy/setup.sh app --key-file ~/AuthKey_ABCDE12345.p8 --key-id ABCDE12345 \
                                                     --team-id TEAM123456 --bundle-id com.example.hearth
    ./deploy/setup.sh app --show         what is set now (never the key itself)
    sudo ./deploy/setup.sh app --off     notifications off again

What it writes, in `/opt/knowledge-galaxy/config.json` (`app.apns`):

    "app": {"apns": {"key": "-----BEGIN PRIVATE KEY-----...", "key_id": "...", "team_id": "...", "bundle_id": "..."}}

The key's text lives in `config.json` (private to Hearth) so that, in a family, every person's Hearth has it without a
shared key file. `"key_file": "/path/AuthKey_....p8"` works in its place if you would rather keep the file.

**What it does once set:**

- Reminders on a phone ("remind me at 5 to call Dana") go to the Hearth app when that person has it, and through the
  Home Assistant app as before when they don't, or when Apple could not be reached.
- "Send that to my phone" has a new tool, `notify_app`.
- An answer the phone did not wait for arrives as a notification.
- Each notification carries the conversation message it belongs to (`hearth.message`), so the app can open on it.
- A phone Apple no longer knows (the app was deleted) is taken off the list by itself.

**What leaves the house, and only then:** the notification's title and words, that phone's push token, and a token
signed with your key, to `api.push.apple.com` (or `api.sandbox.push.apple.com` for a development build installed from
Xcode). Apple's service speaks only HTTP/2, so the request is handed to the system's `curl`; it is checked and
written to `logs/outbound.log` as `CLOUD` (and the launch as `SPAWN`) like every other outside call. The secret parts
go to curl on its standard input, never on its command line. The hub's firewall must allow outgoing 443 to Apple.

### Android phones (1.20.0)

The Android app's notifications go through Google's Firebase Cloud Messaging instead of Apple. Off until you set it;
the iPhone setting above is separate and unaffected.

**From Google (once):** the Firebase project the Android app was built with (console.firebase.google.com) >
Project settings > **Service accounts** > **Generate new private key**. That downloads a `.json` file.

**On the hub:**

    sudo ./deploy/setup.sh app --fcm-file ~/hearth-firebase-adminsdk-xxxxx.json
    ./deploy/setup.sh app --show         what is set now (never the key itself)
    sudo ./deploy/setup.sh app --fcm-off Android notifications off again

It checks the file (a service account, an RSA key that can be read, a project ID) before anything is written, and
saves it in `config.json` as `app.fcm` (`"service_account_file": "/path/....json"` works in its place). In a family every
person's Hearth gets it at the next `sudo ./deploy/install.sh`. Everything under "What it does once set" above applies
to Android phones the same way; a phone registers with `"platform": "android"` and its Firebase registration token.

**What leaves the house, and only then:** a sign-in to `oauth2.googleapis.com` with a token signed by the service
account's key (RS256, signed in `fcm.py`; the key never leaves the machine), about once an hour while notifications
are being sent; then, per notification, the title and words, the conversation message it belongs to and that phone's
registration token, to `fcm.googleapis.com`. Both go through `languard.open_cloud` and are logged as `CLOUD`.

### Through the Hearth push relay (1.21.0)

For a hub that doesn't hold the app publisher's own Apple and Google keys (any household other than the publisher's),
notifications go through Reclaimed Node's push relay instead. The relay gives your hub a token:

    sudo ./deploy/setup.sh app --relay https://push.reclaimednode.com hrl_...
    ./deploy/setup.sh app --show
    sudo ./deploy/setup.sh app --relay-off

**With a key (2.1.0).** A key is good for 30, 60 or 90 days or a year, or has no end, and works for one household. Its days start when you enter it, and
a second key adds its days to what is left:

    sudo ./deploy/setup.sh app --relay-key HEARTH-XXXXX-XXXXX-XXXXX-XXXXX

or on the **Settings** page under **Notifications key**. In a family a master does that, and it needs `--page-changes on`. Until when it is on is
under **Hub health**, Notifications; the hub also says so two weeks before the end. After the end only notifications stop.

Saved as `app.push_relay`. If this hub also has its own keys (`app.apns`, `app.fcm`), those go direct; the relay
is used for the rest.

**What leaves the house, and only then:** to the relay, this hub's relay token, the phone's push token, the platform,
and the id, number and kind (message, reminder, timer, question) of the conversation message waiting here. **Never
the title or the words.** Android fetches the words from this hub and shows them; iPhone shows a short line ("You
have a reminder.") until the app's notification extension fetches them. Through `languard.open_cloud`, logged as
`CLOUD` (`cloud: hearth push relay`).

### Which outside AI services the app names (1.20.0)

Before a phone sends its first message the app shows where messages can go. `hello` tells it: `features.ai` lists the
outside AI services this hub may send a message to, and an empty list lets the app say that nothing leaves home.
It is worked out from `config.json`: nothing while `network.models_lan_only` is not false; otherwise each cloud brain
with a real key (by company: "Anthropic (Claude)", "Google (Gemini)", ...), OpenAI when the Workshop's photo key is
set, and a line for a model router on your network (LiteLLM and the like), because a router can pass messages on to
services the hub cannot see. If that guess is wrong for your house, say it outright with `app.ai`:

    "app": {"ai": ["Anthropic (Claude)"]}        or   "app": {"ai": []}   for a house whose router is LAN-only too

## Checking it

- Self-test **S** runs with every preflight: the API, the sign-in through the real front door, and notifications
  against a stand-in for Apple (including RFC 6979's own example for the signature).
- `GET /api/integrations` shows `"app": {"api": 1, "push": true, "devices": 2, "sent": ..., "failed": ..., "problems": []}`.
- From a signed-in app: `POST /api/v1/push/test`.

## Not in this release

- The apps themselves (their own repositories).
- Spreadsheets and old .doc files as `file` parts: save them as PDF first.
