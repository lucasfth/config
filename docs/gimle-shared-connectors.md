# Gimle shared connector rollout

Loki records approved, nonsecret stdio definitions in Gimle’s `~/.hermes/shared-connectors.json`. Entries are keyed by connector name and specify an absolute `command`, `args`, and `tools: {include: [...], resources: false, prompts: false}`. The only supported `env` entry is `HERMES_HOME` pointing at the resolved live Hermes home. Never put tokens, authenticated URLs, private connector definitions or credentials in the registry or command arguments. Approve both the executable and the exact options and tool allowlist before registration.

From the live Hermes source directory on Gimle, using its current venv:

```sh
.venv/bin/python -c 'import pathlib,runpy; runpy.run_path(str(pathlib.Path.home()/".hermes/scripts/gimle-share-connectors"),run_name="__main__")' \
  "$HOME/.hermes/shared-connectors.json" CONNECTOR
```

This previews all nine roster profiles; use `--profile NAME` for a pilot and `--apply` only after a clean preview. The rollout checks the installed Hermes platform resolver before writing. Missing platform rows can inherit globally enabled MCPs, so absence from a platform list is not proof of isolation. A refusal leaves the profile configs untouched. Do not bypass it by copying the profile stanza; review platform policies separately. Existing exposure is not repaired by this command.

An apply makes private backups and changes only the named connector and its two local platform lists. It is not a background watcher and does not reload sessions. Reload MCP in an idle intended chat and verify a harmless actual call before reporting success. Update the canonical subject note and `tech/Gimle-Bot-Quickstart.md` in Muninn with the connector name, scope, verification, and rollback receipt. Never write secrets to Muninn.
