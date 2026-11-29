{pkgs}:
# Keep the DMG intact: undmg/Nix store normalization cannot preserve the signed
# extended attributes on Contents/LICENSE. Mount and ditto at activation instead.
pkgs.fetchurl {
  name = "gyroflow-ofx-3.0.1.dmg";
  url = "https://github.com/gyroflow/gyroflow-plugins/releases/download/v3.0.1/Gyroflow-OpenFX-macos.dmg";
  hash = "sha256-2gPSPqr1W48s111blzekonaqxqqAW4jd9sgFvlhreJg=";
}
