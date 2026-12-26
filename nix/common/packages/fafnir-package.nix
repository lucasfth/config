{
  pkgs,
  lib ? pkgs.lib,
}: let
  platform = pkgs.stdenv.hostPlatform;
  goArchives = {
    aarch64-darwin = {
      target = "darwin-arm64";
      hash = "fc3e42ad253316ca380b8c79650e5949a2070035240bcba14020400eef19d2b0";
    };
    x86_64-darwin = {
      target = "darwin-amd64";
      hash = "830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597";
    };
    x86_64-linux = {
      target = "linux-amd64";
      hash = "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91";
    };
    aarch64-linux = {
      target = "linux-arm64";
      hash = "6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb";
    };
  };
  archive = goArchives.${platform.system};
  goToolchain = pkgs.stdenvNoCC.mkDerivation {
    pname = "fafnir-go";
    version = "1.27.5";
    src = pkgs.fetchurl {
      url = "https://go.dev/dl/go1.27.5.${archive.target}.tar.gz";
      sha256 = archive.hash;
    };
    nativeBuildInputs = lib.optionals platform.isLinux [pkgs.autoPatchelfHook];
    buildInputs = lib.optionals platform.isLinux [pkgs.stdenv.cc.cc.lib];
    dontBuild = true;
    installPhase = ''
      mkdir -p "$out"
      cp -R . "$out/"
    '';
    dontStrip = true;
    passthru = {
      GOOS =
        if platform.isDarwin
        then "darwin"
        else "linux";
      GOARCH =
        if platform.isAarch64
        then "arm64"
        else "amd64";
      CGO_ENABLED = "1";
    };
    meta.platforms = builtins.attrNames goArchives;
  };
  buildGo = pkgs.buildGoModule.override {go = goToolchain;};
in
  buildGo {
    pname = "fafnir";
    version = "2026.0.1-beta";
    src = pkgs.fetchzip {
      url = "https://github.com/lucasfth/fafnir/archive/6e650e3af8652ca8d0fde509b2f1261d000f7b97.tar.gz";
      hash = "sha256-jz0Nd6v7iol0X/29n3omrzOtibkz4Z5ayG4IXyK7Tcw=";
    };
    vendorHash = "sha256-h1LH62DeG523jkuJ22BEAk64kN/P7HMHsSX5nszynV8=";
    subPackages = ["cmd/fafnir"];
    env.CGO_ENABLED = "1";
    nativeBuildInputs = [pkgs.git];
    nativeCheckInputs = [pkgs.git];
    checkPhase = ''
      runHook preCheck
      go test -count=1 ./...
      runHook postCheck
    '';
    meta = {
      description = "Experimental repository secrets CLI using SOPS and age";
      homepage = "https://github.com/lucasfth/fafnir";
      license = lib.licenses.asl20;
      platforms = builtins.attrNames goArchives;
      mainProgram = "fafnir";
    };
  }
