## Phone calls on your own line (Asterisk; replaces Retell)

Hearth places and answers calls himself. Asterisk on the hub VM carries the call, Parakeet hears, the household brain
thinks, and Kokoro speaks. The only outside piece is a **SIP carrier** for a real phone number. People can keep
dialling your Google Voice number: forward it to the carrier number.

**1. Pick a SIP carrier and get a number (a "DID").** Any carrier with SIP registration works, for example VoIP.ms,
Telnyx, Flowroute or Callcentric. You need from them: the SIP server name, a SIP username and password (a "sub-account"),
and the number. Check how they want numbers dialled: `+12125551234`, `12125551234` or `2125551234`.

**2. Fill in config.json** (`/opt/knowledge-galaxy/config.json`). Type the carrier password in yourself.
```json
"telephony": {
  "provider": "asterisk",
  "callback": "+1XXXXXXXXXX",            // your cell: reminder/briefing calls ring it; the only phone allowed to call in
  "pin": "4 digits",                      // asked whenever you call Hearth, and on his calls to you before he does what you order
  "person": "Sam",
  "asterisk": {
    "caller_id": "+1XXXXXXXXXX",          // the carrier number (your DID)
    "number_format": "e164",              // or "11digit" / "10digit", whatever the carrier wants
    "inbound": false,                     // true = you can ring Hearth from your cell (PIN required)
    "carrier": {"server": "sip.example.com", "username": "123456_hearth", "password": "…",
                "external_ip": "auto", "local_net": "192.168.1.0/24", "match": "the carrier's SIP server (or its IPs)"}
  }
}
```
**3. Install Asterisk** on the hub VM: `sudo /opt/knowledge-galaxy/deploy/phone/install-asterisk.sh`. It writes the
Asterisk files, puts a random ARI password into config.json for you (you never type it), and restarts Asterisk and
Hearth. Then `sudo asterisk -rx "pjsip show registrations"` should say **Registered**.

**4. UniFi (Dream Machine).** Nothing to forward. The line registers out to the carrier (refreshed every
25 seconds), so incoming calls come back on that path, and Hearth's audio goes out first so the carrier's audio can
return the same way.
- `"external_ip": "auto"` (the default) is right for a home connection whose public IP changes. The installer adds a
  small timer, `hearth-public-ip.timer`, that asks the carrier's own STUN server (stun.telnyx.com) for your public
  address every 5 minutes and updates Asterisk when it changes (never during a call). A static business line can put
  its fixed IP or DNS name there instead.
- Turn off SIP ALG if your UniFi version shows it. On current UniFi it is usually off already.
- **Never forward 8088** (ARI, the door that runs the calls; it listens on 127.0.0.1 only) and never 5432.
- Only if calls connect but you hear nothing from the other side: forward UDP 10000-10100 to the hub VM, limited to
  the carrier's media addresses.

**Recording (only when you ask).** Say it in the request: "call Bob's Plumbing and record the call". Hearth tells you
it will record when it asks to dial, and the first thing it says on the call is "This call may be recorded." The WAV
stays on this machine (Asterisk's spool), plays from the call card, and is deleted after 30 days. Calls to yourself
and the family are never recorded. (Many US states allow one party to record; some require everyone's consent, which the
opening line asks for. Check the rule where you and the other person are. Not legal advice.)

**5. Google Voice.** Google Voice → Settings → Calls → Call forwarding → add the carrier number as a linked number,
then turn forwarding to it on. Calls to your Google Voice number now ring Hearth's line. Leave `inbound` false if you
only want Hearth to place calls; with it false, forwarded calls are hung up straight away.

**Try:** "call Luigi's and book a table for four at seven" (Hearth asks first, then rings), "call me in 20 minutes
to remind me about Dana", "what calls are on the line?", "hang up". Every call ends with a card on the screen and,
with Telegram paired, a message on your phone.

**Limits.** There's about a 1.5 to 3 second pause before each reply (ears, then brain, then voice, one after
another). Talking over Hearth stops him. Hearth never dials 911 or premium-rate numbers, and only calls US and
Canadian numbers unless you set `allow_international`. Each call is capped at `max_minutes` (10 by default).
