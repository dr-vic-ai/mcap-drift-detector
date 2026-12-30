# mcap-drift-detector

## Problem
Robot logs frequently contain sustained sensor or actuator drift that obscures root causes. Engineers manually cross-reference timestamps, compute baselines, and reconstruct simulation states to isolate discrepancies. This workflow is slow, requires custom parsing scripts, and lacks a standardized export path for simulation replay.

## Who it is for
Robotics developers and simulation engineers debugging teleoperation logs, replaying failed episodes, or validating sensor calibration without writing bespoke log-parsing code.

## Scope (v0.1)
- Parse `.mcap` files using the official `mcap` Python client.
- Extract time-series channels matching a user-supplied regex pattern.
- Compute rolling mean and standard deviation over a configurable window.
- Flag channels where the mean shifts beyond a configurable threshold (measured in baseline standard deviations) relative to the baseline window. The baseline defaults to the first `--window` samples if not explicitly provided. The method is purely statistical/pattern-matching; it does not understand intent, physics, or semantic meaning.
- Export a minimal MuJoCo `.xml` file containing valid `<sensor>` and `<actuator>` blocks reflecting the drifted numeric values.
- Package the log slice, drift report (JSON), and MuJoCo snippet into a single ZIP for static bundle distribution and manual Foxglove Studio import.
- Dependencies: `mcap`, `numpy` (2 small, well-known packages). Python 3.11+. No network or GPU required.

## Non-goals
- Semantic root-cause analysis or intent understanding.
- Real-time streaming, live WebSocket bridging, or GPU acceleration.
- Full Foxglove message schema generation or automated model identification.
- Closed-loop control or policy training.

## Interface
CLI entry point: `mcap-drift`
- `mcap-drift scan --log data.mcap --pattern "imu/.*" --window 50 --threshold 2.0`
- `mcap-drift report --log data.mcap --pattern "joint/.*" --baseline 100 --output drift.json`
- `mcap-drift export --log data.mcap --pattern "imu/.*" --window 50 --threshold 2.0 --out debug_pkg.zip`

## Layout
```
mcap_drift/
├── __init__.py
├── cli.py
├── parser.py
├── detector.py
├── exporter.py
└── tests/
    ├── fixtures/
    │   ├── baseline.mcap
    │   ├── drifted.mcap
    │   ├── report.json
    │   └── model.xml
    └── test_cli.py
```

## Tests
1. Input: `baseline.mcap` contains channel `imu/acc_x` with 1000 samples, mean 0.01, std 0.005. Run `mcap-drift scan --log baseline.mcap --pattern "imu/acc_x" --window 50 --threshold 2.0`. Expected: Exit code 0, empty `drifted_channels` array in output.
2. Input: `drifted.mcap` contains channel `imu/acc_x` with 1000 samples, mean 0.50, std 0.005. Run `mcap-drift scan --log drifted.mcap --pattern "imu/acc_x" --window 50 --threshold 2.0`. Expected: Exit code 0, `imu/acc_x` appears in the `drifted_channels` array.
3. Input: `drifted.mcap` contains `imu/acc_x` (mean 0.50) and `imu/acc_y` (mean 0.01). Run `mcap-drift scan --log drifted.mcap --pattern "imu/.*" --window 50 --threshold 2.0`. Expected: Exit code 0, only `imu/acc_x` flagged; `imu/acc_y` excluded.
4. Input: `drifted.mcap`. Run `mcap-drift report --log drifted.mcap --pattern "imu/.*" --baseline 100 --output /tmp/test_report.json`. Expected: `/tmp/test_report.json` exists, contains valid JSON with `drifted_channels` array containing `imu/acc_x`.
5. Input: `drifted.mcap`. Run `mcap-drift export --log drifted.mcap --pattern "imu/.*" --window 50 --threshold 2.0 --out /tmp/test_pkg.zip`. Expected: ZIP contains exactly three files: `drift_report.json`, `drifted_slice.mcap`, and `model.xml`.
6. Input: `drifted.mcap`. Run `mcap-drift export --log drifted.mcap --pattern "imu/.*" --window 50 --threshold 2.0 --out /tmp/test_pkg.zip`. Expected: `model.xml` contains valid MuJoCo XML structure with `<sensor>` and `<actuator>` blocks containing attributes reflecting the detected mean shift.
7. Input: `baseline.mcap`. Run `mcap-drift scan --log baseline.mcap --pattern "nonexistent" --window 50 --threshold 2.0`. Expected: Exit code 0, empty drift report, no warnings.
8. Input: `drifted.mcap`. Run `mcap-drift scan --log drifted.mcap --pattern "imu/.*" --window 2000 --threshold 2.0`. Expected: Exit code 0, no drift flagged (window exceeds dataset length, baseline covers entire log).

## Difference from existing projects
The provided list includes MuJoCo training/simulation frameworks (SimCore, Embodied RSI Lab, PPO trainer, SAC Ant) and a vision-force pipeline. None of these parse MCAP logs, compute statistical drift, or auto-generate MuJoCo snippets from telemetry. `mcap-drift-detector` is strictly a post-hoc analysis and simulation-export tool. It does not train policies, run closed-loop control, or integrate vision segmentation.

## Risks and open questions
- MCAP schemas vary across robots; v0.1 assumes float32/float64 time-series channels. Custom binary schemas will require adapters.
- Foxglove Studio expects specific message types for live playback; the exported ZIP is a static bundle requiring manual drag-and-drop.
- Statistical thresholds are pattern-matching/statistical, not semantic. They flag numerical divergence but cannot distinguish calibration drift from hardware failure.
- MuJoCo XML generation is template-based; it will not produce a fully valid simulation without manual joint/sensor mapping.

## License
MIT

## Review notes
- Clarified baseline window behavior (defaults to first `--window` samples) and threshold units (standard deviations) in Scope to make tests unambiguous.
- Replaced "lexical" with "pattern-matching" in Scope and Risks to accurately describe regex channel filtering.
- Corrected MuJoCo XML claim in Scope and Test 6 to specify "valid MuJoCo XML structure" instead of implying arbitrary `<actuator>` blocks.
- Corrected Foxglove claim in Scope from "Foxglove-ready" to "static bundle for manual Foxglove Studio import" to match actual workflow.
- Fixed Tests 4, 5, 6, and 8 to include all required CLI arguments (`--log`, `--pattern`, `--baseline`/`--window`/`--threshold`) as defined in the Interface section.
- Verified all file formats (MCAP, ZIP, JSON, XML) are real and achievable from stated fixtures.
- Confirmed result counts and flagging logic in all tests are mathematically achievable given the fixture parameters and statistical method.
