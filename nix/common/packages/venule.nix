# venule — Blood rewrite of the herdr terminal client (github.com/lucasfth/venule).
#
# Deployment ownership mirrors herdr: nix/common/herdr.nix owns the shared
# herdr config + plugin wiring, this file owns the client binary. venule
# reads ~/.config/herdr/config.toml and connects to ~/.config/herdr/herdr.sock
# at runtime, so it needs no extra config wiring here.
#
# Build: pinned venule source + the pinned Blood 0.0.25 toolchain (released
# tarball; Blood is not in nixpkgs). BLOOD_OFFLINE=1 keeps the build hermetic
# — an online cold build stalls ~10 min on release-check network I/O before
# compiling (measured: 639 s online vs 13 s offline, same sources). HOME and
# BLOOD_CACHE_DIR point into $TMPDIR so the build never touches ~/.blood.
#
# Platforms: Blood ships tarballs for macos-arm64, linux-x86_64 and
# linux-arm64 only (x86_64-darwin unsupported -> guarded out). macOS needs
# Xcode Command Line Tools (clang) for the C FFI shim, same as a local
# `blood build`. On NixOS the prebuilt Linux blood binary needs patchelf:
# /lib64/ld-linux is a stub loader there (verified on freyr).
{
  config,
  pkgs,
  lib,
  ...
}: let
  bloodVersion = "0.0.25";
  # main @ 2026-12-28. Bump together with the matching venule push. Note:
  # fetchFromGitHub hashes the *unpacked tree* (recursive NAR), not the
  # tarball, so refresh with --unpack:
  #   nix-prefetch-url --unpack --type sha256 \\
  #     https://github.com/lucasfth/venule/archive/<rev>.tar.gz
  venuleRev = "7e895473e6dd39e5d8daaa6eb97ba4cebab955fd";
  platform = pkgs.stdenv.hostPlatform;
  bloodAssets = {
    aarch64-darwin = {
      target = "macos-arm64";
      sha256 = "d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566";
    };
    x86_64-linux = {
      target = "linux-x86_64";
      sha256 = "0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84";
    };
    aarch64-linux = {
      target = "linux-arm64";
      sha256 = "68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249";
    };
  };
  supported = builtins.hasAttr platform.system bloodAssets;
  asset = bloodAssets.${platform.system};
  bloodToolchain = pkgs.stdenvNoCC.mkDerivation {
    pname = "blood";
    version = bloodVersion;
    src = pkgs.fetchurl {
      url = "https://github.com/anomalyco/blood/releases/download/v${bloodVersion}/blood-${bloodVersion}-${asset.target}.tar.gz";
      inherit (asset) sha256;
    };
    sourceRoot = ".";
    dontConfigure = true;
    dontBuild = true;
    installPhase =
      ''
        runHook preInstall
        mkdir -p $out
        cp -R blood blood-dev share std-store LICENSE README.md \
          THIRD-PARTY-NOTICES.md UNICODE-LICENSE.txt "$out/"
        runHook postInstall
      ''
      + lib.optionalString platform.isLinux ''
        runHook preFixup
        # NixOS ships a stub /lib64/ld-linux; retarget the prebuilt toolchain
        # at the store glibc loader and library path.
        ${pkgs.patchelf}/bin/patchelf \
          --set-interpreter $(cat $NIX_CC/nix-support/dynamic-linker) \
          --set-rpath ${lib.makeLibraryPath [pkgs.glibc]} \
          $out/blood $out/blood-dev
        runHook postFixup
      '';
  };
  venule = pkgs.stdenv.mkDerivation {
    pname = "venule";
    version = "2026.0.0-beta";
    src = pkgs.fetchFromGitHub {
      owner = "lucasfth";
      repo = "venule";
      rev = venuleRev;
      hash = "sha256-mHQxF8tSn9p6OA8+jB3CfGjDjdy7m7PNaFNZuR3avnU=";
    };
    nativeBuildInputs = [bloodToolchain] ++ lib.optionals platform.isLinux [pkgs.patchelf];
    buildPhase = ''
      runHook preBuild
      export HOME=$TMPDIR
      export BLOOD_CACHE_DIR=$TMPDIR/blood-cache
      export BLOOD_OFFLINE=1
      cd client
      ${bloodToolchain}/blood build -o "$TMPDIR/venule"
      runHook postBuild
    '';
    installPhase =
      ''
        runHook preInstall
        mkdir -p $out/bin
        cp "$TMPDIR/venule" "$out/bin/venule"
      ''
      + lib.optionalString platform.isLinux ''
        runHook preFixup
        # Retarget the emitted client binary at the store glibc loader so
        # NixOS can exec it; a no-op retarget when clang already did.
        ${pkgs.patchelf}/bin/patchelf \
          --set-interpreter $(cat $NIX_CC/nix-support/dynamic-linker) \
          --set-rpath ${lib.makeLibraryPath [pkgs.glibc pkgs.stdenv.cc.cc.lib]} \
          "$out/bin/venule"
        runHook postFixup
      '';
    meta = with lib; {
      description = "Blood rewrite of the herdr terminal client";
      homepage = "https://github.com/lucasfth/venule";
      license = licenses.asl20;
      platforms = builtins.attrNames bloodAssets;
      mainProgram = "venule";
    };
  };
in {
  home.packages = lib.optionals supported [venule];
}
