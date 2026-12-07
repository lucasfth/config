#!/usr/bin/env python3
"""Evaluate Gimle's safety boundaries without activating either host."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = r'''c: let
  hm = c.home-manager.users.${c.system.primaryUser};
in {
  username = c.system.primaryUser;
  hostname = c.networking.hostName;
  home = hm.home.homeDirectory;
  nixManaged = c.nix.enable;
  agents = builtins.attrNames c.launchd.user.agents;
  casks = map (x: x.name) c.homebrew.casks;
  brews = map (x: x.name) c.homebrew.brews;
  taps = map (x: x.name) c.homebrew.taps;
  packages = map (x: x.pname or x.name) hm.home.packages;
  files = builtins.attrNames hm.home.file;
  pythonPackages = builtins.concatMap (p:
    map (x: x.pname or x.name) (p.paths or []))
    (builtins.filter (p: builtins.match "python3-.*-env" p.name != null) hm.home.packages);
  hooks = builtins.attrNames hm.home.activation;
  postActivation = c.system.activationScripts.postActivation.text;
  signing = hm.programs.git.signing.signByDefault;
  gitUser = hm.programs.git.settings.user or {};
  vim = hm.programs.vim.packageConfigurable.pname;
  sshIncludes = hm.programs.ssh.includes;
  gpgAgent = hm.services.gpg-agent.enable;
  powerRestart = c.power.restartAfterPowerFailure;
  computerSleep = c.power.sleep.computer;
  lokiDaemons = builtins.filter (name: builtins.match "loki-.*|gimle-tailscaled" name != null) (builtins.attrNames c.launchd.daemons);
  lokiVolume = if c.networking.hostName == "gimle" then c.launchd.daemons.loki-volume.serviceConfig else null;
  tailscaled = if c.launchd.daemons ? gimle-tailscaled then c.launchd.daemons.gimle-tailscaled.serviceConfig else null;
  loginStart = if c.launchd.user.agents ? loki-login-start then c.launchd.user.agents.loki-login-start.serviceConfig else null;
  dashboard = if c.launchd.daemons ? loki-dashboard then c.launchd.daemons.loki-dashboard.serviceConfig else null;
  backup = if c.launchd.daemons ? loki-muninn-backup then c.launchd.daemons.loki-muninn-backup.serviceConfig else null;
  qwen = if hm.launchd.agents ? gimle-qwen then
    let job = hm.launchd.agents.gimle-qwen.config; in {
      inherit (job) StandardOutPath StandardErrorPath RunAtLoad KeepAlive ThrottleInterval;
    } else null;
}'''


def config(host):
    return json.loads(subprocess.check_output([
        "nix", "eval", "--json", f".#darwinConfigurations.{host}.config",
        "--apply", SUMMARY,
    ], cwd=ROOT, text=True))


def main():
    mini = config("gimle")
    assert (mini["username"], mini["hostname"], mini["home"]) == (
        "gimle", "gimle", "/Users/gimle")
    assert mini["qwen"] == {
        "StandardOutPath": mini["home"] + "/Library/Logs/gimle-qwen.log",
        "StandardErrorPath": mini["home"] + "/Library/Logs/gimle-qwen-error.log",
        "RunAtLoad": True, "KeepAlive": False, "ThrottleInterval": 60,
    }, "launchd must be able to open both logs before the private volume mounts"
    assert ".local/bin/llama-swap" in mini["files"]
    assert not mini["nixManaged"], "Determinate must retain Nix ownership"
    assert mini["agents"] == ["aerospace", "hermes-cache-cleanup", "loki-login-start", "nix-health"], mini["agents"]
    assert mini["taps"] == ["crmne/tap", "spicy-lemonade/tap"]
    assert {"ghostty", "zed", "slack", "raycast", "google-chrome"}.issubset(mini["casks"])
    assert {"bitwarden", "discord"}.issubset(mini["casks"])
    assert not {"betterdisplay", "displaylink", "notion", "obsidian"}.intersection(mini["casks"])
    assert mini["brews"] == ["bun", "container", "firebase-cli", "gum", "herdr", "mole", "spicy-lemonade/tap/salt"]
    assert mini["gitUser"] == {"name": "lucasfth", "email": "online@lucashanson.dk"}
    assert not mini["signing"], "Do not require the MacBook's private signing key"
    assert not mini["gpgAgent"], "Headless Gimle must not inherit the signing agent"
    assert mini["vim"] == "vim", mini["vim"]
    assert mini["sshIncludes"] == ["config.d/gimle"], mini["sshIncludes"]
    assert "jupyterlab" not in mini["pythonPackages"], mini["pythonPackages"]
    assert {"pip", "virtualenv", "numpy", "pillow"}.issubset(mini["pythonPackages"])
    assert {"aerospace", "JankyBorders", "sioyek", "swiftbar"}.issubset(mini["packages"])
    assert not {"mactap", "superbacked"}.intersection(mini["packages"])
    assert ".aerospace.toml" in mini["files"]
    assert not {"muninn", "muninn-readable", ".omp/agent/AGENTS.md"}.intersection(mini["files"])
    assert {"generateRaycastAiProviders", "generateMokka", "configureSyntaxHighlight",
            "configureSpotifast", "installSioyek"}.issubset(mini["hooks"])
    assert not {"generateOmpMcpConfig", "sshEcorayHosts", "herdrOmpIntegration"}.intersection(mini["hooks"])
    assert "pmset -b" not in mini["postActivation"]
    assert "DisplayLink" not in mini["postActivation"]
    assert mini["powerRestart"] is True
    assert mini["computerSleep"] == "never"
    assert mini["lokiDaemons"] == [
        "loki-browser", "loki-dashboard", "loki-gateway",
        "loki-hue", "loki-muninn-backup", "loki-vault", "loki-volume", "loki-volume-watchdog",
    ], "The persistent host must retain the completed production cutover"
    assert mini["lokiVolume"]["RunAtLoad"] is True
    assert mini["lokiVolume"]["KeepAlive"]["SuccessfulExit"] is False
    assert mini["lokiVolume"]["ThrottleInterval"] == 30
    assert mini["tailscaled"] is None, "Do not run the CLI and app Tailscale backends together"
    login = mini["loginStart"]
    assert login["ProgramArguments"][:2] == ["/usr/bin/python3", "-c"]
    assert "lock_screen()" in login["ProgramArguments"][2]
    assert login["LimitLoadToSessionType"] == "Aqua"
    assert login["RunAtLoad"] is True and login["KeepAlive"] is False
    dashboard = mini["dashboard"]
    assert dashboard["UserName"] == "gimle" and dashboard["RunAtLoad"] is True
    assert dashboard["ProgramArguments"][:2] == ["/bin/sh", "-c"]
    assert dashboard["ProgramArguments"][5:] == ["/etc/loki/dashboard-run.py"]
    backup = mini["backup"]
    assert backup["Label"] == "dk.loki.muninn-backup"
    assert backup["UserName"] == "gimle"
    assert [{k: v for k, v in entry.items() if v is not None}
            for entry in backup["StartCalendarInterval"]] == [{"Hour": 1, "Minute": 7}]
    assert not backup["RunAtLoad"] and not backup["KeepAlive"]
    assert backup["EnvironmentVariables"]["TZ"] == "Europe/Copenhagen"
    assert backup["ProgramArguments"][1:] == ["/etc/loki/backup-obsidian.py"]
    production = json.loads(subprocess.check_output([
        "nix", "eval", "--json", "--impure", "--expr",
        '''let f = builtins.getFlake (toString ./.); c = f.darwinConfigurations.gimle.extendModules {
          modules = [{services.gimle.production = true;}];
        }; in builtins.mapAttrs (_: job: job.serviceConfig) c.config.launchd.daemons''',
    ], cwd=ROOT, text=True))
    assert "gimle-tailscaled" not in production
    for service in ("gateway", "vault", "browser", "hue"):
        job = production["loki-" + service]
        assert job["UserName"] == "gimle" and job["GroupName"] == "staff"
        assert job["EnvironmentVariables"]["HOME"] == "/Users/gimle"
        assert job["KeepAlive"]["SuccessfulExit"] is False
        assert job["RunAtLoad"] is True
        assert job["ProgramArguments"][:2] == ["/bin/sh", "-c"]
        assert 'until [ -x "$1" ]' in job["ProgramArguments"][2]
        assert job["ProgramArguments"][4].startswith("/nix/store/")
        assert job["ProgramArguments"][5:] == ["/etc/loki/service-run.py", service]
    isolated = json.loads(subprocess.check_output([
        "nix", "eval", "--json", "--impure", "--expr",
        '''let f = builtins.getFlake (toString ./.); base = f.darwinConfigurations.gimle;
          names = production: auxiliary: builtins.attrNames (base.extendModules {
            modules = [{ services.gimle = { inherit production auxiliary; }; }];
          }).config.launchd.daemons;
        in { production = names true false; auxiliary = names false true; }''',
    ], cwd=ROOT, text=True))
    assert not {"loki-chrome-browser", "loki-tts-tunnel"}.intersection(isolated["production"])
    assert {"loki-gateway", "loki-vault", "loki-browser", "loki-hue"}.issubset(isolated["production"])
    assert "loki-tts-tunnel" in isolated["auxiliary"]
    assert "loki-chrome-browser" not in isolated["auxiliary"]
    assert not {"loki-gateway", "loki-vault", "loki-browser", "loki-hue", "loki-muninn-backup"}.intersection(isolated["auxiliary"])

    laptop = config("lucas-macbook-pro")
    assert laptop["home"] == "/Users/lucasfreytorreshanson"
    assert {"aerospace", "muninn-readable", "volundr-delivery", "nix-health", "tailwind-cleanup"} == set(laptop["agents"])
    assert {"displaylink", "ghostty", "gyroflow"}.issubset(laptop["casks"])
    assert not {"bitwarden", "discord", "notion", "obsidian"}.intersection(laptop["casks"])
    assert "multica-ai/tap" not in laptop["taps"]
    assert "multica-ai/tap/multica" not in laptop["brews"]
    assert {"generateMokka", "installSioyek"}.issubset(laptop["hooks"])
    assert "generateOmpMcpConfig" not in laptop["hooks"]
    assert not any(name.startswith(".omp/") for name in laptop["files"])
    assert laptop["signing"]
    assert laptop["gpgAgent"], "Keep the MacBook's signing agent"
    assert laptop["vim"] == "vim-full", laptop["vim"]
    assert laptop["sshIncludes"] == ["config.d/ecoray"]
    assert "jupyterlab" in laptop["pythonPackages"], laptop["pythonPackages"]
    assert "sshEcorayHosts" in laptop["hooks"]
    assert "herdrOmpIntegration" not in laptop["hooks"]
    assert "pmset -b powernap 0" in laptop["postActivation"]
    assert not laptop["lokiDaemons"], "Gimle daemons must not reach the MacBook"
    assert laptop["loginStart"] is None and laptop["dashboard"] is None
    assert laptop["qwen"] is None
    print("PASS: Gimle identity and host isolation; MacBook integrations retained")


if __name__ == "__main__":
    main()
