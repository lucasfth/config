{
  config,
  pkgs,
  lib,
  hostname,
  ...
}: let
  hermesHosts = builtins.elem hostname ["lucas-macbook-pro" "gimle"];
  hermesDmg = pkgs.fetchurl {
    url = "https://hermes-assets.nousresearch.com/releases/tag/rc.1-v1.0.8/HermesBundled-1.0.8-mac-arm64.dmg";
    hash = "sha256-vrLzjyYW90nLwApGoFbKIHFGqapIYHF1+lzWvlyiL40=";
  };
  hermesBootstrap = pkgs.writeShellScript "hermes-bootstrap" ''
    set -eu
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    app='/Applications/Hermes Agent.app'
    verify() {
      codesign --verify --deep --strict -R='anchor apple generic and certificate leaf[subject.OU] = "763K57MW7Z" and identifier "com.nousresearch.hermes-bundled"' "$1" &&
        grep -qx 'channel: stable' "$1/Contents/Resources/app-update.yml"
    }
    # Never replace an installed version, launch Desktop or manage its gateway.
    if [ -e "$app" ] || [ -L "$app" ]; then
      test ! -L "$app"
      verify "$app"
      exit 0
    fi
    stage=$(mktemp -d /Applications/.hermes-bootstrap.XXXXXXXX)
    mount="$stage/image"
    mkdir "$mount"
    trap 'rmdir "$mount" && rm -rf "$stage"' EXIT
    hdiutil attach -readonly -nobrowse -mountpoint "$mount" ${hermesDmg} >/dev/null
    trap 'hdiutil detach "$mount" >/dev/null && rm -rf "$stage"' EXIT
    ditto "$mount/Hermes Agent.app" "$stage/Hermes Agent.app"
    verify "$stage/Hermes Agent.app"
    test ! -e "$app" && test ! -L "$app" || exit 1
    mv -n "$stage/Hermes Agent.app" /Applications/
    test ! -e "$stage/Hermes Agent.app"
    verify "$app"
  '';
in {
  imports = [
    ./darwin/system.nix
    ./darwin/hostname.nix
    ./darwin/launchd.nix
    ./darwin/services.nix
    ./darwin/davinci-resolve.nix
    ./darwin/gimle.nix
    ./darwin/hermes-cache-cleanup.nix
    ./darwin/homebrew
  ];

  # Bootstrap before Home Manager retires the old client. ShipIt owns upgrades.
  environment.etc."loki/hermes-desktop.dmg" = lib.mkIf hermesHosts {source = hermesDmg;};
  system.activationScripts.preActivation.text = lib.mkBefore (lib.optionalString hermesHosts ''
    /usr/bin/sudo -H -u ${lib.escapeShellArg config.system.primaryUser} -- ${hermesBootstrap} || exit 1
  '');

  programs.resolveStudio = lib.mkIf (config.networking.hostName == "lucas-macbook-pro") {
    enable = true;
    installer = {
      name = "DaVinci-Resolve-Studio-21.2.1.pkg";
      hash = "sha256-bXIGtx7O5H2XV2fdBn5OLw86+2AgY+tBeIR4L5BbpQQ=";
    };
  };

  home-manager.users.${config.system.primaryUser} = {
    # macOS-only GUI tools are kept out of shared packages.
    home.packages =
      lib.optionals hermesHosts (with pkgs; [aerospace jankyborders]);
  };
}
