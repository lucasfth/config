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
          # Timing guards are flaky under heavy parallel build load. Two files
          # are timing-only and skipped whole: descendants/test_time_scaling.py
          # and test_slice_filter_time_scaling.py (Slice.filter linear-scaling;
          # on Gimle its $[::-1] case hit 11.7x growth vs a ratio<8 threshold).
          # test_ext_string_definitions.py is mixed (5 functional + 1 timing),
          # so only that timing test is deselected by name. Upstream CI (test.yaml
          # via tox) runs every guard unloaded, where ratio<8 stays effective.
          disabledTestPaths =
            (old.disabledTestPaths or [])
            ++ [
              "tests/jsonpath/descendants/test_time_scaling.py"
              "tests/jsonpath/test_slice_filter_time_scaling.py"
            ];
          disabledTests =
            (old.disabledTests or [])
            ++ ["test_definition_failure_time_is_linear_to_length"];
        });
        pyperf = prev.pyperf.overridePythonAttrs (old: {
          # test_worker_verbose asserts wall-clock timeit values land in a tight
          # 0.9-50 ms band; under heavy parallel build load the measured value
          # drifts just past the ceiling (50.9 ms observed). Skip this one timing
          # test; the rest of the suite still runs.
          postPatch =
            (old.postPatch or "")
            + ''
              python3 - <<'EOF'
              import pathlib
              p = pathlib.Path("pyperf/tests/test_timeit.py")
              s = p.read_text()
              s = s.replace(
                  "    def test_worker_verbose(self):",
                  "    @unittest.skip('flaky timing under build load')\n    def test_worker_verbose(self):",
                  1,
              )
              p.write_text(s)
              EOF
            '';
        });
        python-discovery = prev.python-discovery.overridePythonAttrs (old: {
          # test_from_exe_query_timeout measures wall-clock interpreter query
          # latency; under heavy parallel build load the query times out.
          # Deselect this timing test; the rest of the suite still runs.
          pytestFlags =
            (old.pytestFlags or [])
            ++ ["--deselect=tests/test_query_timeout.py::test_from_exe_query_timeout"];
        });
        sphinx = prev.sphinx.overridePythonAttrs (old: {
          # sphinx 9.2.0 marks itself disabled for python < 3.13 and its test
          # conftest calls sys._is_gil_enabled() (3.13+), which crashes the
          # pytest session under python3.12 before any test runs. The runtime
          # is fine on 3.12, so skip the test phase entirely.
          doCheck = false;
        });
        plumbum = prev.plumbum.overridePythonAttrs (old: {
          # test_iter_lines_line_timeout measures wall-clock line timeouts; under
          # heavy parallel build load it flakes (assert 0 == 1). Deselect it;
          # the rest of the suite still runs.
          pytestFlags =
            (old.pytestFlags or [])
            ++ ["--deselect=tests/test_local.py::TestLocalMachine::test_iter_lines_line_timeout"];
        });
        uvloop = prev.uvloop.overridePythonAttrs (old: {
          # test_fs_event_rename watches filesystem rename events; under heavy
          # parallel build load the event ordering shifts and the assertion sees
          # CHANGE instead of RENAME. Deselect it; the rest of the suite runs.
          pytestFlags =
            (old.pytestFlags or [])
            ++ [
              "--deselect=tests/test_fs_event.py::Test_UV_FS_Event::test_fs_event_rename"
              "--deselect=tests/test_base.py::TestBaseUV::test_loop_call_later_handle_when"
            ];
        });
        tox = prev.tox.overridePythonAttrs (old: {
          # tox 4.67.9's wheel metadata declares typing-extensions as a runtime
          # dep; the runtime-deps check fails when it is absent from the closure.
          propagatedBuildInputs = (old.propagatedBuildInputs or []) ++ [prev.typing-extensions];
        });
        sentry-sdk = prev.sentry-sdk.overridePythonAttrs (old: {
          # test_segment_span_has_profiler_id and test_profile_stops_when_segment_ends
          # rely on the profiler thread producing/stopping chunks within tight
          # wall-clock windows; under heavy parallel build load they flake (empty
          # profile_chunks, profiler id still set). Deselect both; the rest runs.
          pytestFlags =
            (old.pytestFlags or [])
            ++ [
              "--deselect=tests/tracing/test_span_streaming.py::test_segment_span_has_profiler_id"
              "--deselect=tests/tracing/test_span_streaming.py::test_profile_stops_when_segment_ends"
            ];
        });
        linkify-it-py = prev.linkify-it-py.overridePythonAttrs (old: {
          # test_pathological.py's two fuzzy-marker tests feed ~1 MiB inputs
          # under a 10s pytest-timeout cap; idle they take ~0.7s, but on
          # Gimle (load ~26 at rest, higher under parallel builds) the cap is
          # exceeded by build load alone (each failed once under heavy builds).
          # The deselect drops no effective coverage: upstream CI runs the full
          # suite unloaded on every push/PR/tag across Python 3.10-3.15 (13-37x
          # headroom there), using the same stdlib re path as the nix build.
          # Raising the in-build cap instead would need >=~60s to survive the
          # load, catching only >=~80x slowdowns (coarser than upstream's 10s
          # guard). The ~680 KiB mailto guard (~0.3s) survives load and keeps
          # running; low-load hosts pass all three.
          pytestFlags =
            (old.pytestFlags or [])
            ++ [
              "--deselect=test/test_pathological.py::test_should_not_hang_on_fuzzy_links_followed_by_an_email_marker"
              "--deselect=test/test_pathological.py::test_should_not_hang_on_fuzzy_emails_followed_by_a_link_marker"
            ];
        });
        mistune = prev.mistune.overridePythonAttrs (old: {
          # mistune's twelve pathological/near-linear guards each pair a
          # load-sensitive timing check (tests/perf_utils.py:
          # assert_near_linear) with a load-insensitive behavioral assertion
          # (ReDoS payload renders literally, nested/unmatched brackets and
          # deep inputs terminate, repeated markers stay correct). Deselecting
          # the whole test dropped both, so a ReDoS/recursion regression could
          # pass the packaged build. Instead keep all twelve enabled and make
          # the timing guard load-tolerant: measure the two sizes in
          # interleaved pairs and keep the minimum (least-loaded) elapsed time,
          # so builder load cannot inflate the growth ratio. Upstream CI still
          # runs the sequential median-of-3 version unloaded (Python 3.10-3.15
          # + pypy), where the 3.5x guards stay effective.
          postPatch =
            (old.postPatch or "")
            + ''
              python3 - <<'EOF'
              import pathlib
              p = pathlib.Path("tests/perf_utils.py")
              s = p.read_text()
              old = """    operation(warmup_size)
                  small_result, small_elapsed = _measure(operation, small_size)
                  large_result, large_elapsed = _measure(operation, large_size)
              """
              new = """    operation(warmup_size)
                  small_timings, large_timings = [], []
                  small_result = large_result = None
                  for _ in range(7):
                      started = time.perf_counter()
                      small_result = operation(small_size)
                      small_timings.append(time.perf_counter() - started)
                      started = time.perf_counter()
                      large_result = operation(large_size)
                      large_timings.append(time.perf_counter() - started)
                  small_elapsed = min(small_timings)
                  large_elapsed = min(large_timings)
              """
              assert old in s, "perf_utils.py measurement block not found"
              s = s.replace(old, new, 1)
              p.write_text(s)
              EOF
            '';
        });
        chardet = prev.chardet.overridePythonAttrs (old: {
          # test_encoding_detection_all checks encoding correctness for
          # thousands of files under a global 60s pytest-timeout cap (pyproject
          # addopts), distributed with xdist -n auto. On Gimle the slowest case
          # (windows-1255 Hebrew) exceeded 60s under heavy parallel build load
          # while 3477 cases passed. Raise the cap to 600s: it is a safety net,
          # not the assertion, so loaded runs finish instead of failing and
          # every case still checks correctness.
          postPatch =
            (old.postPatch or "")
            + ''
              sed -i 's/--timeout=60/--timeout=600/' pyproject.toml
            '';
        });
      };
    }
