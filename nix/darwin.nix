{
  config,
  pkgs,
  lib,
  hostname,
  ...
}: {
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
      lib.optionals (builtins.elem hostname ["lucas-macbook-pro" "gimle"]) (with pkgs; [aerospace jankyborders]);
  };
}
