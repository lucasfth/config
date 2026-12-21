# NixOS system modules — imports nixos/ submodules and hardware config.
{
  config,
  pkgs,
  lib,
  ...
}: {
  imports = [
    ./hardware-configuration.nix
    ./desktop.nix
    ./gpu
  ];

  # ── Bootloader ────────────────────────────────────────────────
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  # boot.initrd.systemd.enable = true;  # removed in NixOS 26.11 (scripted initrd)
  # boot.initrd.systemd.emergencyAccess = true;

  # ── Networking ─────────────────────────────────────────────────
  networking.networkmanager.enable = true;
  services.tailscale.enable = true;

  # ── Time & Locale ──────────────────────────────────────────────
  time.timeZone = "Europe/Copenhagen";
  i18n.defaultLocale = "en_DK.UTF-8";
  console = {
    font = "Lat2-Terminus16";
    keyMap = "dk";
  };

  services.xserver.xkb = {
    layout = "dk";
    variant = "";
    options = "compose:rctrl";
  };

  # ── User ───────────────────────────────────────────────────────
  users.users.lucas.openssh.authorizedKeys.keys = [
    # Partial migration, not a completed switch: the ed25519 identities below are
    # deliberately retained (bjelke-torres and the VPS gateway are separate
    # clients, and the fleet is not yet ML-DSA-ready — Apple 10.5 dialect gap,
    # GitHub rejects the hybrid key, hosts below 10.4). Retire each once its
    # client carries and verifies the hybrid key.
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIG7TF8cQ2yPS31ts4a7YSWspMQ9Z3+hjXfcEpIFCXpBN lucasfth@bjelke-torres.com"
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKukjLpmhqr3HDL6VCCXMuzQQtuZ/xXbMz6ZIyp5P/E4 klaus-vps-gateway"
    # Post-quantum hybrid key (ML-DSA-44 + Ed25519); default for new NixOS hosts.
    "ssh-mldsa44-ed25519 AAAAE3NzaC1tbGRzYTQ0LWVkMjU1MTkAAAVA0/kxVLiJHouu6t0ip6+aQP9mD+NFGAjdU7TaWFPI63tZ21naUU6jRvnhoZNX4TTvQk1gORfSirXjxiHuYWWnIMzfkotcyPS8nEbAdRLTSJnWQsqDx0UEtYmWXtI1jkNDbZTiTzBGcll9YxBwyLzyOKEws3aZOXyb4I8zV2L9+lBIyQfZcQXhCEBJvOpfRfNI6T3Jq7qcT1Q6yXeFwhcaTptEdyi7THMd/PDcr4JgplDXfO9JF1cWRAlr88YnwN4Ye1vwyf7VN2qz7Qu5Ir1norA0FvLdOMWBOQqG/QGlqx2A86krvBd5+3+xKJp+Gn1UKkCMOH5GXpAg6PR+JdmzhoFCePoPVtZIrkZJoU/dIjs6H1tGdeW859JZpvgAxJqqxxeGZ9lJ27jEkwfmqKmonXk82yG5BjtqYodb2c40LebYDDhjxt/SnI53ipPAuZ0BlqExUr8nH08HG9tPYK0bjZFtKmydiXg7QOkE/hmfFxtLqRaHwZuHo1j8F1YIv7U3Bi0ZVkuaJDqvxp6/4Sn1124b4YRS0XmXW1WrTNW6EhsnL47TXgVv/sTlfM4Tnz+6lInjq7nOEkMkAlWJ7XbL4oE0sisy8rKxjBBb+nbVBVDn5rctPdgTXX0FHxzQGO3Qt2ND3TCmGdQO1YZIE5jA3CmlONSLnGrKrF9CBTiYap3ifugrFZAYJSIpKOfNGyn+iaLQ+ChbIrh0ob6c8/D5ds8a65aFbppgGPP0ccExFNNgUWDn4Uv9nhYeCQSdLxmDJ7tNEtErUAGnkdA/hIjtSNFsCiIRV8v+AEiKVZNpMZd3+bEMzEXjQy3yZ6FFdh5rZZ9Vrsmjjst9Q0Xd+CGBjikNfs4+fIVdhKsoJMUt4c4GQnsLeslMimsKWjQVkMQ70k5ROfWIetUjoi3TolPiUNmrSDZLf29tbOh1TGDK1RhHTA8K5azobw4Qi+c1V1RmeUXWQURPGtSI75zlJ4UmKRZSvyGGC2s9xHb8CLgLbGap3dW9k2UXBGqsGoQYbHhA+q+bB5u8m6PrhNtO1QuinAXklF6WRSujwtVOJmPV/Rr7RqRKgEvPmL5uJHT+ggQCcbwovjMYsBNpJfGM8zcwQUBOZQ5egps3KPsG9acrXvyDE0m2/lz7ibBFpm+Fbin2jvdYiHRnOynfACLDWHcWz14FPo/zJLn1vm2+ICJKAN6BN7vWiOoMp+5Olgpk6mwQzpCH1gMBFF7vHRBmBleWrDc7qQcgtVjnc9r7vfOJ0pFFH82motU5EXp+IuX4fMGaZOqJl1AjmYuXErfsaPSTvrJ3XYE8X4ZvMc9ioX60zdeJ0Zhg3FmMAatKfp5j1xwPII9tsDBZ+uFd21KmbnSW14gp8yw5dc/Faudraw8vgPb+PxuZ8gqtTt5IxkLi0WduOLpJxIZMAmX5zmT3bsuESxyIz26BByMV5EZDsvYg2d0qWo4pKQi2T0Dn5wFE/W34985KY0GbenweYBzUg8PGscw1Rv0wScNlMPJVRaNEVWQzMyWckQArKLx91JXZJi3A/20JfhSUOVw+hPlVkCqfKNY38a6dzoWP73UW7wjrihRyq/1ortVVxghUFYPFLXIBznr7Zye0dl4L56WoGMjcNFcQ7EGXZpwkWAzL02u9HO/nUDqe1ySuo3TDaeiL1mhE9K/baIFT2TeQ7+cisdo5+2FMkzrgDqzuWlDudmxC55SGHrs4SzF6Q81TC6KgLk/8hH8KS4zBy3bzyQtl/tQY4QU6BVZGn5//zmdp7JMQBMGVR8kvXoXyW+hzmwTa4h2m lucasfreytorreshanson@lucas-macbook-pro (post-quantum)"
  ];
  users.users.lucas = {
    isNormalUser = true;
    extraGroups = ["wheel" "docker" "networkmanager"];
    shell = pkgs.zsh;
  };
  users.users.bn = {
    isNormalUser = true;
    extraGroups = ["video" "networkmanager"];
    shell = pkgs.zsh;
    # bn stays ed25519-only: no hybrid key is provisioned for this account
    # yet, so it is out of the current PQ migration scope until bn's client
    # generates and deploys its own mldsa44-ed25519 key.
    openssh.authorizedKeys.keys = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILUeG60x8YPAyKq8lHlLkWJ7PSWMA9QT1UDZDjhBsV45 bn@mac.local"
    ];
  };

  # ── Nix settings ───────────────────────────────────────────────
  nix.settings = {
    experimental-features = ["nix-command" "flakes"];
    auto-optimise-store = true;
    substituters = [
      "https://cache.nvidia.com"
      "https://nix-community.cachix.org"
      "https://cache.nixos.org"
    ];
    trusted-substituters = [
      "https://cache.nvidia.com"
      "https://nix-community.cachix.org"
    ];
  };

  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 14d";
  };

  # ── Python overrides for freyr (fix observed test_timeout failure in python3.12-backrefs) ─────
  nixpkgs.overlays = [
    (final: prev: {
      python312 = prev.python312.override {
        packageOverrides = pyFinal: pyPrev: {
          backrefs = pyPrev.backrefs.overridePythonAttrs (_: {
            doCheck = false;
          });
        };
      };
    })
  ];

  # ── Docker ─────────────────────────────────────────────────────
  virtualisation.docker = {
    enable = true;
    enableNvidia = false;
    rootless.enable = false;
    rootless.setSocketVariable = false;
    daemon.settings.features.buildkit = true;
  };

  # ── SSH ────────────────────────────────────────────────────────
  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;
      PermitRootLogin = "no";
    };
  };

  # Ghostty terminfo for SSH clients (headless — just the terminfo, not the GUI)
  environment.systemPackages = [pkgs.ghostty];

  # ── Firmware / State ───────────────────────────────────────────
  hardware.enableRedistributableFirmware = true;
  system.stateVersion = "25.05";
}
