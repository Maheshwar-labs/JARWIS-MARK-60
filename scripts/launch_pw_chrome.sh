#!/usr/bin/env bash
# Cross-platform Physics Wallah Dedicated CDP Browser Launcher (macOS & Linux)
set -e
URL="${1:-https://www.pw.live/study/batches}"

if [[ "$(uname)" == "Darwin" ]]; then
  PROFILE="$HOME/Library/Application Support/PW_AI_Browser_Profile"
  for BIN in     "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"     "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"     "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"     "/Applications/Chromium.app/Contents/MacOS/Chromium"; do
    if [[ -x "$BIN" ]]; then
      mkdir -p "$PROFILE"
      "$BIN" --remote-debugging-port=9222 --user-data-dir="$PROFILE" --no-first-run --no-default-browser-check "$URL" >/dev/null 2>&1 &
      echo "Launched PW CDP Browser on macOS (port 9222): $BIN"
      exit 0
    fi
  done
else
  PROFILE="$HOME/.config/pw_ai_browser_profile"
  for BIN in google-chrome google-chrome-stable chromium chromium-browser brave-browser microsoft-edge; do
    if command -v "$BIN" >/dev/null 2>&1; then
      mkdir -p "$PROFILE"
      nohup "$BIN" --remote-debugging-port=9222 --user-data-dir="$PROFILE" --no-first-run --no-default-browser-check "$URL" >/dev/null 2>&1 &
      echo "Launched PW CDP Browser on Linux (port 9222): $BIN"
      exit 0
    fi
  done
fi

echo "No Chrome/Chromium/Edge/Brave binary found. Please install Chrome or Chromium."
exit 1
