{ config, pkgs, lib }:

{
  content = ''

    # ── PATH additions ───────────────────────────────────────
    # Homebrew paths (macOS only)
    if [ -d "/opt/homebrew/bin" ]; then
      export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:$PATH"
    fi
    # Bun
    if [ -d "$HOME/.bun/bin" ]; then
      export PATH="$HOME/.bun/bin:$PATH"
    fi
    export PATH="$HOME/.cargo/bin:$PATH"
    export PATH="$HOME/.dotnet/tools:$PATH"
    export PATH="$HOME/.local/bin:$PATH"
    # nix OpenSSH 10.6 must precede /usr/bin. Apple's OpenSSH 10.3 cannot read
    # the ssh-mldsa44-ed25519 hybrid keys, so an unshadowed ssh silently falls
    # back to classical keys. ~/.local/bin stays first.
    if [ -x "$HOME/.nix-profile/bin/ssh" ]; then
      export PATH="$HOME/.nix-profile/bin:$PATH"
    fi


  '';
}
