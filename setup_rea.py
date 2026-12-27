#!/usr/bin/env python3
"""Set up website teardowns: "Jarvis, reverse engineer igloo dot inc" (takeapart.py). Written for this project.

  python3 setup_rea.py            install what is missing, then take a small page of its own apart, as a test
  python3 setup_rea.py --check    install nothing, only say how things are

One npm package is installed, REA (Reverse Engineer Anything), in the version takeapart.py names, into ~/.jarvis-tools/rea and nowhere else; its install scripts are
not run. Node.js 22.23 or newer (or 24.22) and Chrome or Chromium have to be on this machine already. It also says whether OpenCode is here, which builds the
bigger apps; teardowns don't need it.

On a Linux hub "sudo ./deploy/install.sh --with-builders" does all of this. By hand it is: sudo -u hearth-hub python3 setup_rea.py (as the user Jarvis runs as, because
it goes into that home). Doing it twice does no harm.
"""
import http.server
import json
import os
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import name_link  # noqa: E402
import programs  # noqa: E402
import takeapart  # noqa: E402
from cleanchrome import Chrome  # noqa: E402

CONFIG = os.path.join(HERE, "config.json")
NODE_HELP = """     Install it and run this again:
       Debian, Ubuntu   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs
       macOS            brew install node@22"""


def good(text):
    print(f"  ✓ {text}")


def stop(text, more="", code=2):
    print(f"  ✗ {text}" + (f"\n{more}" if more else ""))
    sys.exit(code)


def config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def package(node):
    wanted, here, folder = f"REA {takeapart.REA_PIN}", takeapart.rea_version(), takeapart.home()
    if takeapart.rea_program() and here == takeapart.REA_PIN:
        return good(f"{wanted} is in {folder}")
    if "--check" in sys.argv:
        return stop(f"{wanted} is needed; here: {here or 'none'}")
    npm = programs.find("npm", beside=node)
    if not npm:
        return stop("npm is missing. It is part of Node.js: install that again")
    print(f"  … downloading {wanted} from the npm registry, about a minute")
    os.makedirs(folder, exist_ok=True)
    r = subprocess.run([npm, "install", "--prefix", folder, "--ignore-scripts", "--save-exact", "--no-audit", "--no-fund", f"rea-agents@{takeapart.REA_PIN}"], capture_output=True, text=True, timeout=900)
    if r.returncode or takeapart.rea_version() != takeapart.REA_PIN:
        return stop("npm could not install it:", (r.stderr or r.stdout)[-600:], 1)
    return good(f"{wanted} installed in {folder}")


class TestPage(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        script = self.path == "/hello.js"
        body = b"console.log('hello')" if script else b"<!doctype html><title>Hello</title><script src='/hello.js'></script>"
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if script else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def try_it(browser):
    """The clean browser opens a page from this very script, and REA has to find the one file it uses. -> None, or what went wrong"""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), TestPage)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with Chrome(browser, takeapart.home(), "the test of the setup", own_page=True) as chrome:
            chrome.page.go(f"http://127.0.0.1:{server.server_port}/")
            seen, why = takeapart.rea("inspect-web-page", (chrome.endpoint, chrome.page.target), "--observation-ms", "500")
        return why or (None if "/hello.js" in json.dumps(seen) else "REA did not see the page's script")
    except (OSError, RuntimeError) as e:
        return str(e)
    finally:
        server.shutdown()


def main():
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or CONFIG)        # from here on the lines use this household's name for its assistant
    takeapart.Host.cfg = cfg = config()
    print("Jarvis: setting up website teardowns")
    node = programs.node(cfg)
    version = programs.node_version(node) if node else ""
    if not takeapart.node_ok(version):
        stop(f"Node.js 22.23 or newer is needed; here: {version or 'none'}", NODE_HELP)
    good(f"Node.js {version} ({node})")
    package(node)
    browser = programs.chrome(cfg)
    if not browser:
        stop("a browser is missing", "     On the hub: sudo ./deploy/install.sh --with-chromium   On a Mac: install Google Chrome. Then run this again.")
    good(f"a browser: {browser}")
    builder = programs.find("opencode")
    good(f"OpenCode, for the bigger apps: {builder}") if builder else print("  - OpenCode is not here. Teardowns work without it; bigger apps need it: npm install -g opencode-ai@1.19.6")

    print("  … taking a small page apart")
    why = try_it(browser)
    if why:
        stop(f"the test went wrong: {why[:300]}", code=1)
    good("REA and the browser work together")
    print("""
Ready. Restart Jarvis and say, for example: "Jarvis, reverse engineer igloo dot inc", "what is linear.app built with",
"reverse engineer igloo dot inc and build me my own version".""")


if __name__ == "__main__":
    main()
