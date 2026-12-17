{
  config,
  pkgs,
  lib,
  hostname,
  hermesDesktop ? null,
  hermesDesktopIcon ? null,
  hermesElectron ? null,
  hermesAgent ? null,
  ...
}: {
  home.packages = with pkgs;
    [
      docker
    ]
    ++ lib.optionals (stdenv.hostPlatform.isDarwin && builtins.elem hostname ["lucas-macbook-pro" "gimle"]) [
      swiftbar
      jankyborders
      sioyek
    ]
    ++ lib.optionals (stdenv.hostPlatform.isDarwin && stdenv.hostPlatform.isAarch64 && builtins.elem hostname ["lucas-macbook-pro" "gimle"]) [
      (callPackage ../../../configs/open-design/package.nix {})
    ]
    ++ lib.optionals (stdenv.hostPlatform.isDarwin && stdenv.hostPlatform.isAarch64 && hostname == "lucas-macbook-pro") [
      (stdenvNoCC.mkDerivation {
        pname = "freefall";
        version = "0.3.0";
        src = fetchurl {
          url = "https://github.com/walidboulanouar/freefall/releases/download/v0.3.0/Freefall-macOS.dmg";
          hash = "sha256-KobFgcVeltei4/y8/xNoCHNP4m5TmMU2SCbdqv5qepc=";
        };
        # freefall's DMG is APFS + ULMO (LZMA); undmg only handles HFS+, so mount
        # with hdiutil instead. __noChroot lets the build perform the mount.
        __noChroot = true;
        dontUnpack = true;
        dontBuild = true;
        # Ad-hoc signed (no Apple Developer ID); dontFixup keeps the bundle intact.
        dontFixup = true;
        installPhase = ''
          runHook preInstall
          mkdir -p "$out/Applications"
          mnt="$(mktemp -d)"
          /usr/bin/hdiutil attach "$src" -mountroot "$mnt" -nobrowse -readonly >/dev/null
          vol="$(find "$mnt" -mindepth 1 -maxdepth 1 -type d -print -quit)"
          cp -R "$vol/Freefall.app" "$out/Applications/"
          /usr/bin/hdiutil detach "$vol" >/dev/null 2>&1 || true
          rm -rf "$mnt"
          runHook postInstall
        '';
        meta = {
          description = "Voice + screen agent for macOS - open-source Skydive alternative";
          homepage = "https://freefall.run";
          platforms = ["aarch64-darwin"];
        };
      })
      # Desktop package only: do not import upstream's gateway/service module.
      # Upstream ships only bin/hermes-desktop on Darwin, which runs a bare Electron
      # with no app bundle; window managers such as AeroSpace then ignore it.
      # Package it the standard Electron way: a renamed Electron.app whose
      # Resources/app is the Hermes desktop bundle.
      (stdenvNoCC.mkDerivation {
        pname = "hermes-desktop-app";
        inherit (hermesDesktop) version;
        dontUnpack = true;
        dontFixup = true;
        installPhase = ''
          app="$out/Applications/Hermes.app/Contents"
          mkdir -p "$out/Applications" "$out/bin"
          # Full copy: Electron fails to load its V8 snapshot through a symlinked
          # Frameworks directory.
          cp -R "${hermesElectron}/Applications/Electron.app" "$out/Applications/Hermes.app"
          chmod -R u+w "$out/Applications/Hermes.app"
          rm -f "$app/Resources/default_app.asar" "$app/Resources/electron.icns" "$app/Info.plist"
          ln -s ${hermesDesktop}/share/hermes-desktop "$app/Resources/app"
          cp ${hermesDesktopIcon} "$app/Resources/Hermes.icns"
          ln -s "$app/MacOS/Electron" "$out/bin/hermes-desktop"
          cat > "$app/Info.plist" <<EOF
          <?xml version="1.0" encoding="UTF-8"?>
          <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
          <plist version="1.0"><dict>
            <key>CFBundleName</key><string>Hermes</string>
            <key>CFBundleDisplayName</key><string>Hermes</string>
            <key>CFBundleIdentifier</key><string>com.nousresearch.hermes</string>
            <key>CFBundleExecutable</key><string>Electron</string>
            <key>CFBundleIconFile</key><string>Hermes</string>
            <key>CFBundlePackageType</key><string>APPL</string>
            <key>CFBundleShortVersionString</key><string>${hermesDesktop.version}</string>
            <key>NSPrincipalClass</key><string>AtomApplication</string>
            <key>NSHighResolutionCapable</key><true/>
            <key>NSAudioCaptureUsageDescription</key><string>Hermes uses audio capture for voice conversations.</string>
            <key>NSMicrophoneUsageDescription</key><string>Hermes uses the microphone for voice input and voice conversations.</string>
            <key>NSCameraUsageDescription</key><string>Hermes uses the camera when a plugin or feature you enable requests it.</string>
            <key>NSScreenCaptureUsageDescription</key><string>Hermes captures the screen when you ask the agent to screenshot or record it.</string>
            <key>NSLocalNetworkUsageDescription</key><string>Hermes connects to devices on your local network when a plugin or feature you enable requests it.</string>
            <key>NSAppleEventsUsageDescription</key><string>Hermes uses Apple Events to automate apps you explicitly ask it to control.</string>
            <key>NSCalendarsUsageDescription</key><string>Hermes needs access to Calendar to provide requested meeting and scheduling support.</string>
            <key>NSCalendarsFullAccessUsageDescription</key><string>Hermes needs full access to Calendar to read and manage events when explicitly requested.</string>
            <key>NSRemindersUsageDescription</key><string>Hermes needs access to Reminders to provide requested personal-assistant and scheduling support.</string>
            <key>NSRemindersFullAccessUsageDescription</key><string>Hermes needs full access to Reminders to read and manage reminders when explicitly requested.</string>
            <key>NSAppleMusicUsageDescription</key><string>Hermes accesses your music library when a plugin or feature you enable requests it.</string>
            <key>NSContactsUsageDescription</key><string>Hermes uses Contacts access when you ask it to read or update your address book.</string>
            <key>LSEnvironment</key><dict>
              <key>ELECTRON_IS_DEV</key><string>0</string>
              <key>HERMES_DESKTOP_HERMES</key><string>${hermesAgent}/bin/hermes</string>
            </dict>
          </dict></plist>
          EOF
        '';
      })
      (stdenvNoCC.mkDerivation {
        pname = "superbacked";
        version = "2.2.0";
        src = fetchurl {
          url = "https://github.com/superbacked/superbacked/releases/download/v2.2.0/superbacked-arm64-2.2.0.dmg";
          hash = "sha256-aHzGrrGmK1595eXrvEvFgFiDqu0S4+8B4Fj0hN9XWXU=";
        };
        nativeBuildInputs = [undmg makeWrapper];
        sourceRoot = ".";
        dontBuild = true;
        # Preserve upstream's signed bundle; fixup would strip signed binaries.
        dontFixup = true;
        installPhase = ''
          runHook preInstall
          mkdir -p "$out/Applications" "$out/bin"
          cp -R Superbacked.app "$out/Applications/"
          # Electron discovers helpers relative to its launch path, not a CLI symlink.
          makeWrapper "$out/Applications/Superbacked.app/Contents/MacOS/Superbacked" "$out/bin/superbacked"
          runHook postInstall
        '';
        meta = {
          description = "Encrypted backups";
          homepage = "https://superbacked.com/";
          platforms = ["aarch64-darwin"];
        };
      })
      (stdenvNoCC.mkDerivation {
        pname = "mactap";
        version = "2.1.2";
        src = fetchurl {
          url = "https://github.com/jaskirat1616/mactap-app/releases/download/v2.1.2/MacTap-2.1.2.zip";
          hash = "sha256-ar2iL6uvD9eVGPkAYnHx6lcMDUQYpGZmt/PgYt5dpjY=";
        };
        nativeBuildInputs = [unzip];
        sourceRoot = ".";
        dontBuild = true;
        dontFixup = true;
        installPhase = ''
          # ZIP includes AppleDouble resource-fork entries; they invalidate the
          # notarized app signature when unpacked as regular files by Nix.
          find MacTap.app -name '._*' -delete
          runHook preInstall
          mkdir -p "$out/Applications"
          cp -R MacTap.app "$out/Applications/"
          runHook postInstall
        '';
        meta = {
          description = "Trigger shortcuts by knocking on a MacBook";
          homepage = "https://github.com/jaskirat1616/mactap-app";
          platforms = ["aarch64-darwin"];
        };
      })
    ]
    ++ lib.optionals stdenv.hostPlatform.isLinux [
      nvidia-docker
      ollama
    ];
}
