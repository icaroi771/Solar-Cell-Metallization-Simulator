"""Base simulation parameters.
Run: python -m src.config
"""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class SimulationParams:
    cell_size_mm: float = 210.0
    finger_width_um: float = 30.0
    fingers_min: int = 140
    fingers_max: int = 180
    fingers_step: int = 2
    temperature_k: float = 298.15
    emitter_thickness_um: float = 0.5
    base_thickness_um: float = 180.0
    passivation_thickness_nm: float = 75.0
    emitter_doping_cm3: float = 1.0e19
    base_doping_cm3: float = 1.5e16
    jl_ma_cm2: float = 41.62
    j01_passivated_a_cm2: float = 35.752e-15
    j01_metal_a_cm2: float = 546.23e-15
    j02_passivated_a_cm2: float = 1.0e-9
    j02_metal_a_cm2: float = 1.0e-9
    ideality_factor_1: float = 1.0
    ideality_factor_2: float = 2.0
    contact_resistivity_ohm_cm2: float = 2.0e-3
    metal_resistivity_ohm_cm: float = 3.0e-6
    metal_thickness_um: float = 15.0
    num_busbars: int = 12
    num_busbars_grid: int = 20  # Primary busbars according to CBENS 2022 Table 1.
    width_busbar_mm: float = 0.5  # Width of each busbar (mm).
    irradiance_w_cm2: float = 0.1
    rsheet_ohm_sq: float = 127.28


def get_base_params() -> SimulationParams:
    return SimulationParams()


def _print_summary(params: SimulationParams) -> None:
    print("Base simulation parameters")
    for key, value in asdict(params).items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    _print_summary(get_base_params())
