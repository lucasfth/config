# MCP servers in Nook

Nook launches a local stdio executable. `nook-muninn` relays JSON-RPC to Muninn's existing tailnet-only HTTPS endpoint, without opening a local port or filtering the server's tools. Nook can search, read, write, and archive as permitted by the server. Use a separate caller per machine so it can be revoked independently.

The launchers read private configuration from the login Keychain (`config.nook.muninn` and `config.nook.company-brain`). The endpoint stays local. Each item configures either a local bearer token or a Bitwarden Secrets Manager reference, never both.

## Add the server

Build on the Mac that runs Nook (Go 1.26 or newer is required to build, not to run):

```sh
cd "$HOME/config/configs/nook"
mkdir -p "$HOME/.local/bin"
CGO_ENABLED=0 go build -trimpath -o "$HOME/.local/bin/nook-muninn" .
printf '%s\n' "$HOME/.local/bin/nook-muninn"
```

In **Nook → Settings → AI → MCP Servers**, add:

| Field | Value |
| --- | --- |
| Server Name | `Muninn` |
| Command | The full executable path printed above (no quotes or `~`) |
| Arguments | Leave empty |

If you previously configured the Python launcher, replace the old server entry with the binary path above. If you rebuilt the binary at the same path, click the refresh button next to Muninn to reload it.

Confirm Nook discovers the full Muninn catalog. For a smoke test, ask it to find and read `tech/vault-note-writing-rules.md`. Only enable this server with a provider you trust with vault contents, and review requests to change the vault.

## Bitwarden Secrets Manager (MacBook)

To use the existing `agents` project in Bitwarden EU, install `bws` at `$HOME/.nix-profile/bin/bws` and make an authorized machine-account access token available in the login Keychain under `bitwarden-secrets-manager`. For each Nook Keychain item, replace its password with `{"url":"https://<private-host>:<port>/mcp","bws_secret_id":"<secret-id>"}`. Use the ID of `MUNINN_MCP_TOKEN` or `COMPANY_LIBRARY_MCP_TOKEN` from `agents`, respectively. Edit the existing entries in Keychain Access; don't pass secrets on a command line.

The launcher fetches the referenced secret at startup, does not cache the MCP token, and fails if Bitwarden is unavailable. Restart or refresh the Nook server after changing the reference or rotating the token. This shares the selected `agents` principal with Nook; it does not change server permissions or provide separate revocation for Nook. The per-device setup below remains available for independently revocable credentials.

## Set up another Mac (including Gimle)

1. Get the Config checkout and build the binary as shown above. If the checkout is elsewhere, adjust the `cd` path. No Nix switch or Muninn restart is needed.
2. Have the Muninn operator add a dedicated caller such as `nook-gimle` to the live Muninn bearer allowlist on Gimle. Follow [Muninn's private runbook](obsidian://open?file=tech%2F097-MCP-Vault-Server) for the approved HTTPS `/mcp` endpoint and credential location. Back up `tokens.json` privately, generate a unique random token, store the token in the service's restricted credential directory, and atomically add only the caller's `token_sha256` entry. The server rereads the file per request. Do not copy the MacBook caller's token or expose Muninn via Funnel.
3. In the **login Keychain of the user running Nook**, save a generic password with service `config.nook.muninn`, account matching `id -un`, and password text `{"url":"https://<private-host>:<port>/mcp","token":"<dedicated-token>"}`. In that user's interactive terminal, run the command below and paste the filled-in JSON at the hidden password prompt (not on the command line). If Keychain asks for access when Nook launches the adapter, verify the request is for `/usr/bin/security`; do not grant access to all apps.

   ```sh
   /usr/bin/security add-generic-password -s config.nook.muninn -a "$(id -un)" -w
   ```

4. Add the server in Nook using the fields above. The Keychain item must be available in the GUI login session; configuring it from a different account does not set it up for Nook.

Neither the endpoint nor token belongs in Git, Nook's arguments, or shell history. To revoke a device, remove its caller entry from the server allowlist and verify the old credential gets HTTP 401; deleting the local Keychain item alone does not revoke it. Remove the Nook entry and local Keychain item when no longer needed.

## Company Brain (EcoRay)

Build the dedicated Go launcher on the Mac that runs Nook. For a new installation, use a dedicated credential with an approved scope and a model provider approved for company data. The bridge does not add access restrictions: a reused admin credential retains its server-side privileges, and the displayed tool list does not prove which operations the server ACL grants.

```sh
cd "$HOME/config/configs/nook"
mkdir -p "$HOME/.local/bin"
CGO_ENABLED=0 go build -trimpath -o "$HOME/.local/bin/nook-company-brain" ./cmd/nook-company-brain
printf '%s\n' "$HOME/.local/bin/nook-company-brain"
```

| Field | Value |
| --- | --- |
| Server Name | `Company Brain` |
| Command | The full `nook-company-brain` executable path printed above |
| Arguments | Leave empty |

Store the approved HTTPS `/mcp` endpoint and the dedicated token in the same JSON format as above, but under a separate login Keychain item:

```sh
/usr/bin/security add-generic-password -s config.nook.company-brain -a "$(id -un)" -w
```

Use a distinct credential on Gimle. Verify discovery and an authorized read before adding Company Brain to the system prompt. Keep company data out of Muninn unless explicitly authorized by company policy.

## Verify without Nook

```sh
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' |
  "$HOME/.local/bin/nook-muninn"
(cd "$HOME/config/configs/nook" && go test ./...)
```

The first command exercises live authentication and lists the server catalog. The tests use a mock endpoint to verify that discovery and calls pass through unchanged. Neither check verifies Nook’s UI or its selected model provider.
