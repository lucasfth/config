#!/usr/bin/env node
// Minimal Atoll extension: presents one live activity over Atoll's loopback
// JSON-RPC (ws://127.0.0.1:9020), then dismisses itself.
//
// Prerequisite: Atoll running (the `atoll` cask). Reuses the
// @ebullioscopic/atoll-js SDK installed with the hermes-atoll plugin:
//
//   NODE_PATH="$HOME/.hermes/plugins/hermes-atoll/node_modules" \
//     node configs/atoll/examples/hello-extension.js
//
// Or install the SDK locally: npm i @ebullioscopic/atoll-js
//
// First connect asks Atoll to authorize the bundle (Atoll settings →
// extensions). ATOLL_BUNDLE_ID overrides the bundle identifier.
const {
  AtollClient,
  createLiveActivity,
  AtollLiveActivityPriority,
  createColor,
  symbolIcon,
} = require('@ebullioscopic/atoll-js');

const BUNDLE_ID = process.env.ATOLL_BUNDLE_ID || 'dev.hima.notch-plugins';
const ACTIVITY_ID = 'config.hello-extension';

const client = new AtollClient({ bundleIdentifier: BUNDLE_ID });
client.on('error', (e) => console.error('client error:', e.message));

client.on('connected', async () => {
  if (!(await client.requestAuthorization())) {
    console.error(`Atoll refused authorization for ${BUNDLE_ID}`);
    process.exit(1);
  }
  await client.presentLiveActivity(
    createLiveActivity({
      id: ACTIVITY_ID,
      title: 'Hello from the config repo',
      subtitle: 'notch extensions are just scripts',
      leadingIcon: symbolIcon('bolt', 20),
      priority: AtollLiveActivityPriority.Normal,
      accentColor: createColor(0.31, 0.84, 0.76, 1),
    }),
  );
  console.log('presented; dismissing in 20s');
  setTimeout(() => {
    client
      .dismissLiveActivity(ACTIVITY_ID)
      .catch(() => {})
      .then(() => process.exit(0));
  }, 20_000);
});

client.connect();