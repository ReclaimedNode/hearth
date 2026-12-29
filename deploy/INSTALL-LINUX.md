# Hearth on a Linux VM: https://hearth.example.com

> **Installed before 2.3.0?** Your hub keeps the names it has: where this page says `hearth-hub`, `/opt/hearth-...`, `/etc/hearth-...` or a service
> called `hearth-...`, yours is `jarvis`, `/opt/jarvis-...` and so on. `/var/lib/hearth-changes` is `/var/lib/jarvis-family` there. An update never renames anything.

One Hearth for every phone, tablet and computer in the house. This page is one worked example: a virtual machine behind
a reverse proxy, with brain, voice and ears on other computers at home. **Every name and address on it is made up**; put
yours in. A simpler way in is [INSTALL.md](../INSTALL.md). The VM holds no models itself, and unless you allow a paid
service every model has to be on your own network. Hearth himself may read the web and search it through a SearXNG of
yours. The site is reachable only from inside your network.

```
browser (any device) --https--> reverse proxy 192.168.1.20 --http--> VM :4700 (Hearth)
                                                                        |-- brain  a model server, 192.168.1.50:8000
                                                                        |   (as many more as you like)
                                                                        |-- voice  a speech server, 192.168.1.60:8881
                                                                        '-- ears   the same one, or the VM itself
```

## 1. Make the VM (Proxmox, VirtualBox, Hyper-V, a NAS, or a small computer of its own)

- Debian 13 or Ubuntu Server 24.04/26.04, **1–2 vCPU, 2 GB RAM, 10 GB disk** (add 4 GB RAM and 6 GB disk for
  `--with-local-ears`). A fixed address on your home network (written as `VM_IP` below).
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
`--firewall` limits port 4700 and SSH to your home network with ufw; the installer finds out which one that is. `--with-local-ears` puts faster-whisper
on this VM's CPU, for a home without a speech server, or for when it is off (slower; one-time download from PyPI and Hugging Face).

## 3. The reverse proxy (NPMPlus as the example; Caddy, Traefik or nginx do the same)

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

- **The DNS server at home** (your router, Pi-hole, AdGuard Home, Technitium): `hearth.example.com` points to the reverse proxy, here `192.168.1.20`.
- **Cloudflare**: add **no** record for `hearth`. (Only the DNS-challenge TXT record, which the proxy creates and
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

| Where | What | Needed for | How |
|---|---|---|---|
| VM | Python 3.9+ (stdlib only) | everything | ships with Debian/Ubuntu |
| VM | systemd, curl | service + installer checks | ships with Debian/Ubuntu |
| VM | ufw | `--firewall` (optional) | `apt install ufw` |
| VM | Chromium | preflight live mute + no-WebGL checks (optional) | `--with-chromium` |
| VM | python3-venv, faster-whisper + 2 Whisper models | ears on the VM itself (optional) | `--with-local-ears` |
| the reverse proxy | a proxy host + a Let's Encrypt cert (DNS challenge) + a list that lets only your network in | https, so microphones work | step 3 |
| your DNS server | `hearth.example.com` → the reverse proxy | the name | step 4 |
| Cloudflare | API token for the DNS challenge; **no** public record | the cert | your Cloudflare dashboard |
| a computer that can run a model | a model server with an OpenAI-style address (llama.cpp, vLLM, Ollama, LM Studio, oMLX, ...) | the brain | `sudo ./deploy/setup.sh model`; which model: `deploy/MODELS.md` |
| more of them (optional) | other models, straight or through a router such as LiteLLM | "switch to ..."; another one steps in when the first is off | Settings, Brains |
| a computer for speech (optional) | a speech server with an OpenAI-style address, for example mlx_audio with Kokoro and Parakeet | voice + hearing | without it: `--with-local-voice`, `--with-local-ears` |
| the VM, or any other machine | SearXNG with `json` in `search.formats` | web search | `--with-search` sets one up |
| VM | outbound internet (HTTP/HTTPS) | reading pages, imports | needed for the web abilities |
| each device | a current browser (Safari, Chrome, Edge, Firefox) | the page | nothing to install |

If a speech server is down, the page falls back to the device's own on-device voice. If the ears are
down and `--with-local-ears` is not installed, typing still works. Preflight tells you which.

## Day to day

- Notes: put your `.md` files in `/opt/knowledge-galaxy/notes/` (sub-folders become groups), then
  `sudo systemctl restart knowledge-galaxy` (it rebuilds the index on start; "remember that …" adds notes live).
- Logs: `journalctl -u knowledge-galaxy -f`; outbound connections: `/opt/knowledge-galaxy/logs/outbound.log`.
- Brains, voices, ears, people: `/opt/knowledge-galaxy/config.json`, then restart.
