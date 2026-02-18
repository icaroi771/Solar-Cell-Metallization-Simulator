"""Device IV module: Solcore structure + analytical two-diode model.
Run: python -m src.physics
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend for threading
import matplotlib.pyplot as plt
from scipy import constants

from src.config import SimulationParams, get_base_params


def build_cell_structure(params: SimulationParams) -> Dict[str, object]:
    """Builds a minimal Solcore structure for the device.

    The IV equation is handled analytically, but we still define the layers
    using Solcore materials to keep the device definition explicit.
    """
    try:
        from solcore.structure import Layer
        from solcore.materials import Si, SiO2
    except Exception as exc:
        return {"emitter": None, "base": None, "passivation": None, "error": exc}

    emitter = Layer(
        width=params.emitter_thickness_um * 1e-6,
        material=Si(T=params.temperature_k, Nd=params.emitter_doping_cm3),
    )
    base = Layer(
        width=params.base_thickness_um * 1e-6,
        material=Si(T=params.temperature_k, Na=params.base_doping_cm3),
    )
    passivation = Layer(
        width=params.passivation_thickness_nm * 1e-9,
        material=SiO2(T=params.temperature_k),
    )

    return {"emitter": emitter, "base": base, "passivation": passivation}


def _diode_current_density(
    voltage: np.ndarray,
    params: SimulationParams,
    use_metalized: bool,
    illumination: bool,
    jl_scale: float = 1.0,
    shading_factor: float = 0.0,
) -> np.ndarray:
    """Compute current density as a function of voltage using a two-diode model.

    If ``shading_factor > 0``, effective saturation currents are area-weighted:
    - Passivated region fraction ``(1 - shading_factor)`` with low recombination.
    - Metallized region fraction ``shading_factor`` with higher recombination.
    """
    q = constants.e
    k = constants.k
    t = params.temperature_k

    # Compute effective J0 when metallization shading is present.
    if shading_factor > 0.0 and not use_metalized:
        # Area-weighted average between passivated and metallized regions.
        f_met = shading_factor
        f_pass = 1.0 - f_met
        
        j01 = (params.j01_passivated_a_cm2 * f_pass) + (params.j01_metal_a_cm2 * f_met)
        j02 = (params.j02_passivated_a_cm2 * f_pass) + (params.j02_metal_a_cm2 * f_met)
    else:
        # Legacy behavior: choose fully metallized or fully passivated values.
        j01 = params.j01_metal_a_cm2 if use_metalized else params.j01_passivated_a_cm2
        j02 = params.j02_metal_a_cm2 if use_metalized else params.j02_passivated_a_cm2

    j01_term = j01 * (np.exp(q * voltage / (params.ideality_factor_1 * k * t)) - 1.0)
    j02_term = j02 * (np.exp(q * voltage / (params.ideality_factor_2 * k * t)) - 1.0)

    jl = params.jl_ma_cm2 * 1e-3 * jl_scale if illumination else 0.0
    return jl - j01_term - j02_term


def generate_iv_curve(
    params: SimulationParams,
    v_min: float,
    v_max: float,
    points: int,
    illumination: bool = True,
    use_metalized: bool = False,
    shading_factor: float = 0.0,
) -> pd.DataFrame:
    """Generate an IV curve using a two-diode model (A/cm2, V).

    Args:
        shading_factor: Fraction of area covered by metal (0-1). If greater than
            zero, effective J0 is computed by area-weighting passivated and
            metallized regions.
    """
    voltage = np.linspace(v_min, v_max, points)
    current = _diode_current_density(
        voltage, 
        params, 
        use_metalized, 
        illumination,
        shading_factor=shading_factor
    )

    return pd.DataFrame(
        {
            "voltage_v": voltage,
            "current_a_cm2": current,
            "illumination": illumination,
            "metalized": use_metalized,
        }
    )


def save_iv_outputs(
    dark_df: pd.DataFrame,
    light_df: pd.DataFrame,
    output_dir: Path,
) -> Tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    dark_path = output_dir / "iv_dark.csv"
    light_path = output_dir / "iv_light.csv"
    plot_path = output_dir / "iv_curves.png"

    dark_df.to_csv(dark_path, index=False)
    light_df.to_csv(light_path, index=False)

    plt.figure(figsize=(7.5, 5.0))
    plt.plot(dark_df["voltage_v"], dark_df["current_a_cm2"], label="Dark")
    plt.plot(light_df["voltage_v"], light_df["current_a_cm2"], label="Light")
    plt.axhline(0.0, color="#333333", linewidth=0.8)
    plt.axvline(0.0, color="#333333", linewidth=0.8)
    plt.xlabel("Voltage (V)")
    plt.ylabel("Current density (A/cm2)")
    plt.legend()
    plt.tight_layout()
    plt.savefig(plot_path, dpi=160)
    plt.close()

    return dark_path, light_path, plot_path


def run_iv_curve(
    params: SimulationParams | None = None,
    v_min: float = -0.2,
    v_max: float = 0.8,
    points: int = 401,
    output_dir: Path | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    params = params or get_base_params()
    structure = build_cell_structure(params)
    if structure.get("error") is not None:
        print("Warning: Solcore unavailable. Proceeding with the analytical model only.")
        print(f"Details: {structure['error']}")

    dark_df = generate_iv_curve(
        params,
        v_min=v_min,
        v_max=v_max,
        points=points,
        illumination=False,
    )
    light_df = generate_iv_curve(
        params,
        v_min=v_min,
        v_max=v_max,
        points=points,
        illumination=True,
    )

    if output_dir is not None:
        save_iv_outputs(dark_df, light_df, output_dir)

    return dark_df, light_df


def run_curva_iv(
    params: SimulationParams | None = None,
    v_min: float = -0.2,
    v_max: float = 0.8,
    points: int = 401,
    output_dir: Path | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Backward-compatible alias for ``run_iv_curve``."""
    return run_iv_curve(
        params=params,
        v_min=v_min,
        v_max=v_max,
        points=points,
        output_dir=output_dir,
    )


def solve_iv_with_series(
    params: SimulationParams,
    v_min: float,
    v_max: float,
    points: int,
    rs_ohm_cm2: float,
    shading_factor: float,
    illumination: bool,
) -> pd.DataFrame:
    """Solve IV curve with series resistance by fixed-point iteration.

    The model applies effective area-weighted J0 values based on metallization
    fraction (``shading_factor``).
    """
    voltage = np.linspace(v_min, v_max, points)
    current = _diode_current_density(
        voltage,
        params,
        use_metalized=False,
        illumination=illumination,
        jl_scale=max(0.0, 1.0 - shading_factor),
        shading_factor=shading_factor,  # Aplica ponderação de J0
    )

    for _ in range(30):
        v_internal = voltage + current * rs_ohm_cm2
        next_current = _diode_current_density(
            v_internal,
            params,
            use_metalized=False,
            illumination=illumination,
            jl_scale=max(0.0, 1.0 - shading_factor),
            shading_factor=shading_factor,  # Aplica ponderação de J0
        )
        current = 0.6 * current + 0.4 * next_current

    return pd.DataFrame(
        {
            "voltage_v": voltage,
            "current_a_cm2": current,
            "illumination": illumination,
            "metalized": True,
        }
    )


def _print_summary(params: SimulationParams) -> None:
    print("IV curve: base parameters")
    for key, value in asdict(params).items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parents[1]
    output_dir = base_dir / "outputs" / "iv_curve"

    _print_summary(get_base_params())
    run_iv_curve(output_dir=output_dir)
    print(f"Results saved to: {output_dir}")
