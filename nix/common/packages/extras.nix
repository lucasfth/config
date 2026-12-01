{
  lib,
  pkgs,
  ...
}: {
  home.packages = with pkgs;
    [
      cacert
      ente-cli
      bitwarden-cli
    ]
    ++ lib.optionals (lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.bws) [
      bws
    ];
}
