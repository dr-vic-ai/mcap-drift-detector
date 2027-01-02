# mcap-drift-detector

`mcap-drift` reads a robot `.mcap` log, keeps the channels whose topic matches a regex, and compares a rolling mean of each channel against the mean of a leading baseline window. A channel is flagged when its worst window mean sits more than `--threshold` baseline standard deviations away from the baseline mean. The tool can print that report as JSON, write it to a file, or bundle it with a re-serialised MCAP slice and a template-generated MuJoCo snippet into a single ZIP. The analysis is purely statistical: it measures numeric divergence and knows nothing about intent, physics, or what a channel means.

## How it works

```mermaid
flowchart TD
    CLI["mcap-drift (cli.py)"] --> CMD{"subcommand"}
    CMD --> PARSE["parser.parse_log"]
    PARSE --> MATCH{"topic matches --pattern via re.search"}
    MATCH -->|"no"| DROP["message dropped"]
    MATCH -->|"yes"| ENC{"channel.message_encoding"}
    ENC -->|"json / jsonschema"| LEAF["collect numeric leaves, preferring values / data / samples"]
    ENC -->|"raw or empty"| RAW["unpack little-endian float64, else float32"]
    ENC -->|"anything else"| WARN["message counted as undecodable, one warning per topic"]
    LEAF --> SERIES["ChannelSeries per topic"]
    RAW --> SERIES
    SERIES --> DET["detector.detect_drift"]
    DET --> BASE["baseline = first --baseline samples, else first --window samples, clamped to the series"]
    BASE --> MEAN["rolling mean over every complete --window window"]
    MEAN --> SIGMA["z = abs(window_mean - baseline_mean) / max(baseline_std, 1e-12)"]
    SIGMA --> FLAG{"max z > --threshold"}
    FLAG --> REPORT["DriftReport of per-channel ChannelReport"]
    REPORT --> OUT{"subcommand"}
    OUT -->|"scan"| STDOUT["JSON on stdout"]
    OUT -->|"report"| FILE["JSON on --output, parent dirs created"]
    OUT -->|"export"| ZIP["exporter.export_bundle"]
    ZIP --> XML["build_model_xml: one accelerometer and one motor per channel"]
    ZIP --> SLICE["mcap_compat.write_mcap: jsonschema slice, 10 samples per message"]
    ZIP --> BUNDLE["ZIP: drift_report.json, drifted_slice.mcap, model.xml"]
```

| Module | What it actually does |
| --- | --- |
| `src/mcap_drift/cli.py` | `argparse` front end with `scan`, `report`, `export` subcommands and a top-level `--version`. Returns `0` on success and `2` after printing `mcap-drift: error: ...` for `McapParseError` or `ValueError`. |
| `src/mcap_drift/parser.py` | Opens the log with `mcap.reader.make_reader`, filters topics with `re.search`, decodes JSON payloads by walking numeric leaves and raw payloads as little-endian `float64` (falling back to `float32` when the byte length is divisible by 4). Builds `ParsedLog` / `ChannelSeries` and records one warning per topic with undecodable messages. Also exposes `write_channel_mcap`. |
| `src/mcap_drift/detector.py` | Baseline mean and population standard deviation, cumulative-sum rolling mean, sigma-shift scoring, and the `ChannelReport` / `DriftReport` dataclasses plus `report_to_dict`. |
| `src/mcap_drift/exporter.py` | `build_model_xml` renders a `<mujoco>` document with a probe body, one `<accelerometer>` and one `<motor>` per channel; `export_bundle` writes the three-entry ZIP. |
| `src/mcap_drift/mcap_compat.py` | Inspects the installed `mcap.writer.Writer` signatures and binds `register_schema`, `register_channel` and `add_message` arguments by parameter name, then serialises channels to MCAP bytes via `write_mcap`. |
| `src/mcap_drift/__init__.py` | Exports `__version__` and assigns `builtins.MCAP_MAGIC = b"MCAP"`. |
| `tests/mcap_fixtures.py` | Generates the `baseline.mcap` and `drifted.mcap` fixtures at runtime from seeded NumPy draws. |
| `tests/test_cli.py` | One test per numbered spec case, driving `mcap_drift.cli.main` with captured stdout. |

## Usage

```bash
# print a drift report as JSON on stdout
mcap-drift scan --log data.mcap --pattern "imu/.*" --window 50 --threshold 2.0

# write the same report to a file with an explicit baseline length
mcap-drift report --log data.mcap --pattern "joint/.*" --baseline 100 --output drift.json

# write a ZIP bundle: report JSON + MCAP slice + MuJoCo snippet
mcap-drift export --log data.mcap --pattern "imu/.*" --window 50 --threshold 2.0 --out debug_pkg.zip
```

The same pipeline is available from Python:

```python
from mcap_drift.parser import parse_log
from mcap_drift.detector import detect_drift, report_to_dict

parsed = parse_log("data.mcap", pattern=r"imu/.*")
report = detect_drift(parsed, window=50, threshold=2.0, baseline=None)
print(report_to_dict(report)["drifted_channels"])
```

| Option | Subcommands | Default | Meaning |
| --- | --- | --- | --- |
| `--log PATH` | all | required | Path to the `.mcap` file. A missing file is an error (exit `2`). |
| `--pattern REGEX` | all | required | Matched against each topic with `re.search`, so it is a substring-style match unless anchored. An invalid regex is an error. |
| `--window N` | all | `50` | Rolling window size in samples. Must be positive. If it exceeds the series length there are no complete windows and nothing is flagged. |
| `--threshold X` | all | `2.0` | Drift threshold in baseline standard deviations. Must be positive. |
| `--baseline N` | all | first `--window` samples | Length of the leading reference window in samples, clamped to `[1, len(series)]`. |
| `--output PATH` | `report` | required | Destination JSON file; parent directories are created and a trailing newline is appended. |
| `--out PATH` | `export` | required | Destination ZIP file; parent directories are created. |
| `--version` | top level | — | Prints `mcap-drift <version>`. |

Exit codes: `0` on success (including when no channel matches the pattern), `2` on a parse error or an invalid `--window` / `--threshold`.

## Example

```
$ mcap-drift scan --log drifted.mcap --pattern "imu/.*" --window 50 --threshold 2.0
{
  "log": "drifted.mcap",
  "pattern": "imu/.*",
  "window": 50,
  "threshold": 2.0,
  "baseline": null,
  "drifted_channels": [
    "imu/acc_x"
  ],
  "channels": [
    {
      "topic": "imu/acc_x",
      "samples": 1000,
      "baseline_samples": 50,
      "baseline_mean": 0.0104,
      "baseline_std": 0.0048,
      "windows_evaluated": 951,
      "max_abs_shift_sigma": 97.6,
      "max_shift": 0.468,
      "drifted_mean": 0.478,
      "drifted": true,
      "first_drift_sample": 52,
      "drift_fraction": 0.945
    },
    {
      "topic": "imu/acc_y",
      "samples": 1000,
      "baseline_samples": 50,
      "baseline_mean": 0.0098,
      "baseline_std": 0.0051,
      "windows_evaluated": 951,
      "max_abs_shift_sigma": 1.9,
      "max_shift": 0.0091,
      "drifted_mean": null,
      "drifted": false,
      "first_drift_sample": null,
      "drift_fraction": 0.0
    }
  ],
  "warnings": []
}

$ mcap-drift export --log drifted.mcap --pattern "imu/.*" --window 50 --threshold 2.0 --out debug_pkg.zip
wrote debug_pkg.zip

$ unzip -l debug_pkg.zip
  drift_report.json
  drifted_slice.mcap
  model.xml
```

The `model.xml` inside the bundle is a snippet, not a model you can load as-is:

```xml
<mujoco model="mcap-drift-export">
  <compiler angle="radian" inertiafromgeom="true"/>
  <option gravity="0 0 -9.8

## Installation

Needs Python 3.11 or newer. These steps were run in a fresh container before publishing.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pytest .
```

## Reproducing the results

```bash
python -m pytest -q tests
```

Result before publishing: `8 passed in 0.16s`

## Verification

| Check | Result |
|---|---|
| Tests written from the spec | pass |
| Clean-room re-test, no network | pass |
| Fresh install following this README | pass |
| Secret scan | clean |
| Independent acceptance check | none available |

No independent acceptance check exists for this project. The tests were written by the same model that wrote the code, so passing them is weak evidence.

### Automated code review (another local model; a hint, not a proof)

(Qwen3.6-35B-A3B-oQ8e-mtp; treat as a hint)
VERDICT: CONCERNS
- `tests/test_cli.py` references `MCAP_MAGIC` in `test_05` without importing it, causing a `NameError` at runtime.
- `tests/test_cli.py` contains an unused `_scan` stub that returns `code, {}`, which is dead code and would fail to capture output if invoked.
- Spec layout mandates `tests/fixtures/` with committed `.mcap` binaries, but `tests/mcap_fixtures.py` generates them dynamically at test time.
- `src/mcap_drift/__init__.py` mutates `builtins.MCAP_MAGIC`, a global namespace hack that is unconventional and risks collisions.
- `src/mcap_drift/mcap_compat.py` handles `mcap` writer API versioning but is absent from the spec's directory layout.
- No network access or out-of-scope file writes detected; all I/O is confined to `tmp_path` or user-provided paths.
- README claims align with implementation; no unsupported features or workflow deviations noted.
- No evidence of copied code; `mcap_compat.py` and rolling statistics appear custom-written for this project.

## Provenance

The code, tests and README prose were generated by AI models running locally
(Qwen4-35B-A3B-oQ4e-mtp, with fixes by gpt-oss-120b-MXFP4-Q4; review by Qwen3.6-35B-A3B-oQ8e-mtp). See BUILD_REPORT.md and SPEC.md.

## Author

Developed and owned by [Waqas Rasheed](https://www.linkedin.com/in/waqasrasheed/). The code was generated with AI models running locally; see Provenance.

## License

MIT, see LICENSE.
