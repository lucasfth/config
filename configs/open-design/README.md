# Open Design

Config pins the signed Apple Silicon app for the MacBook and Gimle. Update
`version` and the DMG hash in `package.nix` together from the official release.
Sync the published Config revision to Gimle, then apply Home Manager via the
approved `nrs` on each Mac. Sync does not activate the package.

## Use CLIProxyAPI

1. Launch `open-design` from your terminal. Use this launcher rather than the
   bare app in Finder: it disables in-app updates and allowlists only the host
   in `NEO_PROXY_URL` for user-configured provider requests. It uses the
   environment first, then the host's private `~/config/nix_secrets`.
2. In **Models & providers**, choose **API provider**, **OpenAI** protocol and
   **Custom provider**. Enter the configured CLIProxyAPI base URL (ending in
   `/v1`), the local `NEO_PROXY_API_KEY` and an alias listed by that proxy, such
   as `claude-haiku-5-5`. Use **Test**, then save. This release bundles OpenCode
   for BYOK project runs; no separate OpenCode install is needed.
3. Set up BYOK separately on each Mac. The app stores the key in local state;
   don't copy it into Config or sync the application-support directory. Projects
   and conversations aren't part of Config sync either.

## Replace the standalone install

Quit the old app and leave `~/Library/Application Support/Open Design` intact.
Keep a private backup of that directory before the first managed launch; the
new release uses the same state location and can migrate it. Once the managed
launcher opens and you have verified your projects and a CLIProxyAPI design run,
move only `/Applications/Open Design.app` to Trash. Keep the backup for rollback.
