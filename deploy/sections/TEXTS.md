## Texts: Hearth sends iMessages through the family Mac

*Optional: an alternative to the Hearth app for Apple households. Most homes don't need it; the app does the same job without an extra machine.*

Hearth texts from its **own Apple ID**, signed in to Messages on a Mac that stays on. Free: no carrier
registration, no per-message fees. Texts arrive as blue iMessages from the Hearth address (save it as "Hearth").

```
Hearth on the VM --home network only, token--> Hearth Texts on the Mac --> Messages (Hearth's Apple ID) --> iPhones
```

### 1. On the Mac (logged in as the user whose Messages is signed in as Hearth)
Copy the folder from the VM and run the installer as yourself (not sudo):
```
scp -r you@HUB_IP:/opt/knowledge-galaxy/deploy/imessage ~/hearth-imessage && bash ~/hearth-imessage/install-mac.sh --hub HUB_IP
```
(`HUB_IP` is the address of the machine Hearth runs on, for example 192.168.1.40.)
macOS asks once to let **python3 control Messages**: click **OK** (or later: System Settings > Privacy & Security >
Automation > python3 > Messages). If the macOS firewall is on, allow python3 incoming connections. The installer prints
the command for the VM and a **token**.

### 2. On the VM
```
sudo ./deploy/setup.sh texts --url http://MAC_IP:4790
```
Paste the token when it asks (it isn't shown). Every family member's Hearth is connected and restarted.

### Using it
* "Text Riley that I'm running late", "text me the grocery list", "text +1 415 555 0199 …". Hearth shows who and
  what and sends only after you say yes. Names come from the phones on the Settings page (the first one listed).
* Children's Hearth can't text unless a parent switches **Send messages** on for them on the Settings page.
* **Text Hearth back.** Each family member can text the Hearth address; their own Hearth answers by text (same tools,
  same yes-before-acting, a child's same limits). Reply "yes" to approve something it asks about. Only texts from the
  phones on the Settings page are read, each by that person's own Hearth; anyone else's are ignored. This needs **Full
  Disk Access** for Hearth Texts on the Mac (re-run install-mac.sh: it prints the exact steps). macOS gives that access
  to the Mac's python3 as a whole, which is fine on a Mac kept for Hearth but not on a personal one.
  Group chats and tapbacks are never answered, only one-to-one texts. Ask "are texts
  working?" to check. Off switch: `"replies": false` in `texts.imessage`.
* **Text reminders**: "text me at 5 to call Dana" arrives as an iMessage on your own phone.
* The Mac answers only the hub's address with the token; its log (~/Library/Logs/JarvisTexts.log) keeps who and when,
  never the words. A Hearth transferred to someone's computer texts through the hub's copy, not by itself.
