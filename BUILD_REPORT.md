# Build report for idea 396

Result: READY FOR HUMAN REVIEW
- Tests: tests pass after 10 round(s); clean-room re-test: pass
- Outside check: none for this idea
- Fix model: gpt-oss-120b-MXFP4-Q4
- Spec tests [1, 2, 3, 4, 5, 6, 7, 8]: all have a test
- Test files changed after round 1: ['tests/mcap_fixtures.py']
- Secret scan (gitleaks): clean
- Calls to review by hand (0):
- Local git commit: yes (no remote; publishing is manual)

## Model review (Qwen3.6-35B-A3B-oQ8e-mtp; treat as a hint)
VERDICT: CONCERNS
- `tests/test_cli.py` references `MCAP_MAGIC` in `test_05` without importing it, causing a `NameError` at runtime.
- `tests/test_cli.py` contains an unused `_scan` stub that returns `code, {}`, which is dead code and would fail to capture output if invoked.
- Spec layout mandates `tests/fixtures/` with committed `.mcap` binaries, but `tests/mcap_fixtures.py` generates them dynamically at test time.
- `src/mcap_drift/__init__.py` mutates `builtins.MCAP_MAGIC`, a global namespace hack that is unconventional and risks collisions.
- `src/mcap_drift/mcap_compat.py` handles `mcap` writer API versioning but is absent from the spec's directory layout.
- No network access or out-of-scope file writes detected; all I/O is confined to `tmp_path` or user-provided paths.
- README claims align with implementation; no unsupported features or workflow deviations noted.
- No evidence of copied code; `mcap_compat.py` and rolling statistics appear custom-written for this project.

## Log
- round 1: own tests failing: collection or import error
- round 1: failed
- round 2: own tests failing: collection or import error
- round 2: failed
- round 2: src/mcap_drift/detector.py came back incomplete; kept the rest of the old file
- round 3: own tests failing: test_01_baseline_no_drift, test_02_drifted_channel_flagged, test_03_only_drifted_channel_flagged, test_04_report_written_to_json, test_05_export_zip_contains_three_files, test_06_model_xml_has_sensor_and_actuator_blocks, test_07_unmatched_pattern_is_clean, test_08_window_larger_than_log_flags_nothing
- round 3: failed
- round 4: own tests failing: test_01_baseline_no_drift, test_02_drifted_channel_flagged, test_03_only_drifted_channel_flagged, test_04_report_written_to_json, test_05_export_zip_contains_three_files, test_06_model_xml_has_sensor_and_actuator_blocks, test_07_unmatched_pattern_is_clean, test_08_window_larger_than_log_flags_nothing
- round 4: failed
- round 5: own tests failing: test_01_baseline_no_drift, test_02_drifted_channel_flagged, test_03_only_drifted_channel_flagged, test_04_report_written_to_json, test_05_export_zip_contains_three_files, test_06_model_xml_has_sensor_and_actuator_blocks, test_07_unmatched_pattern_is_clean, test_08_window_larger_than_log_flags_nothing
- round 5: failed
- round 5: src/mcap_drift/parser.py came back incomplete; kept the rest of the old file
- round 5: src/mcap_drift/exporter.py came back incomplete; kept the rest of the old file
- round 6: own tests failing: test_01_baseline_no_drift, test_02_drifted_channel_flagged, test_03_only_drifted_channel_flagged, test_04_report_written_to_json, test_05_export_zip_contains_three_files, test_06_model_xml_has_sensor_and_actuator_blocks, test_07_unmatched_pattern_is_clean, test_08_window_larger_than_log_flags_nothing
- round 6: failed
- round 7: own tests failing: test_01_baseline_no_drift, test_02_drifted_channel_flagged, test_03_only_drifted_channel_flagged, test_07_unmatched_pattern_is_clean, test_08_window_larger_than_log_flags_nothing
- round 7: failed
- round 7: tests/test_cli.py came back incomplete; kept the rest of the old file
- round 8: own tests failing: test_05_export_zip_contains_three_files
- round 8: failed
- out of rounds: handing over to gpt-oss-120b-MXFP4-Q4
- round 9: own tests failing: test_05_export_zip_contains_three_files
- round 9: failed
- round 9: src/mcap_drift/exporter.py came back incomplete; kept the rest of the old file
- round 10: tests pass

## Last test output
```
........                                                                 [100%]
8 passed in 0.24s

```

Repo: ~/lab/outputs/idea-396/repo
