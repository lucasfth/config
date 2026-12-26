{
  config,
  pkgs,
  lib,
  hostname,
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
        pname = "superbacked";
        version = "2.3.0";
        src = fetchurl {
          url = "https://github.com/superbacked/superbacked/releases/download/v2.3.0/superbacked-arm64-2.3.0.dmg";
          hash = "sha256-1ZCobPRJ1alY2agZae2quTBXIBJaetOUgqhu/GzkUho=";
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
