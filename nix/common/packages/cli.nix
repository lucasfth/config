{
  hostname,
  lib,
  pkgs,
  ...
}: let
  enableObscura = hostname == "gimle" && pkgs.stdenv.hostPlatform.system == "aarch64-darwin";
  obscura = pkgs.stdenvNoCC.mkDerivation rec {
    pname = "obscura";
    version = "0.2.9";
    src = pkgs.fetchurl {
      url = "https://github.com/h4ckf0r0day/obscura/releases/download/v${version}/obscura-aarch64-macos.tar.gz";
      hash = "sha256-Sz28kybJNZVMbn9/EZ1eCRm36chkfnE/QVuHvQNoE8o=";
    };
    sourceRoot = ".";
    dontFixup = true; # Preserve upstream Mach-O bytes for adoption.
    installPhase = ''
      install -Dm755 -t "$out/bin" obscura obscura-worker
    '';
  };
in {
  home.packages = with pkgs;
    [
      git
      gh
      # Post-quantum-capable OpenSSH (ML-DSA hybrid keys); shadows Apple's
      # OpenSSH 10.3 ssh, which cannot parse ssh-mldsa44-ed25519.
      openssh
      curl
      fzf
      direnv
      bat
      fd
      jq
      zoxide
      delta
      ripgrep
      starship
      lazygit
      tmux
      tree
      figlet
      libheif
      btop
      alejandra
      comma
      nix-index
      google-cloud-sdk
    ]
    ++ lib.optional enableObscura obscura;

  # ~/.local/bin precedes the profile. Keep both names on the same release.
  home.file = lib.mkIf enableObscura {
    ".local/bin/obscura".source = "${obscura}/bin/obscura";
    ".local/bin/obscura-worker".source = "${obscura}/bin/obscura-worker";
  };

  # The global before-nix backup policy otherwise accepts unrelated files,
  # and Home Manager skips its backup collision check for identical files.
  home.activation.checkObscura = lib.mkIf enableObscura (lib.hm.dag.entryBefore ["checkLinkTargets"] ''
    if [[ -L "$HOME/.local" || -L "$HOME/.local/bin" ]]; then
      echo "Refusing to adopt Obscura through a symlinked directory" >&2
      exit 1
    fi
    for name in obscura obscura-worker; do
      target="$HOME/.local/bin/$name"
      if [[ -L "$target" ]]; then
        if [[ -n "''${oldGenPath:-}" && -e "$target" &&
              $(readlink "$target") == "$(readlink -e "$oldGenPath/home-files")/.local/bin/$name" ]]; then
          continue
        fi
      elif [[ ! -e "$target" ]]; then
        continue
      elif [[ -f "$target" && -x "$target" && -z "''${HOME_MANAGER_BACKUP_COMMAND:-}" &&
              ''${HOME_MANAGER_BACKUP_EXT:-} == before-nix &&
              ! -e "$target.before-nix" && ! -L "$target.before-nix" ]] &&
           cmp -s "$target" "${obscura}/bin/$name"; then
        continue
      fi
      echo "Refusing to adopt $target: unexpected file, link or backup conflict" >&2
      exit 1
    done
  '');
}
