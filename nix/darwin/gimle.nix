{
  config,
  lib,
  pkgs,
  hostname,
  ...
}: let
  cfg = config.services.gimle;
  home = "/Users/gimle";
  privateRoot = "/Library/Application Support/Loki";
  services = ["gateway" "vault" "browser" "hue"];
  auxiliary = ["tts-tunnel"] ++ lib.optional cfg.legacyHeadless "chrome-browser";
  # launchd can load these jobs before Determinate mounts /nix. A failed
  # posix_spawn never reaches Python or its retry policy; start in macOS instead.
  bootCommand = args:
    [
      "/bin/sh"
      "-c"
      ''
        attempts=0
        if [ ! -x "$1" ]; then
          echo "Waiting for Nix runtime: $1" >&2
        fi
        until [ -x "$1" ]; do
          attempts=$((attempts + 1))
          if [ "$attempts" -ge 60 ]; then
            echo "Nix runtime unavailable after 118 seconds: $1" >&2
            exit 75
          fi
          /bin/sleep 2
        done
        exec "$@"
      ''
      "loki-boot"
    ]
    ++ args;

  # Self-contained sshd_config for the nix openssh server below. nix-darwin's
  # services.openssh drives Apple's sshd, not nix's, so nix openssh runs as a
  # launchd job directly. UsePAM is omitted (this build has no PAM); host keys
  # are the existing /etc/ssh ones; AuthorizedKeysFile resolves per-user.
  sshdConfig = pkgs.writeText "gimle-sshd_config" ''
    Port 22
    HostKey /etc/ssh/ssh_host_rsa_key
    HostKey /etc/ssh/ssh_host_ecdsa_key
    HostKey /etc/ssh/ssh_host_ed25519_key
    PidFile /var/run/sshd.pid
    PermitRootLogin prohibit-password
    PubkeyAuthentication yes
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AuthorizedKeysFile .ssh/authorized_keys
    AcceptEnv LANG LC_*
    Subsystem sftp ${pkgs.openssh}/libexec/sftp-server
  '';
in {
  options.services.gimle = {
    tailscaleAtBoot = lib.mkEnableOption "Gimle's CLI Tailscale daemon (coordinated GUI handoff only)";
    production = lib.mkEnableOption "Loki production services (enable only after phone writers stop and final snapshot verification)";
    dashboardAtBoot = lib.mkEnableOption "Desktop/Conduit dashboard system job (coordinated ownership handoff)";
    tailscaleAppAtLogin = lib.mkEnableOption "Tailscale app after automatic login with immediate screen-saver protection";
    auxiliary = lib.mkEnableOption "Loki's private TTS tunnel (coordinated handoff only)";
    legacyHeadless = lib.mkEnableOption "legacy headless Chrome 9377 (keep off during 9444 bridge reconciliation)";
  };

  config = lib.mkIf (hostname == "gimle") {
    # No GUI login should be needed after power restoration. macOS switches
    # from autorestartatconnect to autorestart when applying this setting.
    power.restartAfterPowerFailure = true;
    power.sleep.computer = "never";

    environment.etc."loki/volume-mount.py".source = ../../scripts/loki-volume-mount;
    environment.etc."loki/volume-watchdog.py".source = ../../scripts/loki-volume-watchdog;
    environment.etc."loki/dashboard-run.py" = lib.mkIf cfg.dashboardAtBoot {source = ../../scripts/loki-dashboard-run;};
    # Adopt only the exact reviewed files left by the one-time bootstrap/rollback.
    # nix-darwin preserves these as .before-nix-darwin before taking ownership.
    environment.etc."loki/service-run.py" = {
      source = ../../scripts/loki-service-run;
      knownSha256Hashes = ["abb6b312d7d3c3bb0114708de0f38a45efe62bb76ebbf2d031cb926a8485d27f"];
    };
    environment.etc."loki/backup-obsidian.py" = {
      source = ../../configs/loki/backup_obsidian.py;
      knownSha256Hashes = ["f418100b519dcf069ef63cc291ab3477d738b755ea86882dc41641f0303e6c92"];
    };
    environment.etc."loki/production-enabled" = lib.mkIf cfg.production {text = "enabled\n";};
    environment.etc."loki/auxiliary-enabled" = lib.mkIf cfg.auxiliary {text = "enabled\n";};

    # Embed the source: screen protection must not wait for /nix to mount.
    # Auto-login credentials are configured locally, never through the Nix store.
    launchd.user.agents.loki-login-start = lib.mkIf cfg.tailscaleAppAtLogin {
      serviceConfig = {
        Label = "dk.loki.login-start";
        ProgramArguments = ["/usr/bin/python3" "-c" (builtins.readFile ../../scripts/gimle-login-start)];
        LimitLoadToSessionType = "Aqua";
        RunAtLoad = true;
        KeepAlive = false;
        StandardOutPath = "${home}/Library/Logs/loki-login-start.log";
        StandardErrorPath = "${home}/Library/Logs/loki-login-start-error.log";
      };
    };

    # Post-quantum SSH: Apple's built-in sshd is OpenSSH 10.5 and only speaks
    # the suffixed @openssh.com ML-DSA dialect, so it cannot read the fleet's
    # ssh-mldsa44-ed25519 hybrid keys. Disable it (boots out com.openssh.sshd);
    # the dk.gimle.sshd launchd job below runs nix openssh 10.6 instead.
    services.openssh.enable = false;

    launchd.daemons = lib.mkMerge [
      (lib.genAttrs (map (service: "loki-${service}") (
          lib.optionals cfg.production services ++ lib.optionals cfg.auxiliary auxiliary
        )) (name: let
          service = lib.removePrefix "loki-" name;
        in {
          serviceConfig = {
            Label = "dk.loki.${service}";
            ProgramArguments = bootCommand ["${pkgs.python3}/bin/python3" "/etc/loki/service-run.py" service];
            UserName = "gimle";
            GroupName = "staff";
            EnvironmentVariables = {HOME = home;};
            WorkingDirectory = home;
            RunAtLoad = true;
            KeepAlive = {SuccessfulExit = false;};
            ThrottleInterval = 30;
            ExitTimeOut = 90;
            StandardOutPath = "${home}/Library/Logs/loki-${service}.log";
            StandardErrorPath = "${home}/Library/Logs/loki-${service}-error.log";
          };
        }))
      (lib.optionalAttrs cfg.production {
        # The Desktop/Conduit dashboard is distinct from the Telegram gateway.
        # Install for next boot; migrate the live tmux owner only in a planned handoff.
        loki-dashboard = lib.mkIf cfg.dashboardAtBoot {
          serviceConfig = {
            Label = "dk.loki.dashboard";
            ProgramArguments = bootCommand ["${pkgs.python3}/bin/python3" "/etc/loki/dashboard-run.py"];
            UserName = "gimle";
            GroupName = "staff";
            EnvironmentVariables = {HOME = home;};
            WorkingDirectory = home;
            RunAtLoad = true;
            KeepAlive = {SuccessfulExit = false;};
            ThrottleInterval = 30;
            ExitTimeOut = 90;
            StandardOutPath = "${home}/Library/Logs/loki-dashboard.log";
            StandardErrorPath = "${home}/Library/Logs/loki-dashboard-error.log";
          };
        };
        loki-muninn-backup.serviceConfig = {
          Label = "dk.loki.muninn-backup";
          ProgramArguments = ["${pkgs.python3}/bin/python3" "/etc/loki/backup-obsidian.py"];
          UserName = "gimle";
          GroupName = "staff";
          WorkingDirectory = home;
          EnvironmentVariables = {
            HOME = home;
            TZ = "Europe/Copenhagen";
          };
          StartCalendarInterval = [
            {
              Hour = 1;
              Minute = 7;
            }
          ];
          RunAtLoad = false;
          KeepAlive = false;
          ProcessType = "Background";
          LowPriorityIO = true;
          StandardOutPath = "${home}/Library/Logs/loki-muninn-backup.log";
          StandardErrorPath = "${home}/Library/Logs/loki-muninn-backup-error.log";
        };
      })
      {
        loki-volume = {
          serviceConfig = {
            Label = "dk.loki.volume";
            ProgramArguments = bootCommand ["${pkgs.python3}/bin/python3" "/etc/loki/volume-mount.py"];
            RunAtLoad = true;
            KeepAlive = {SuccessfulExit = false;};
            ThrottleInterval = 30;
            ProcessType = "Background";
            StandardOutPath = "/var/log/loki-volume.log";
            StandardErrorPath = "/var/log/loki-volume-error.log";
          };
        };

        # Evidence capture only: never restarts or kills. Uses the macOS python and
        # internal-disk logs so it still works when /nix or the data volume stalls.
        loki-volume-watchdog = lib.mkIf cfg.production {
          serviceConfig = {
            Label = "dk.loki.volume-watchdog";
            ProgramArguments = ["/usr/bin/python3" "/etc/loki/volume-watchdog.py"];
            StartInterval = 60;
            RunAtLoad = false;
            ProcessType = "Background";
            StandardOutPath = "/var/log/loki-watchdog.out";
            StandardErrorPath = "/var/log/loki-watchdog.err";
          };
        };

        # nix-darwin loads generated jobs with -w, overriding Disabled. Omit this
        # job completely until the coordinated GUI handoff enables it.
        gimle-tailscaled = lib.mkIf cfg.tailscaleAtBoot {
          serviceConfig = {
            Label = "dk.loki.tailscaled";
            Disabled = !cfg.tailscaleAtBoot;
            ProgramArguments = bootCommand [
              "${pkgs.tailscale}/bin/tailscaled"
              "--state=${privateRoot}/tailscale/tailscaled.state"
              "--socket=/var/run/gimle-tailscaled.socket"
            ];
            RunAtLoad = cfg.tailscaleAtBoot;
            KeepAlive = cfg.tailscaleAtBoot;
            ThrottleInterval = 10;
            StandardOutPath = "/var/log/gimle-tailscaled.log";
            StandardErrorPath = "/var/log/gimle-tailscaled-error.log";
          };
        };
      }

      {
        # nix openssh 10.6 sshd: speaks the ssh-mldsa44-ed25519 hybrid dialect
        # used by the fleet keys (Apple's 10.5 sshd only knows the suffixed
        # dialect). Apple's sshd is disabled via services.openssh.enable above;
        # this job owns port 22. bootCommand waits for /nix like the loki jobs.
        sshd = {
          serviceConfig = {
            Label = "dk.gimle.sshd";
            ProgramArguments = bootCommand [
              "${pkgs.openssh}/bin/sshd"
              "-D"
              "-f"
              "${sshdConfig}"
              "-e"
            ];
            RunAtLoad = true;
            KeepAlive = {SuccessfulExit = false;};
            ThrottleInterval = 10;
            StandardOutPath = "/var/log/gimle-sshd.log";
            StandardErrorPath = "/var/log/gimle-sshd-error.log";
          };
        };
      }
    ];

    # Hermes regenerable cache cleanup and log rotation
    services.hermes-cache-cleanup = {
      enable = true;
      schedule = "daily";
      alertThreshold = 85;
      keepLogCount = 2;
      maxLogSize = "100M";
    };

    # Gate emission, not merely Disabled: activation uses launchctl load -w.
    # Service runners verify encrypted-volume readiness before opening state.
    assertions = [
      {
        assertion = config.system.primaryUser == "gimle" && config.home-manager.users.gimle.home.homeDirectory == home;
        message = "Gimle boot services require the gimle account and /Users/gimle home.";
      }
    ];
  };
}
