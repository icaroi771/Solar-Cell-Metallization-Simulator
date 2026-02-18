"""Metallization module: resistive losses, shading, and loss maps."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend for threading
import matplotlib.pyplot as plt

from src.config import SimulationParams
from src.physics import solve_iv_with_series


def shading_factor(
    num_fingers: int,
    finger_width_um: float,
    cell_size_mm: float,
    num_busbars_grid: int = 20,
    width_busbar_mm: float = 0.5,
) -> float:
    """Compute total shading fraction from fingers and busbars.

    Args:
        num_fingers: Number of collection fingers.
        finger_width_um: Finger width in micrometers.
        cell_size_mm: Cell side length in millimeters.
        num_busbars_grid: Number of primary busbars.
        width_busbar_mm: Width of each busbar in millimeters.

    Returns:
        Fraction of cell area covered by metal (fingers + busbars).
    """
    cell_width_cm = cell_size_mm / 10.0
    cell_area_cm2 = cell_width_cm ** 2
    
    # Finger area in cm2.
    finger_width_cm = finger_width_um * 1e-4
    area_fingers = num_fingers * finger_width_cm * cell_width_cm
    
    # Busbar area in cm2.
    width_busbar_cm = width_busbar_mm / 10.0
    area_busbars = num_busbars_grid * width_busbar_cm * cell_width_cm
    
    # Total shading fraction.
    total_shading_area = area_fingers + area_busbars
    shading_total = total_shading_area / cell_area_cm2
    
    return max(0.0, min(0.98, shading_total))


def estimate_series_resistance(
    params: SimulationParams,
    num_fingers: int,
    finger_width_um: float,
    num_busbars: int,
    shading_factor: float = 0.02,
) -> float:
    """Estimate total series resistance (Ω·cm²) using a Basore-style model.

    The model sums three components: emitter transport, contact interface,
    and finger collection resistance.

    Args:
        params: Device and material parameter set.
        num_fingers: Number of collection fingers.
        finger_width_um: Finger width in micrometers.
        num_busbars: Number of busbars (kept for API compatibility).
        shading_factor: Fraction of cell area covered by metal (0-1).

    Returns:
        Total series resistance in Ω·cm².
    """
    cell_size_cm = params.cell_size_mm / 10.0
    finger_width_cm = finger_width_um * 1e-4
    finger_thickness_cm = params.metal_thickness_um * 1e-4

    if finger_width_cm <= 0.0 or finger_thickness_cm <= 0.0:
        return 0.0

    finger_spacing_cm = cell_size_cm / max(num_fingers, 1)

    # --- 1) Emitter resistance (lateral transport in silicon) ---
    # R_emitter = (R_sheet × pitch²) / 12
    r_emitter_cm2 = params.rsheet_ohm_sq * (finger_spacing_cm**2) / 12.0

    # --- 2) Contact resistance (metal/Si interface) ---
    # R_contact = ρ_contact / shading_factor
    shading_safe = max(shading_factor, 0.001)  # Avoid division by zero.
    r_contact_cm2 = params.contact_resistivity_ohm_cm2 / shading_safe

    # --- 3) Finger resistance (metal collection path) ---
    # Basore: R_finger = (ρ × L × pitch) / (3 × W × H)
    # where L is half-cell collection length (cell_width / 2)
    finger_length_cm = cell_size_cm / 2.0
    r_finger_cm2 = (
        params.metal_resistivity_ohm_cm
        * finger_length_cm
        * finger_spacing_cm
        / (3.0 * finger_width_cm * finger_thickness_cm)
    )

    # --- Total ---
    r_total_cm2 = r_emitter_cm2 + r_contact_cm2 + r_finger_cm2
    return r_total_cm2


def plot_loss_heatmap(
    num_fingers: int,
    num_busbars: int,
    params: SimulationParams,
    output_dir: Path,
    grid_size: int = 120,
) -> Path:
    cell_size_mm = params.cell_size_mm
    width_mm = cell_size_mm
    height_mm = cell_size_mm

    x = np.linspace(0, width_mm, grid_size)
    y = np.linspace(0, height_mm, grid_size)
    xx, yy = np.meshgrid(x, y)

    busbars = np.linspace(0.1 * width_mm, 0.9 * width_mm, max(num_busbars, 1))
    distances = np.min(np.abs(xx[..., None] - busbars), axis=-1)

    max_dist = np.max(distances) if np.max(distances) > 0 else 1.0
    loss_map = distances / max_dist

    output_dir.mkdir(parents=True, exist_ok=True)
    plot_path = output_dir / "loss_heatmap.png"

    plt.figure(figsize=(6.5, 5.2))
    im = plt.imshow(
        loss_map,
        origin="lower",
        extent=[0, width_mm, 0, height_mm],
        cmap="coolwarm",
        aspect="equal",
    )

    finger_spacing = width_mm / (num_fingers + 1)
    for i in range(1, num_fingers + 1):
        x_pos = i * finger_spacing
        plt.plot([x_pos, x_pos], [0, height_mm], color="black", linewidth=0.3)

    for x_pos in busbars:
        plt.plot([x_pos, x_pos], [0, height_mm], color="black", linewidth=1.4)

    plt.xlabel("X (mm)")
    plt.ylabel("Y (mm)")
    cbar = plt.colorbar(im)
    cbar.set_label("Relative voltage drop (a.u.)")
    plt.tight_layout()
    plt.savefig(plot_path, dpi=160)
    plt.close()

    return plot_path


def run_single_simulation(
    params: SimulationParams,
    num_fingers: int,
    finger_width_um: float,
    num_busbars: int,
    v_min: float,
    v_max: float,
    points: int,
) -> Dict[str, object]:
    """Runs a single metallization scenario and returns metrics and IV data."""

    def _interp_at_zero(x: np.ndarray, y: np.ndarray) -> float:
        return float(np.interp(0.0, x, y))

    def _interp_x_at_zero(y: np.ndarray, x: np.ndarray) -> float:
        sign_change = np.where(np.diff(np.sign(y)) != 0)[0]
        if sign_change.size == 0:
            return float("nan")
        idx = int(sign_change[0])
        x0, x1 = x[idx], x[idx + 1]
        y0, y1 = y[idx], y[idx + 1]
        if y1 == y0:
            return float(x0)
        return float(x0 + (0.0 - y0) * (x1 - x0) / (y1 - y0))

    shade = shading_factor(
        num_fingers,
        finger_width_um,
        params.cell_size_mm,
        params.num_busbars_grid,
        params.width_busbar_mm,
    )
    rs = estimate_series_resistance(params, num_fingers, finger_width_um, num_busbars, shade)

    iv_ideal = solve_iv_with_series(
        params,
        v_min=v_min,
        v_max=v_max,
        points=points,
        rs_ohm_cm2=0.0,
        shading_factor=0.0,
        illumination=True,
    )
    iv_real = solve_iv_with_series(
        params,
        v_min=v_min,
        v_max=v_max,
        points=points,
        rs_ohm_cm2=rs,
        shading_factor=shade,
        illumination=True,
    )

    volt_ideal = iv_ideal["voltage_v"].to_numpy()
    curr_ideal = iv_ideal["current_a_cm2"].to_numpy()
    volt_real = iv_real["voltage_v"].to_numpy()
    curr_real = iv_real["current_a_cm2"].to_numpy()

    pmax_ideal = float((volt_ideal * curr_ideal).max())
    pmax_real = float((volt_real * curr_real).max())

    area_cm2 = (params.cell_size_mm / 10.0) ** 2
    efficiency_pct = (pmax_real * area_cm2 / (area_cm2 * params.irradiance_w_cm2)) * 100.0

    jsc_active_a_cm2 = _interp_at_zero(volt_real, curr_real)
    jsc_active_ma_cm2 = jsc_active_a_cm2 * 1000.0
    voc_v = _interp_x_at_zero(curr_real, volt_real)

    ff_pct = 0.0
    if jsc_active_a_cm2 > 0.0 and voc_v > 0.0:
        ff_pct = (pmax_real / (voc_v * jsc_active_a_cm2)) * 100.0

    loss_shading_pct = shade * 100.0
    loss_resistive_pct = 0.0
    if pmax_ideal > 0.0:
        loss_resistive_pct = max(0.0, (pmax_ideal - pmax_real) / pmax_ideal * 100.0)

    return {
        "shade": shade,
        "rs_ohm_cm2": rs,
        "efficiency_pct": efficiency_pct,
        "jsc_active_ma_cm2": jsc_active_ma_cm2,
        "voc_v": voc_v,
        "ff_pct": ff_pct,
        "loss_shading_pct": loss_shading_pct,
        "loss_resistive_pct": loss_resistive_pct,
        "iv_ideal": iv_ideal,
        "iv_real": iv_real,
        "pmax_ideal": pmax_ideal,
        "pmax_real": pmax_real,
    }


def run_batch_metalization(
    params: SimulationParams,
    base_v: np.ndarray,
    base_i: np.ndarray,
    fingers_min: int,
    fingers_max: int,
    fingers_step: int,
    finger_width_um: float,
) -> Dict[str, np.ndarray]:
    results = {
        "num_fingers": [],
        "shading_factor": [],
        "rs_ohm_cm2": [],
    }

    for num in range(fingers_min, fingers_max + 1, fingers_step):
        shade = shading_factor(num, finger_width_um, params.cell_size_mm)
        rs = estimate_series_resistance(params, num, finger_width_um)
        results["num_fingers"].append(num)
        results["shading_factor"].append(shade)
        results["rs_ohm_cm2"].append(rs)

    return {key: np.asarray(val) for key, val in results.items()}


def run_batch_metallization(
    params: SimulationParams,
    base_v: np.ndarray,
    base_i: np.ndarray,
    fingers_min: int,
    fingers_max: int,
    fingers_step: int,
    finger_width_um: float,
) -> Dict[str, np.ndarray]:
    """English alias for ``run_batch_metalization``."""
    return run_batch_metalization(
        params=params,
        base_v=base_v,
        base_i=base_i,
        fingers_min=fingers_min,
        fingers_max=fingers_max,
        fingers_step=fingers_step,
        finger_width_um=finger_width_um,
    )
