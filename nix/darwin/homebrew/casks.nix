{
  config,
  pkgs,
  lib,
  hostname,
  ...
}: let
  excluded = {
    gimle = ["betterdisplay" "displaylink" "TheBoredTeam/boring-notch/boring-notch"];
    lucas-macbook-pro = ["bitwarden" "codexbar" "discord" "herdr-app" "signal"];
  };
in {
  homebrew.casks =
    builtins.filter (name: !(builtins.elem name (excluded.${hostname} or []))) [
      # ── Development ─────────────────────────────────────────
      "temurin"
      "android-platform-tools"
      "claude-code@latest"
      "codex"
      "codexbar"
      "dotnet-sdk"
      "visual-studio-code"
      "zed"

      # ── Terminals & shells ──────────────────────────────────
      "ghostty"
      "herdr-app"

      # ── Fonts ───────────────────────────────────────────────
      "font-jetbrains-mono-nerd-font"

      # ── Communication ───────────────────────────────────────
      "discord"
      "signal"
      "slack"
      "telegram"
      "zoom"

      # ── Productivity ────────────────────────────────────────
      "bitwarden"
      "ente-auth"
      "notion"
      "raycast"
      "zotero"
      "onlyoffice"
      "electrum"

      # ── Browsers ────────────────────────────────────────────
      "google-chrome"
      "nook"
      "zen"

      # ── Media & graphics ────────────────────────────────────
      "bettercapture"
      "betterdisplay"
      "displaylink"
      "gyroflow"
      "handbrake-app"
      "prince"
      "crmne/tap/spotifast"
      "syntax-highlight"

      # ── Utilities ───────────────────────────────────────────
      "macpacker"
      "the-unarchiver"
      "tigervnc"
      "wave"
      "yaak"
      "TheBoredTeam/boring-notch/boring-notch" # notch widget; unsigned, tap strips quarantine
    ]
    ++ lib.optionals (hostname == "lucas-macbook-pro") ["driceroland/tap/search"];
}
