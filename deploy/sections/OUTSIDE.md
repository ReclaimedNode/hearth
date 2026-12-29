# Using Hearth from outside the house (Cloudflare Access)

Hearth answers the home network only. From 1.2.0 there is one way in from the internet, and it is off until you set it:

    phone on cellular -> Cloudflare (Cloudflare Access: its own sign-in) -> your reverse proxy -> Hearth (its own sign-in)

Cloudflare asks who you are first (a one-time code to your email). Only then does the request reach your house, and it
carries a token Cloudflare signed for your application. Hearth checks that token on every request: the signature
against your team's published keys, that it is for your application, and that it has not expired. No token, a bad
one, or someone else's Cloudflare account in front of your address: refused, as before.

At home nothing changes: your DNS at home points the name straight at the reverse proxy, so home devices never go through
Cloudflare and never see its sign-in.

## 1. Cloudflare (once)

1. Zero Trust > Settings: note your **team domain** (`yourteam.cloudflareaccess.com`).
2. Zero Trust > Integrations > Identity providers: add **One-time PIN** (a code by email; no accounts to create).
3. Zero Trust > Access controls > Applications > Create new application > Self-hosted and private.
   Public hostname: `hearth` . `example.com`. No wildcard.
4. Policy: Action **Allow**, Include **Emails**: each person who may use Hearth from outside. Everyone else is denied.
5. Open the application > Additional settings: copy the **Application Audience (AUD) Tag**.
6. DNS: a proxied (orange cloud) record for `hearth`, like your other public names. Create the application first, so
   the name is never public without the sign-in in front of it.

## 2. Your network

- The reverse proxy (NPMPlus, Caddy, nginx, ...): the proxy host for `hearth.example.com` -> the VM, port 4700 (the one you already have for home use).
- The DNS at home: keep `hearth.example.com` pointing to the reverse proxy so the house goes direct. Preflight still fails loudly if the
  VM itself resolves the name to a public address.
- The gateway should accept web traffic from Cloudflare's addresses only. That stops anyone reaching the proxy directly;
  the token check is what stops other Cloudflare customers.

## 3. Hearth

    sudo ./deploy/install.sh --outside

It asks for the two values (team name, AUD tag), checks them, saves them in the right place in `config.json` (with a
backup), hands them to the family front door, and restarts everything. No file to edit by hand.

Without the questions, or to change it later without a full install:

    sudo ./deploy/setup.sh outside --team yourteam --aud <the AUD tag>
    sudo systemctl restart knowledge-galaxy hearth-frontdoor      (hearth-frontdoor only in family mode)

    ./deploy/setup.sh outside --show         what is set now
    sudo ./deploy/setup.sh outside --off     close the door again (then restart as above)

What it writes, inside `"server"` in `/opt/knowledge-galaxy/config.json`:

    "cloudflare_access": {"team_domain": "yourteam.cloudflareaccess.com", "aud": "<the AUD tag>"}

Preflight shows `outside door: Cloudflare Access is set`, and self-test **Q** checks the door itself.

## What to expect

- **Two sign-ins from outside** in family mode: Cloudflare's code, then your Hearth passphrase. Cloudflare's lasts as
  long as the application's session (24 hours by default); Hearth's as before.
- **Single mode has no sign-in of its own**, so from outside Cloudflare's is the only one. Keep the email list short.
- Things that need a computer on the home network stay that way: pairing a computer for screen takeover, and a Hearth
  that has been transferred to someone's machine, are not reachable from outside.
- Hearth fetches your team's signing keys from `https://<team_domain>/cdn-cgi/access/certs` (logged as CLOUD in
  `logs/outbound.log`), keeps them for an hour, and fetches again when Cloudflare rotates them.
- If Cloudflare cannot be reached for keys, outside requests are refused until it can. Home use is unaffected.
