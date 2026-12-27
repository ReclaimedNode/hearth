## Moving Hearth to your computer ("transfer to my machine")
Needs the shared database (Postgres on TrueNAS) set up first. Then Hearth can run on your Mac or Windows PC for a while,
for example while the server is updated, and come back afterwards. Only one Hearth runs at a time; the other steps aside.

**To move him to the computer you're at**
1. Open the Hearth page on that computer and say **"transfer to my machine"**, or press the **Running on: …** pill in the
   header → **Transfer to this computer**. Hearth asks first; say yes. (Only you may do this; `transfer.people` in
   config.json, default `["Sam"]`.)
2. Press **Download Hearth for this Mac / PC**. The download holds the Hearth code only: no keys, no notes.
3. Open it:
   - **Mac:** open the zip, right-click **Jarvis.command** → **Open** → **Open** (first time only: it isn't signed).
   - **Windows:** extract the zip, double-click **Install Jarvis.cmd**, then **More info → Run anyway** (first time only).
     Python is installed for you if it's missing (winget). It offers a firewall rule so the household can still reach
     Hearth while he's on your PC (LAN only; one Windows prompt).
4. The installer shows a **6-digit code**, and the Hearth page shows one too. If they match, press **Yes, the codes match**
   on the page. Only then are the settings (database password, keys) sent, encrypted, to that computer, and only to it.
5. The server saves everything to the database and steps aside; Hearth starts on your computer and the page you had open
   switches to **http://127.0.0.1:4700** by itself. Keep the installer's window open while he runs there.

**To send him back**
Say **"transfer back to the server"** (or the pill → **Transfer back**), or just close that window. The server takes over
again within about a minute, with everything you did on your computer.

**What runs where while he's on your computer**
- Hearth himself (the small server) runs on your computer. The brains, ears and voice stay where they are (your model
  servers, and the Mac with the voice), so your computer does very little work.
- Notes, people, reminders, sign-ins: from the shared database, saved back every few seconds.
- The rest of the household keeps using **https://hearth.example.com**: the server forwards them to your computer.
  If the server itself is switched off, that address is down until it's back (NPMPlus can only send them to a machine
  that's up).
- The self-hosted phone line stays on the server (Asterisk only listens there), so calls wait until Hearth is back.

**Next time**
The installer can leave a **Jarvis (this computer)** shortcut on the Desktop. It starts Hearth there again (and asks the
server to step aside). Starting at login is off by default: a transfer is meant to be temporary.
To remove it: delete `~/Jarvis` (Mac) or `%LOCALAPPDATA%\Jarvis` (Windows) and the shortcut.
