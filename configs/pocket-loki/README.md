# Pocket Loki

Native SDL chat for Miyoo Mini Plus on Onion OS. `native.sh` uses the SDL/Pygame runtime bundled with Onion; no firmware or emulator changes are needed.

## Use

Open **Apps → Pocket Loki**. Use the D-pad and **A** to select **Continue chat**, **Ask Loki**, or **Work cartridge**. In chat, **Y** opens the keyboard and **B** stops waiting locally or returns to the menu. A stopped reply may still finish on Gimle; check **Continue chat** before resending. On the home screen, **Y** toggles motion.

Both chat actions use one canonical **Bot Chat** on the dedicated Hermes profile `pocket-loki`. **Continue chat** loads up to 24 recent messages. The current Hermes Bot Chat API delivers completed replies, not token-by-token text.

**Work cartridge** lists five recent GitHub Actions runs for `lucasfth/config`. **A** fetches job results and shows when they were checked. **Y** saves that run as the latest resume card on Gimle. On the Mac, run `sh configs/pocket-loki/resume-on-mac.sh` and open the printed URL. This is a pull-based handoff, not a notification. Work cards never enter Bot Chat or rerun GitHub jobs.

## Install and roll back

Place `config.json`, `launch.sh`, `native.sh`, and `pocket.py` in `/mnt/SDCARD/App/PocketLoki/`. Keep `launch.sh` as the Apps entry point so cached Onion launch commands open the same app. Add `chat.url` with the private HTTPS base URL, `briefing.pem` with the server certificate, and `briefing.header` with the dedicated device bearer token. Never commit device configuration or put a provider key on the SD card.

Gimle runs `chat.py` and `work.py` from the same directory as `dk.loki.pocket-chat` on its home LAN IP. The authenticated `/thread` and `/chat` actions go to the `pocket-loki` profile on the loopback Hermes gateway. The authenticated work routes use Gimle's `~/.nix-profile/bin/gh` to read only Config run metadata; saving a handoff replaces a single private `resume.json` in the service directory. The profile's API key stays on Gimle, and Hermes owns the thread history. Rotate the device token if the card is lost. A LAN IP change requires updating the bind address, certificate, and handheld URL.

Run `sh launch.sh --briefing` on the Miyoo to use the old text client (the briefing endpoint is separate). Uninstall by removing only `/mnt/SDCARD/App/PocketLoki/`.

Check rendering on the handheld without taking over its screen: `SDL_VIDEODRIVER=dummy sh launch.sh --smoke`. Test dispatch and the briefing fallback via `sh configs/pocket-loki/test-launch.sh`.
