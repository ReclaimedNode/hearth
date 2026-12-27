# Hearth on a Linux VM: https://hearth.example.com

> **Installed before 2.3.0?** Your hub keeps the names it has: where this page says `hearth-hub`, `/opt/hearth-...`, `/etc/hearth-...` or a service
> called `hearth-...`, yours is `jarvis`, `/opt/jarvis-...` and so on. `/var/lib/hearth-changes` is `/var/lib/jarvis-family` there. An update never renames anything.

One Hearth for every phone, tablet and computer in the house. The VM holds no models: brain, voice and ears are
your LAN servers, and no model may ever be on the internet. Hearth himself may read the web and search it through
your SearXNG (192.168.1.208:8888). The site is reachable only from inside your network.

```
browser (any device) --https--> NPMPlus 192.168.1.206 --http--> VM :4700 (Hearth)
                                                                  |-- brain  gpu-box 192.168.1.230:8000 (DeepSeek, vLLM)
                                                                  |   also GPU-BOX-2 .204, Mac Studio oMLX .220
                                                                  |-- voice  OFFICE-MAC 192.168.1.6:8881 (Kokoro)
                                                                  '-- ears   OFFICE-MAC 192.168.1.6:8881 (Parakeet)
```

## 1. Make the VM (Proxmox)

- Debian 13 or Ubuntu Server 24.04/26.04, **1–2 vCPU, 2 GB RAM, 10 GB disk** (add 4 GB RAM and 6 GB disk for
  `--with-local-ears`). VLAN 10 on vmbr2, a static IP (written as `VM_IP` below), qemu-guest-agent if you like.
- It needs nothing else to *run*. Python 3 ships with both distros.

## 2. Install

```
scp hearth-linux-*.tar.gz you@VM_IP:~
ssh you@VM_IP
tar xzf hearth-linux-*.tar.gz && cd knowledge-galaxy
sudo ./deploy/install.sh --with-chromium --firewall
```

The installer copies everything to `/opt/knowledge-galaxy`, creates a `hearth-hub` system user, installs and starts the
`knowledge-galaxy` systemd service, and runs `preflight.py`. Run it again to upgrade: your `config.json`, `notes/`,
voice cache and logs are kept.

### Upgrades straight from GitHub (optional, once)

Instead of copying a release file over for every upgrade, keep a git clone on the VM and upgrade with one command.
The repo is private, so the VM gets its own **read-only** key (a deploy key): it can fetch this one repo and nothing else.

```
ssh-keygen -t ed25519 -f ~/.ssh/hearth_deploy -N "" -C "hearth-vm deploy key"
cat ~/.ssh/hearth_deploy.pub
```

Add that one line on GitHub: the repo > Settings > Deploy keys > Add deploy key. Leave "Allow write access" off. Then:

```
GIT_SSH_COMMAND="ssh -i ~/.ssh/hearth_deploy -o IdentitiesOnly=yes" git clone git@github.com:OWNER/REPO.git ~/hearth
cd ~/hearth && git config core.sshCommand "ssh -i ~/.ssh/hearth_deploy -o IdentitiesOnly=yes"
```

From then on, every upgrade is:

```
cd ~/hearth && ./deploy/update.sh
```

It pulls the newest code (fast-forward only; it stops if the clone has local changes), shows the version change, and
runs the installer. From 1.7.0 Hearth can do this when you tell it to ("Hearth, update yourself"): switch it on once with
`sudo ./deploy/install.sh --self-update` (`deploy/sections/UPDATE.md`). Installer options pass through: `./deploy/update.sh --keys-only claude`. Run it as yourself, not
with sudo; it asks for sudo only for the install step.

Options: `--with-chromium` lets preflight run its two live-browser checks (otherwise they WARN).
`--firewall` limits port 4700 to NPMPlus and 192.168.1.0/24 with ufw. `--with-local-ears` puts faster-whisper
on this VM's CPU as a fallback for OFFICE-MAC (slower; one-time download from PyPI and Hugging Face).

## 3. NPMPlus (192.168.1.206): Proxy Host

| field | value |
|---|---|
| Domain | `hearth.example.com` |
| Scheme / Forward host / port | `http` / `VM_IP` / `4700` |
| Block common exploits | on |
| Websockets | not needed |
| Access list | a list that **allows 192.168.0.0/16** (and 10.0.0.0/8 if you use it) and **denies all** |
| SSL | Let's Encrypt via **DNS challenge, Cloudflare** (API token with Zone:DNS:Edit), Force SSL, HTTP/2 |

DNS challenge is the point: Let's Encrypt never needs to reach the site, so it can stay invisible from the internet.
If `/hear` ever returns 413, add `client_max_body_size 4m;` under Advanced.

## 4. DNS

- **Technitium**: add `A hearth.example.com -> 192.168.1.206` in your example.com zone.
- **Cloudflare**: add **no** record for `hearth`. (Only the DNS-challenge TXT record, which NPMPlus creates and
  removes itself.) Hearth has no login, so it must never be public. Preflight checks this: if the name ever
  resolves to a public address it fails loudly. Hearth itself refuses any request that arrives through Cloudflare.
- **From outside the house** (optional, 1.2.0): the one exception is Cloudflare Access, with its own sign-in in
  front and a signed token Hearth checks on every request. Then you do add a proxied record. `deploy/sections/OUTSIDE.md`.

## 5. Check it

```
cd /opt/knowledge-galaxy
sudo -u hearth-hub python3 preflight.py          # ends: LATENCY BUDGET ... / N pass, 0 fail, N warn
sudo -u hearth-hub python3 drill.py lan          # proves no MODEL traffic reaches the internet
sudo -u hearth-hub python3 drill.py web          # a web search: pages come from the internet, models stay on the LAN
```

Then open https://hearth.example.com on a phone: the galaxy draws, "Hello, sir." plays after the first tap,
and Hands-free / Hold to talk work because the page is https.

## Everything else that has to be installed or running

| Where | What | Needed for | Status today |
|---|---|---|---|
| VM | Python 3.9+ (stdlib only) | everything | ships with Debian/Ubuntu |
| VM | systemd, curl | service + installer checks | ships with Debian/Ubuntu |
| VM | ufw | `--firewall` (optional) | `apt install ufw` |
| VM | Chromium | preflight live mute + no-WebGL checks (optional) | `--with-chromium` |
| VM | python3-venv, faster-whisper + 2 Whisper models | ears on the VM itself (optional) | `--with-local-ears` |
| NPMPlus 192.168.1.206 | proxy host + Let's Encrypt cert (DNS challenge) + LAN access list | https, so microphones work | to add (step 3) |
| Technitium | `hearth.example.com` A record → 192.168.1.206 | the name | to add (step 4) |
| Cloudflare | API token for the DNS challenge; **no** public record | the cert | you likely have one already |
| gpu-box 192.168.1.230 | vLLM serving `dsv41-flash` on :8000 | the brain (boot) | running |
| GPU-BOX-2 192.168.1.204 | vLLM serving Qwen4-35B-A3B on :8000, reached through LiteLLM (192.168.1.209:4000, model `qwen`) | "switch to the second brain" | running |
| Mac Studio 192.168.1.220 | TensorFold serving DeepSeek-V4.1-Flash on :8001, reached through LiteLLM (model `main-mac`) | "switch to studio" | running |
| OFFICE-MAC 192.168.1.6 | mlx_audio on :8881 with Kokoro-82M (voice) and Parakeet (ears) | voice + hearing | running |
| SearXNG LXC 192.168.1.208 | SearXNG on :8888 with `json` in `search.formats` | web search | running, JSON on |
| VM | outbound internet (HTTP/HTTPS) | reading pages, imports | needed for the web abilities |
| each device | a current browser (Safari, Chrome, Edge, Firefox) | the page | nothing to install |

If a speech server is down, the page falls back to the device's own on-device voice. If OFFICE-MAC's ears are
down and `--with-local-ears` is not installed, typing still works. Preflight tells you which.

## Day to day

- Notes: put your `.md` files in `/opt/knowledge-galaxy/notes/` (sub-folders become groups), then
  `sudo systemctl restart knowledge-galaxy` (it rebuilds the index on start; "remember that …" adds notes live).
- Logs: `journalctl -u knowledge-galaxy -f`; outbound connections: `/opt/knowledge-galaxy/logs/outbound.log`.
- Brains, voices, ears, people: `/opt/knowledge-galaxy/config.json`, then restart.
