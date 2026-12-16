{
  config,
  pkgs,
  lib,
  hostname,
  ...
}: {
  homebrew.brews =
    if hostname == "gimle"
    then [
      "bun"
      "container"
      "firebase-cli" # Synthetic local Firebase emulators
      "gum" # muninn-viewer picker and checks
      "herdr"
      "mole" # Deep clean and optimize the Mac
      "spicy-lemonade/tap/salt" # Native verified ciphertext backups
    ]
    else [
      "apache-spark"
      "apfel"
      "bun"
      "container"
      "fileicon"
      "findutils"
      "firebase-cli"
      "fswatch" # event-driven state.db watching for the hermes-atoll notch monitor
      "gradle@7"
      "gum" # Optional styled Repolicense menus and detail pager
      "mas" # Mac App Store CLI
      "minio-warp"
      "mole"
      "openvino"
      "parquet-cli"
      "postgresql@14"
      "postgrest"
      "python@3.12"
      "remindctl"
      "sdkman/tap/sdkman-cli"
      "smudge/smudge/nightlight"
      "tailcat" # Netcat over the Tailscale data plane
      "tmux" # Running sessions use this binary; Nix tmux is a separate copy
      "spicy-lemonade/tap/salt" # Not SaltStack
      "herdr"
      "ykman"
    ];
}
