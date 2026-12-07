{
  config,
  lib,
  pkgs,
  hostname,
  ...
}: let
  enabled = pkgs.stdenv.hostPlatform.isDarwin && hostname == "gimle";
  home = config.home.homeDirectory;
  root = "${home}/loki-data/gimle-qwen";
in {
  # Private runtime/model/key preparation is explicit; no dependency downloads at boot.
  launchd.agents.gimle-qwen = lib.mkIf enabled {
    enable = true;
    config = {
      Label = "dk.gimle.qwen";
      # Keep the deployed readiness gate before starting the private Splash runtime.
      ProgramArguments = [
        "/bin/sh"
        "-c"
        ''
          attempts=0
          until [ ! -L "$1" ] && [ -f "$1/live/preparation.json" ] \
            && "$2" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' >/dev/null 2>&1
          do
            attempts=$((attempts + 1))
            if [ "$attempts" -ge 60 ]; then
              echo "Gimle Qwen: volume or Python 3.12 not ready after 118 seconds: $1" >&2
              exit 75
            fi
            /bin/sleep 2
          done
          shift 2
          exec "$@"
        ''
        "gimle-qwen-boot"
        "${home}/loki-data"
        "${root}/venv/bin/python"
        "/bin/sh"
        "${../../configs/gimle-qwen/splash-serve.sh}"
        "${../../configs/gimle-qwen}/splash_frontend.py"
      ];
      EnvironmentVariables = {
        HOME = home;
        GIMLE_QWEN_ROOT = root;
      };
      WorkingDirectory = home;
      RunAtLoad = true;
      KeepAlive = false;
      ThrottleInterval = 60;
      # launchd opens these before executing the private-volume readiness gate.
      StandardOutPath = "${home}/Library/Logs/gimle-qwen.log";
      StandardErrorPath = "${home}/Library/Logs/gimle-qwen-error.log";
    };
  };
  # llama-swap: model swapper for the private endpoint; registry/state live on the encrypted runtime.
  home.file.".local/bin/llama-swap" = lib.mkIf enabled {
    source = ../../configs/gimle-qwen/llama_swap.py;
    executable = true;
  };
}
