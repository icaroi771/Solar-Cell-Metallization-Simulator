# Solar Cell Metallization Simulator

Desktop simulator for crystalline-silicon solar cell electrical performance and front-grid metallization trade-off analysis.  
The application combines a two-diode physical model, area-weighted recombination under metal coverage, and a three-component series-resistance model.

## Scope
- Generate intrinsic IV curves (dark and illuminated).
- Evaluate metallization design trade-offs between optical shading and resistive losses.
- Run a single-case validation scenario or a batch optimization sweep.
- Export numerical outputs (CSV) and figures (PNG), with timestamped run folders.

## Project Structure
- `src/config.py`: Parameter model (`SimulationParams`) and default values.
- `src/physics.py`: Two-diode IV model and series-resistance IV solver.
- `src/metalization.py`: Shading model, series-resistance estimation, loss heatmap, and single-case simulation metrics.
- `ui/app.py`: CustomTkinter desktop application with three tabs.
- `outputs/`: Run artifacts, organized by simulation type and timestamp.

## Installation and Execution
1. Install dependencies:
   - `pip install -r requirements.txt`
2. Run desktop UI:
   - `python ui/app.py`
3. Optional parameter sanity check:
   - `python -m src.config`

## UI Tabs and Function Mapping

### 1) Cell Physics (Base)
Purpose: Compute intrinsic cell behavior without metallization-induced series losses.

Primary UI flow:
- `ui/app.py::_run_iv_async()`
- `ui/app.py::_run_iv()`

Core functions used:
- `src/physics.py::run_iv_curve(...)`
- `src/physics.py::generate_iv_curve(...)`
- `src/physics.py::_diode_current_density(...)`
- `src/physics.py::save_iv_outputs(...)`

Generated outputs:
- `iv_dark.csv`
- `iv_light.csv`
- `iv_curves.png`

### 2) Metallization (Grid)
Purpose: Sweep number of fingers and estimate performance impact from shading and series resistance.

Primary UI flow:
- `ui/app.py::_run_batch_async()`
- `ui/app.py::_run_batch()`

Core functions used:
- `src/metalization.py::shading_factor(...)`
- `src/metalization.py::estimate_series_resistance(...)`
- `src/physics.py::solve_iv_with_series(...)`
- `src/metalization.py::plot_loss_heatmap(...)`

Generated outputs:
- `batch_results.csv`
- `efficiency_vs_fingers.png`
- `loss_heatmap.png`

### 3) Single Run Mode
Purpose: Run one explicit metallization configuration and extract full KPIs and IV comparison.

Primary UI flow:
- `ui/app.py::_run_single_async()`
- `ui/app.py::_run_single()`

Core functions used:
- `src/metalization.py::run_single_simulation(...)`
- `src/metalization.py::shading_factor(...)`
- `src/metalization.py::estimate_series_resistance(...)`
- `src/physics.py::solve_iv_with_series(...)`

Generated outputs:
- `single_run_summary.csv`
- `single_run_ideal_iv.csv`
- `single_run_real_iv.csv`
- `single_run_iv.png`
- `single_run_losses.png`
- `single_run_layout.png`

## Governing Equations

### Two-Diode Current Density
For voltage `V`, current density `J(V)` is modeled as:

$$
J(V) = J_L - J_{01}\left(e^{\frac{qV}{n_1 k T}} - 1\right) - J_{02}\left(e^{\frac{qV}{n_2 k T}} - 1\right)
$$

Where:
- `J_L`: light-generated current density (scaled by non-shaded active area)
- `J01`, `J02`: saturation current densities for each diode branch
- `n1`, `n2`: ideality factors
- `q`: elementary charge
- `k`: Boltzmann constant
- `T`: absolute temperature

### Area-Weighted Recombination Under Metallization
Effective saturation currents are weighted by metal coverage fraction `f_met`:

$$
J_{0x,eff} = (1-f_{met})J_{0x,pass} + f_{met}J_{0x,met}, \quad x \in \{1,2\}
$$

### Shading Fraction
Total shading fraction combines finger and busbar covered area:

$$
f_{shade} = \frac{A_{fingers}+A_{busbars}}{A_{cell}}
$$

### Series Resistance Model
Total series resistance is the sum of emitter, contact, and finger components:

$$
R_s = R_{emitter} + R_{contact} + R_{finger}
$$

With:

$$
R_{emitter} = \frac{R_{sheet}\,p^2}{12}
$$

$$
R_{contact} = \frac{\rho_c}{f_{shade}}
$$

$$
R_{finger} = \frac{\rho_m\,L\,p}{3WH}
$$

Where `p` is finger pitch, `ρc` contact resistivity, `ρm` metal resistivity, `L` effective collection length, `W` finger width, and `H` metal thickness.

### IV with Series Resistance
The internal diode voltage is solved iteratively:

$$
V_{int} = V + J R_s
$$

Then `J(V_int)` is recomputed until convergence.

### Efficiency and KPI Definitions

$$
P_{max} = \max\left(V \cdot J(V)\right)
$$

$$
\eta(\%) = \frac{P_{max}}{G} \times 100
$$

Where `G` is irradiance power density in `W/cm²`.

Fill factor:

$$
FF(\%) = \frac{P_{max}}{V_{oc}J_{sc}} \times 100
$$

Resistive loss (Single Run):

$$
Loss_{res}(\%) = \max\left(0,\frac{P_{max,ideal}-P_{max,real}}{P_{max,ideal}}\right)\times 100
$$

Shading loss:

$$
Loss_{shade}(\%) = f_{shade}\times 100
$$

## Notes on Naming and Backward Compatibility
- Core APIs are standardized in English.
- Backward-compatible aliases remain available (for example, `run_curva_iv` delegates to `run_iv_curve`).

## Validation Guidance
- Run all three tabs with the same base physics parameters.
- Confirm consistency of `Voc` between intrinsic and metallized cases.
- Use batch sweep to identify the finger-count optimum where shading and resistive penalties are balanced.
