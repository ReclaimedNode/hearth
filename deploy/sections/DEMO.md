## A public demo hub: for trying the app, or for an app store's reviewer (2.4.0)

A hub trusts the home network and lets the rest of the world in only through Cloudflare Access. Somebody who only wants to try the app has neither. This
makes a hub of its own for them, with one made-up person in it, on the open internet.

**Use a machine of its own for it, with no way into your home network. Never do this to a family's hub.**

What visitors get: a conversation, reminders, timers, lists, the assistant's memory and the sample notes. They all share one account and one conversation,
so the welcome message asks them to say nothing private, and every night at 09:00 UTC everything is emptied, down to the sample notes.

What isn't there: the main page and the Settings page, the web, the house, mail, calls, texts, the Workshop, films, website teardowns, app connections and
computers. Only the addresses the phone app uses are answered (`demo_mode.py` has the list). The Mac app shows the main page, so it can't use a demo.

### Set it up
1. Install the hub on that machine and give it a model that you don't mind strangers using. If it costs money, set a monthly limit at the provider: a demo
   answers at most 600 questions a day, all visitors together.
2. In `config.json`, under `"server"`: `"public_name": "demo.example.org"` and `"trusted_proxies": ["<the web proxy's address>"]`.
3. Make the one person, then turn it on:
```
sudo ./deploy/install.sh --family "Guest:adult" --family-name Demo --family-db sqlite
sudo ./deploy/setup.sh family --demo on
```
It prints the name and a long passphrase, once. If the hub is connected to anything real (a Home Assistant token, Google, a phone line, ...), it says what,
and changes nothing. A demo hub that gets such a key later doesn't start any more.

4. The web proxy. It must hand on the visitor's address and that it was https. With Caddy behind Cloudflare:
```
demo.example.org {
	reverse_proxy 127.0.0.1:4700 {
		header_up X-Real-IP {http.request.header.CF-Connecting-IP}
		header_up X-Forwarded-Proto https
	}
}
```
Let only Cloudflare's addresses reach that proxy (a firewall rule), or a visitor could make up an address. Without Cloudflare: `header_up X-Real-IP {remote_host}`.

### Afterwards
| | |
|---|---|
| A new passphrase (everybody is signed out) | `sudo ./deploy/setup.sh family --demo passphrase` |
| Empty it now | `sudo python3 deploy/family_setup.py --demo-reset` |
| Not a demo any more | `sudo ./deploy/setup.sh family --demo off` |
