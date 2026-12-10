{
  stdenvNoCC,
  fetchurl,
  undmg,
  bash,
}:
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "open-design";
  version = "0.27.4";

  src = fetchurl {
    url = "https://github.com/nexu-io/open-design/releases/download/open-design-v${finalAttrs.version}/open-design-${finalAttrs.version}-mac-arm64.dmg";
    hash = "sha256-cnAtg3xQ/cuu1N70dntUl4BuD1I2x9K0qm+Gwhyk9Ng=";
  };

  nativeBuildInputs = [undmg];
  sourceRoot = ".";
  dontBuild = true;
  # Keep the upstream signature intact.
  dontFixup = true;

  installPhase = ''
    runHook preInstall
    mkdir -p "$out/Applications" "$out/bin"
    cp -R 'Open Design.app' "$out/Applications/"
    substitute ${./launch.sh} "$out/bin/open-design" \
      --subst-var-by bash ${bash}/bin/bash \
      --subst-var-by app "$out/Applications/Open Design.app"
    chmod +x "$out/bin/open-design"
    runHook postInstall
  '';

  meta = {
    description = "Local-first AI design workspace";
    homepage = "https://github.com/nexu-io/open-design";
    platforms = ["aarch64-darwin"];
    mainProgram = "open-design";
  };
})
