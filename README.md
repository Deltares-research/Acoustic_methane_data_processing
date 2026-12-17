# Acoustic Methane Data Processing

Repository for processing acoustic sonar data and detecting methane bubble activity.

## Structure

```
src/acoustic_methane/   Core processing code
scripts/                Pipeline entrypoint
notebooks/              Analysis notebooks
configs/                Runtime configuration
data/                   raw/interim/processed/sample
outputs/                figures/tables/reports
tests/                  Minimal automated checks
```

## Quick Start

1. Create and activate your preferred Python environment.
2. Install dependencies:

   ```bash
   pip install -r requirements/dev.txt
   pip install -e .
   ```

3. Put your `.raw` sonar files in the configured raw-data folder. By default,
   the pipeline searches `data/raw` recursively and writes the NetCDF files and
   Sv plots to `data/processed`.
4. Run the pipeline:

   ```bash
   python scripts/run_pipeline.py --config configs/default.yaml
   ```

   To verify what will be processed without converting files:

   ```bash
   python scripts/run_pipeline.py --config configs/default.yaml --dry-run
   ```

   Update `paths.raw_data` and `paths.processed_data` in the YAML file to use
   different folders. The `raw_processing` section configures discovery and
   calibration/plot settings. Processing stops on the first file that fails,
   and reports the error rather than silently skipping it.

   Discovery modes:
   - `discovery_mode: standard` (default): discovers `.raw` files recursively
     when `recursive: true` (or only the top-level folder when `recursive: false`).
   - `discovery_mode: experiment_ek80`: for layouts like
     `<raw_data>/<day-folder>/*_ek80/*.raw`; one `.raw` file is selected per
     day folder using deterministic sorting.

## Processing a Raw Sonar File

The raw-data reader can be run as a command-line tool:

```powershell
python -m acoustic_methane.read_raw_data path\to\sonar_file.raw `
  --output-dir outputs\processed `
  --channel "WBT Tube 291337-15 ES120-7CD_ES"
```

Omit `--channel` to plot all channels. The command writes a NetCDF conversion and
an Sv plot to the output directory. For a reusable starting point, see
[templates/README.md](templates/README.md).

## Bubble Radius Estimation (Target Strength Inversion)

The package includes a physics-based helper to estimate equivalent bubble radius
from single-target strength (TS) observations:

```python
from acoustic_methane import estimate_radius_from_ts

result = estimate_radius_from_ts(
    ts_db=-53.5,
    frequency_hz=18_000.0,
    depth_m=25.0,
)

print(result.map_radius_mm, result.ci95_radius_mm)
```

The inversion uses a damped resonance bubble model and returns MAP/median
radius plus a 95% credible interval. This is intended for first-pass screening;
site-specific calibration and multi-frequency checks are still recommended for
quantitative flux studies.

Method references:
- Greinert, J., & Nützel, B. (2004), *Hydroacoustic experiments to establish a method for the determination of methane bubble fluxes at cold seeps*. https://doi.org/10.1007/s00367-003-0165-7
- Rychert, K. M., & Weber, T. C. (2020), *Tests of Acoustic Target Strength and Bubble Dissolution Models Using a Synthetic Bubble Generator*. https://doi.org/10.1175/JTECH-D-19-0133.1

## Bubble Flux Inversion (Greinert & Nützel 2004)

A separate implementation is available in `acoustic_methane.bubble_flux_inversion`
for calibration-based flux estimation:

```python
from acoustic_methane import (
    FluxCalibration,
    insonified_bubble_screen_volume_m3,
    volume_backscattering_strength_db,
)

volume_m3 = insonified_bubble_screen_volume_m3(
    range_m=15.0,
    beam_width_deg=2.2,
    screen_thickness_m=1.0,
)
mv_db = volume_backscattering_strength_db(
    received_level_db=165.0,
    source_level_db=232.0,
    range_m=15.0,
    insonified_volume_m3=volume_m3,
)

cal = FluxCalibration.from_points(
    mv_db=[-36.0, -30.0, -25.0, -21.0],
    flux_l_min=[0.5, 1.5, 4.0, 10.0],
)
flux_l_min = cal.invert(mv_db=mv_db)
```

This follows the paper workflow: compute MV from sonar levels and geometry, then
convert MV to flux via empirical calibration for the specific deployment.

To process a full TS echogram (ping x range) into candidate targets and radius
estimates:

```python
from acoustic_methane import detect_and_invert_targets

radius_table = detect_and_invert_targets(
    ts_grid_db=ts_grid,          # 2D array: (n_ping, n_range)
    ping_time=ping_time,         # length n_ping
    range_m=range_m,             # length n_range
    frequency_hz=18_000.0,
    threshold_db=-60.0,
)

print(radius_table.head())
```

## Data Policy

- Do not commit large or sensitive raw data.
- Keep only small sample datasets in `data/sample/`.
