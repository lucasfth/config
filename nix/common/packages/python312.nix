{pkgs}: let
  python = pkgs.python312;
in
  if pkgs.stdenv.hostPlatform.system != "aarch64-darwin"
  then python
  else
    python.override {
      packageOverrides = final: prev: {
        backrefs = prev.backrefs.overridePythonAttrs (old:
          pkgs.lib.optionalAttrs (builtins.elem old.version ["6.2" "8.3"]) {
            # Backrefs 6.2 and 8.3 time regex callbacks using wall time, but regex
            # enforces a CPU-time budget. Build contention can prevent the expected
            # timeout. Deselect only this direct regex test; retain the other checks.
            # Revisit/remove when backrefs fixes this test.
            pytestFlags =
              (old.pytestFlags or [])
              ++ [
                "--deselect=tests/test_bregex.py::TestExceptions::test_timeout"
              ];
          });
        jsonpath-ng = prev.jsonpath-ng.overridePythonAttrs (old: {
          # Timing test is flaky under heavy parallel build load; skip it.
          disabledTestPaths =
            (old.disabledTestPaths or [])
            ++ ["tests/jsonpath/descendants/test_time_scaling.py"];
        });
      };
    }
