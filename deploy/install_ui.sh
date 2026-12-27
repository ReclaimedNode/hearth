# The installer's looks (2.1.0). Sourced by deploy/install.sh; only words, colours and where the output goes, never what is done.
#
# In a real terminal a mind comes alive while the steps run (deploy/install_orb.py; a small moving sign where there is no room for it), and
# each step ends as one line with a tick and how long it took. A bar shows how much of the time is behind us (2.1.1). Everything a step prints
# goes to a log that only root can read, and comes back on the screen by itself when a step fails. A step that asks something, or that shows
# something to be written down (a sign-in code), talks to the screen directly and is never logged.
#
# Plain text, as it always was: --plain, NO_COLOR, no terminal (an update by voice, a pipe), or this file missing.

UI_LOG=/var/log/hearth-install.log
UI_T0=$SECONDS; UI_N=0; UI_STEP=""; UI_KIND=""; UI_AT=0; UI_FROM=0; UI_SPIN=""; UI_ORB=0; UI_GROWN=""; UI_BORN=$(date +%s)

ui_can() { [ "$PLAIN" = 0 ] && [ "$UNATTENDED" = 0 ] && [ "$SYSTEMD" = 1 ] && [ -z "${NO_COLOR:-}" ] && [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; }

ui_start() {
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *[Uu][Tt][Ff]*) UI_OK="✔"; UI_BAD="✘"; UI_NOTE="!"; UI_ASK="◆"; UI_LINE="─"; UI_FRAMES=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏) ;;
    *) UI_OK="+"; UI_BAD="x"; UI_NOTE="!"; UI_ASK=">"; UI_LINE="-"; UI_FRAMES=("|" "/" "-" "\\") ;;
  esac
  [ ! -f "$UI_LOG" ] || mv -f "$UI_LOG" "$UI_LOG.1"
  rm -f "$UI_LOG"; ( umask 077; set -C; : > "$UI_LOG" )
  UI_GROWN="$(mktemp)"; echo 0.02 > "$UI_GROWN"
  exec 3>&1 4>&2                                  # 3 and 4: the screen, whatever a step does with its own output
  UI=1
  ui_banner >&3
}

ui_banner() {
  local row i=0 ink=(220 214 208 202 166)
  echo
  if [ "$UI_LINE" = "─" ]; then
    for row in \
      "   █ █  █▀▀  ▄▀█  █▀█  ▀█▀  █ █" \
      "   █▀█  ██▄  █▀█  █▀▄   █   █▀█"; do
      printf '\033[1;38;5;%sm%s\033[0m\n' "${ink[$i]}" "$row"; i=$((i + 2))
    done
  else printf '\033[1;38;5;208m   H E A R T H\033[0m\n'; fi
  printf '\n   \033[2mA private assistant for your household\033[0m   \033[38;5;208m%s\033[0m\n\n' "$(head -1 "$SRC/VERSION" 2>/dev/null || true)"
}

ui_orb() {     # is there room for the picture, and python to draw it (an empty Debian gets python in the first step)
  local size; UI_ORB=0
  [ "$UI_LINE" = "─" ] && command -v python3 >/dev/null && [ -f "$SRC/deploy/install_orb.py" ] || return 0
  size="$(stty size 2>/dev/null </dev/tty || echo "0 0")"
  [ "${size% *}" -lt 26 ] || [ "${size#* }" -lt 64 ] || UI_ORB=1
}

ui_took() { local s=$1; if [ "$s" -lt 1 ]; then echo ""; elif [ "$s" -lt 60 ]; then echo "$s s"; else echo "$((s / 60)) min $((s % 60)) s"; fi; }

ui_spin() {   # in the background: the moving line of the step that is running, with the last thing it said
  local i=0 last t
  trap 'exit 0' TERM
  while :; do
    t=$((SECONDS - UI_AT)); last=""
    # a step that takes a while shows what it is doing (plain letters only: a download's own drawing would garble the line)
    [ "$t" -lt 3 ] || last="$(tail -c 400 "$UI_LOG" 2>/dev/null | tr '\r' '\n' | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g' | tr -cd '\n\40-\176' | grep -v '^ *$' | tail -1 | cut -c1-90 || true)"
    printf '\r\033[?7l\033[2K \033[38;5;208m%s\033[0m \033[1m%s\033[0m  \033[2m%s  %s\033[0m\033[?7h' "${UI_FRAMES[$((i % ${#UI_FRAMES[@]}))]}" "$UI_STEP" "$(ui_took "$t")" "$last" >&3
    i=$((i + 1)); sleep 0.12
  done
}

ui_still() {   # stop the moving line and clear it
  [ -n "$UI_SPIN" ] || return 0
  kill "$UI_SPIN" 2>/dev/null || true; wait "$UI_SPIN" 2>/dev/null || true
  UI_SPIN=""
  printf '\r\033[2K\033[?7h\033[?25h' >&3
}

ui_screen() { exec 1>&3 2>&4; }

ui_end() {     # the step before this one is over: its tick, how long it took, and anything it said that somebody should know
  [ -n "$UI_STEP" ] || return 0
  ui_still; ui_screen
  echo "-- took $((SECONDS - UI_AT))" >> "$UI_LOG"          # for the bar, now and the next time (install_orb.py)
  if [ "$UI_KIND" = open ]; then echo
  elif [ "$UI_KIND" = quiet ]; then
    printf ' \033[32m%s\033[0m %s  \033[2m%s\033[0m\n' "$UI_OK" "$UI_STEP" "$(ui_took $((SECONDS - UI_AT)))"
    [ "${1:-}" = brief ] || tail -c +$((UI_FROM + 1)) "$UI_LOG" 2>/dev/null | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g' | grep -vE '^[A-Z][a-z]{2} [ 0-3][0-9] [0-9:]{8} ' | grep -E '^(could not|note:|skipped)|NOT |not installed|not set up|not ready|not updated|stays? off|older than|did not finish' | head -6 |
      while IFS= read -r l; do printf '   \033[33m%s\033[0m %s\n' "$UI_NOTE" "$l"; done || true
  fi
  UI_STEP=""
}

ui_step() {    # ui_step quiet|open "what it is"
  ui_end
  UI_KIND=$1 UI_STEP="${2%% (*}" UI_AT=$SECONDS UI_N=$((UI_N + 1)); UI_FROM=$(stat -c %s "$UI_LOG" 2>/dev/null || echo 0)
  printf '\n== %s\n' "$2" >> "$UI_LOG"
  if [ "$1" = quiet ]; then
    printf '\033[?25l' >&3
    exec 1>>"$UI_LOG" 2>&1
    ui_orb
    if command -v python3 >/dev/null && [ -f "$SRC/deploy/install_orb.py" ]; then
      UI_SMALL=$((1 - UI_ORB)) UI_ASCII=$([ "$UI_LINE" = "─" ] && echo 0 || echo 1) \
        python3 -I "$SRC/deploy/install_orb.py" step "$UI_LOG" "$UI_FROM" "$(date +%s)" "$UI_BORN" "$UI_GROWN" "$UI_STEP" >&3 2>/dev/null & UI_SPIN=$!
    else ui_spin & UI_SPIN=$!; fi
  else echo "-- asks" >> "$UI_LOG"; printf '\n \033[38;5;208m%s\033[0m \033[1m%s\033[0m\n' "$UI_ASK" "$UI_STEP"; fi
}

ui_failed() {  # a step stopped the installer: what it said, on the screen
  ui_still; ui_screen
  printf ' \033[31m%s\033[0m \033[1m%s\033[0m\n\n' "$UI_BAD" "$UI_STEP"
  [ "$UI_KIND" != quiet ] || { tail -c +$((UI_FROM + 1)) "$UI_LOG" | tail -25 | sed 's/^/   /'; echo; echo "   All of it: sudo less $UI_LOG"; }
  UI_STEP=""
}

ui_checks() {  # after preflight: the lines that are not a tick
  local f n l; f="$(mktemp)"; tail -c +$((UI_FROM + 1)) "$UI_LOG" > "$f"; ui_end brief
  sed -n 's/^ ✘ //p' "$f" | sed -E 's/^(.{220}).+/\1 ... (all of it is in the log)/' | while IFS= read -r l; do printf '   \033[31m%s\033[0m %s\n' "$UI_BAD" "$l"; done || true
  n="$(grep -c '^ ! ' "$f" || true)"
  if [ "$n" -gt 6 ]; then                   # a fresh hub: nearly all of these are things nobody has set up yet
    printf '   \033[33m%s\033[0m \033[2m%s notes, mostly things that are not set up yet: see the log\033[0m\n' "$UI_NOTE" "$n"
  else
    sed -n -e 's/^ !  *//p' "$f" | cut -c1-200 | while IFS= read -r l; do printf '   \033[33m%s\033[0m \033[2m%s\033[0m\n' "$UI_NOTE" "$l"; done || true
  fi
  rm -f "$f"
}

ui_wake() { ui_orb; [ "$UI_ORB" = 0 ] || python3 -I "$SRC/deploy/install_orb.py" wake "$UI_BORN" "$UI_GROWN" "$1" || true; }

ui_rule() { local i s=""; for i in $(seq 60); do s="$s$UI_LINE"; done; printf ' \033[38;5;208m%s\033[0m\n' "$s"; }
ui_row() { printf '   \033[2m%-9s\033[0m %s\n' "$1" "$2"; }
