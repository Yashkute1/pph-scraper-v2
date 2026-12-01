#!/bin/sh
# Cron entry on the Hostinger server: keep the code current, then write new scrapes into MySQL (tools/hostinger_sync.py).
# One cron job installs and runs it (the command must stay under 255 characters):
#   /bin/sh -c 'd=$HOME/pph/code; [ -d $d ] || git clone -q --depth 1 https://github.com/Yashkute1/pph-scraper-v2 $d; sh $d/tools/hostinger_sync.sh'
# Everything lives in ~/pph: code/ (this repository, shallow), site/ (the Python packages it needs, installed for the host's
# Python 3.11), state/ (which scrapes commit was written last) and logs/.
# No virtualenv: since late November 2026 the host refuses to read symbolic links in the home folder that point at its
# Python ("cannot read symbolic link ... Permission denied"), so a virtualenv's bin/python can no longer run. The host's
# own interpreter runs the code, with site/ on PYTHONPATH. PPH_PYTHON replaces the interpreter (tests).

main() {
  base="$HOME/pph"; code="$base/code"; site="$base/site"; state="$base/state"
  py="${PPH_PYTHON:-/opt/alt/python311/bin/python3.11}"
  mkdir -p "$state" "$base/logs"
  log="$base/logs/sync-$(date -u +%Y-%m).log"

  # One at a time: a roll-up can outlast the cron interval. A lock older than three hours is from a killed run.
  if ! mkdir "$state/lock" 2>/dev/null; then
    [ -n "$(find "$state/lock" -maxdepth 0 -mmin +180 2>/dev/null)" ] || return 0
    rmdir "$state/lock" && mkdir "$state/lock" || return 0
  fi
  trap 'rmdir "$state/lock" 2>/dev/null' EXIT

  git -C "$code" fetch -q --depth 1 origin +refs/heads/main:refs/remotes/origin/main 2>>"$log"
  # These two appear with the first published scrape and the first requested job, so a missing one is not an error.
  for b in scrapes server-jobs; do
    git -C "$code" fetch -q --depth 1 origin "+refs/heads/$b:refs/remotes/origin/$b" 2>/dev/null
  done
  git -C "$code" reset -q --hard origin/main

  # Packages go into a fresh folder and replace the old one only when the install worked, so a failed install keeps the
  # last good set. Only a change to requirements-server.txt reinstalls.
  want=$(cksum < "$code/requirements-server.txt")
  if [ "$(cat "$site/.req" 2>/dev/null)" != "$want" ]; then
    rm -rf "$site.new"
    if "$py" -m pip install -q --disable-pip-version-check --no-warn-script-location --target "$site.new" \
         -r "$code/requirements-server.txt" >>"$log" 2>&1; then
      echo "$want" > "$site.new/.req" && rm -rf "$site" && mv "$site.new" "$site"
    else
      rm -rf "$site.new"
    fi
  fi

  cd "$code" && PYTHONPATH="$site" "$py" -m tools.hostinger_sync "$code" "$state" 2>&1 | tee -a "$log"
}

# On one line, so the shell has read all of it before `git reset` replaces this file.
main "$@"; exit $?
