{
  config,
  pkgs,
  lib,
  hostname,
  ...
}: let
  python312 = import ./python312.nix {inherit pkgs;};
  pinnedZig = pkgs.stdenvNoCC.mkDerivation {
    pname = "zig";
    version = "0.17.1";
    src = pkgs.fetchurl {
      url =
        if pkgs.stdenv.hostPlatform.isDarwin
        then "https://ziglang.org/download/0.17.1/zig-aarch64-macos-0.17.1.tar.xz"
        else "https://ziglang.org/download/0.17.1/zig-x86_64-linux-0.17.1.tar.xz";
      hash =
        if pkgs.stdenv.hostPlatform.isDarwin
        then "sha256-dfG8eh6YUvF+yaDBiV92fE7FbUa8ioNJIO7OHQNZ3Y0="
        else "sha256-NYGGPjy8/Q/ODvxoLOfp6T2pZmipd3kdNWom0qfpsXo=";
    };
    nativeBuildInputs = lib.optionals pkgs.stdenv.hostPlatform.isLinux [pkgs.autoPatchelfHook];
    sourceRoot = "zig-${
      if pkgs.stdenv.hostPlatform.isDarwin
      then "aarch64-macos"
      else "x86_64-linux"
    }-0.17.1";
    dontBuild = true;
    dontStrip = true;
    dontFixup = pkgs.stdenv.hostPlatform.isDarwin;
    installPhase = ''
      runHook preInstall
      mkdir -p "$out/bin" "$out/lib"
      install -m755 zig "$out/bin/zig"
      cp -R lib/. "$out/lib/"
      runHook postInstall
    '';
    meta.platforms = ["aarch64-darwin" "x86_64-linux"];
  };
in {
  home.packages = with pkgs; [
    (python312.withPackages (ps:
      with ps;
        [pip virtualenv]
        ++ lib.optionals (hostname != "gimle") [jupyterlab]
        ++ [numpy pillow]))
    nodejs_22
    go
    rustc
    cargo
    ruby
    pinnedZig
    gradle
    mono
    yarn
    bazelisk
    # bazel shim -> bazelisk so existing bazel workflows keep working;
    # bazelisk downloads the newest bazel on demand (no source build).
    (writeShellScriptBin "bazel" ''exec ${bazelisk}/bin/bazelisk "$@"'')
    scala-cli
    typst
    uv
  ];
}
