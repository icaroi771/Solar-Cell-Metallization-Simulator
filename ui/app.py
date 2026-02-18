from __future__ import annotations

from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
import shutil
import sys
import threading
from typing import TYPE_CHECKING

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

base_dir = Path(__file__).resolve().parents[1]
if str(base_dir) not in sys.path:
    sys.path.insert(0, str(base_dir))

try:
    import customtkinter as ctk
except Exception as exc:
    ctk = None
    UI_IMPORT_ERROR = exc
else:
    UI_IMPORT_ERROR = None

if TYPE_CHECKING:
    from src.config import SimulationParams

try:
    from src.config import SimulationParams, get_base_params
    CONFIG_AVAILABLE = True
    CONFIG_ERROR = None
except Exception as exc:
    CONFIG_AVAILABLE = False
    CONFIG_ERROR = exc
    SimulationParams = object  # fallback type for runtime safety
    get_base_params = None

try:
    from src.physics import run_iv_curve, solve_iv_with_series
    IV_AVAILABLE = True
    IV_ERROR = None
except Exception as exc:
    IV_AVAILABLE = False
    IV_ERROR = exc

try:
    from src.metalization import (
        estimate_series_resistance,
        plot_loss_heatmap,
        run_single_simulation,
        shading_factor,
    )
    METAL_AVAILABLE = True
    METAL_ERROR = None
except Exception as exc:
    METAL_AVAILABLE = False
    METAL_ERROR = exc


def _run_console_mode() -> None:
    if not IV_AVAILABLE:
        print("IV curve unavailable. Check installation and imports.")
        print(f"Error: {IV_ERROR}")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = base_dir / "outputs" / f"iv_curve_{timestamp}"
    output_dir.mkdir(parents=True, exist_ok=True)
    run_iv_curve(output_dir=output_dir)
    print(f"Results saved to: {output_dir}")


def _run_desktop_ui() -> None:
    if ctk is None:
        print("UI unavailable. Running console mode.")
        print(f"Error: {UI_IMPORT_ERROR}")
        _run_console_mode()
        return

    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")

    app = ctk.CTk()
    app.title("Solar Cell Metallization Simulator (CBENS 2022)")
    app.geometry("980x860")

    header_frame = ctk.CTkFrame(app)
    header_frame.pack(padx=16, pady=(16, 6), fill="x")
    header_frame.columnconfigure(0, weight=1)

    header = ctk.CTkLabel(
        header_frame,
        text="Solar Cell Metallization Simulator",
        font=("Segoe UI", 18, "bold"),
    )
    header.grid(row=0, column=0, sticky="w", padx=12, pady=12)

    delete_button = ctk.CTkButton(
        header_frame,
        text="Clear",
        width=90,
    )
    delete_button.grid(row=0, column=1, sticky="e", padx=12, pady=12)

    tabview = ctk.CTkTabview(app)
    tabview.pack(padx=16, pady=(8, 12), fill="both", expand=True)

    tab_physics = tabview.add("Cell Physics (Base)")
    tab_grid = tabview.add("Metallization (Grid)")
    tab_single = tabview.add("Single Run Mode")

    status = ctk.CTkTextbox(app, height=100)
    status.pack(padx=16, pady=(0, 12), fill="x")
    status.insert("end", "Ready to execute.\n")

    base_iv = {
        "light": None,
        "dark": None,
        "params": None,
        "vmin": None,
        "vmax": None,
        "points": None,
    }

    if CONFIG_AVAILABLE:
        base_params = get_base_params()
        defaults = asdict(base_params)
    else:
        base_params = None
        defaults = {}

    param_entries = {}
    param_types = {}
    single_param_entries = {}
    single_param_types = {}
    single_kpi_labels = {}
    single_inputs = {}

    def _add_param_entries_to(parent, names, entries, types, column_count=2) -> None:
        if not CONFIG_AVAILABLE:
            warn = ctk.CTkLabel(
                parent,
                text="Configuration unavailable. Check imports.",
            )
            warn.grid(row=0, column=0, sticky="w", padx=8, pady=8)
            return

        if isinstance(names, (list, tuple)):
            ordered_fields = [
                field_info
                for field_info in fields(SimulationParams)
                if field_info.name in names
            ]
        else:
            ordered_fields = [
                field_info
                for field_info in fields(SimulationParams)
                if field_info.name in names
            ]

        for idx, field_info in enumerate(ordered_fields):
            row = idx // column_count
            col = (idx % column_count) * 2
            label = ctk.CTkLabel(parent, text=field_info.name)
            label.grid(row=row, column=col, sticky="w", padx=(8, 4), pady=6)

            entry = ctk.CTkEntry(parent, width=170)
            entry.insert(0, str(defaults[field_info.name]))
            entry.grid(row=row, column=col + 1, sticky="w", padx=(0, 12), pady=6)

            entries[field_info.name] = entry
            types[field_info.name] = field_info.type

    def _add_param_entries(parent, names, column_count=2) -> None:
        _add_param_entries_to(parent, names, param_entries, param_types, column_count)

    def _append_status(message: str) -> None:
        status.insert("end", message + "\n")
        status.see("end")

    def _make_run_output_dir(sim_type: str) -> Path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = base_dir / "outputs" / f"{sim_type}_{timestamp}"
        output_dir.mkdir(parents=True, exist_ok=True)
        return output_dir

    def _parse_params_from(entries, types):
        if not CONFIG_AVAILABLE:
            raise ValueError(f"Configuration unavailable: {CONFIG_ERROR}")
        values = dict(defaults)
        for name, entry in entries.items():
            raw = entry.get().strip()
            if raw == "":
                raw = str(defaults[name])
            expected = types[name]
            try:
                if expected is int:
                    values[name] = int(float(raw))
                else:
                    values[name] = float(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid value for {name}: {raw}") from exc
        return SimulationParams(**values)

    def _parse_params():
        return _parse_params_from(param_entries, param_types)

    def _parse_iv_settings() -> tuple[float, float, int]:
        try:
            v_min = float(vmin_entry.get().strip())
            v_max = float(vmax_entry.get().strip())
            points = int(float(points_entry.get().strip()))
        except ValueError as exc:
            raise ValueError("Invalid IV curve parameters.") from exc
        return v_min, v_max, points

    def _parse_busbars() -> int:
        try:
            return max(1, int(float(busbar_entry.get().strip())))
        except ValueError as exc:
            raise ValueError("Invalid busbar count.") from exc

    def _run_iv() -> None:
        if not IV_AVAILABLE:
            _append_status("IV curve unavailable. Check installation and imports.")
            _append_status(f"Error: {IV_ERROR}")
            return

        try:
            params = _parse_params()
            v_min, v_max, points = _parse_iv_settings()
        except ValueError as exc:
            _append_status(str(exc))
            return

        output_dir = _make_run_output_dir("iv_curve")
        _append_status("Running simulation...")
        dark_df, light_df = run_iv_curve(
            params=params,
            v_min=v_min,
            v_max=v_max,
            points=points,
            output_dir=output_dir,
        )
        base_iv.update(
            {
                "light": light_df,
                "dark": dark_df,
                "params": params,
                "vmin": v_min,
                "vmax": v_max,
                "points": points,
            }
        )
        power = light_df["voltage_v"] * light_df["current_a_cm2"]
        pmax_density = float(power.max())
        area_cm2 = (params.cell_size_mm / 10.0) ** 2
        pmax_total = pmax_density * area_cm2
        efficiency = (pmax_total / (area_cm2 * params.irradiance_w_cm2)) * 100.0
        
        # Generate IV curve figure
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib.figure import Figure
        
        fig_iv = Figure(figsize=(7.5, 5.0))
        ax = fig_iv.add_subplot(111)
        ax.plot(dark_df["voltage_v"], dark_df["current_a_cm2"], label="Dark", linewidth=2)
        ax.plot(light_df["voltage_v"], light_df["current_a_cm2"], label="Illuminated", linewidth=2)
        ax.axhline(0, color='gray', linewidth=0.8)
        ax.axvline(0, color='gray', linewidth=0.8)
        ax.set_xlabel("Voltage (V)")
        ax.set_ylabel("Current Density (A/cm²)")
        ax.legend()
        ax.grid(True, alpha=0.2)
        ax.set_title("Intrinsic Cell IV Curves")
        fig_iv.tight_layout()
        
        iv_plot_path = output_dir / "iv_curves.png"
        fig_iv.savefig(iv_plot_path, dpi=160)
        
        gallery_figures = [(fig_iv, "IV Curves (Dark + Light)", iv_plot_path)]
        
        def _finish_physics():
            _append_status(f"Pseudo-efficiency: {efficiency:.2f}%")
            _append_status(f"Results saved to: {output_dir}")
            
            # Clear previous gallery
            for widget in physics_gallery_frame.winfo_children():
                widget.destroy()
            
            # Populate gallery
            for fig, title, save_path in gallery_figures:
                thumb_ctk, pil_img_full = _fig_to_ctk_image(fig, size=(120, 80))
                
                if thumb_ctk and pil_img_full:
                    btn_thumb = ctk.CTkButton(
                        physics_gallery_frame,
                        image=thumb_ctk,
                        text=title,
                        compound="left",
                        fg_color="#2b2b2b",
                        border_width=2,
                        border_color="#3b8ed0",
                        hover_color="#36719f",
                        anchor="w",
                        height=80,
                        font=("Segoe UI", 11),
                        command=lambda img=pil_img_full, t=title: _open_image_viewer(img, t)
                    )
                    btn_thumb.pack(fill="x", padx=8, pady=4)
                    btn_thumb._thumb_image = thumb_ctk
                
                import matplotlib.pyplot as plt
                plt.close(fig)
            
            physics_gallery_frame.update_idletasks()
            app.update()
        
        app.after(0, _finish_physics)

    def _run_iv_async() -> None:
        thread = threading.Thread(target=_run_iv, daemon=True)
        thread.start()

    def _run_batch() -> None:
        if not IV_AVAILABLE:
            _append_status("Metallization unavailable. Check physics imports.")
            _append_status(f"Error: {IV_ERROR}")
            return

        if not METAL_AVAILABLE:
            _append_status("Metallization unavailable. Check grid imports.")
            _append_status(f"Error: {METAL_ERROR}")
            return

        if base_iv["light"] is None or base_iv["params"] is None:
            _append_status("First calculate the base cell in the Physics tab.")
            return

        try:
            params = _parse_params()
            num_busbars = _parse_busbars()
        except ValueError as exc:
            _append_status(str(exc))
            return

        fingers_min = int(params.fingers_min)
        fingers_max = int(params.fingers_max)
        fingers_step = int(params.fingers_step)
        finger_width = float(params.finger_width_um)

        output_dir = _make_run_output_dir("batch")

        results = []
        best = {"eff": -1.0, "num": None}

        for num in range(fingers_min, fingers_max + 1, fingers_step):
            shade = shading_factor(
                num,
                finger_width,
                params.cell_size_mm,
                params.num_busbars_grid,
                params.width_busbar_mm,
            )
            rs = estimate_series_resistance(params, num, finger_width, num_busbars, shade)

            iv_df = solve_iv_with_series(
                params,
                v_min=base_iv["vmin"],
                v_max=base_iv["vmax"],
                points=base_iv["points"],
                rs_ohm_cm2=rs,
                shading_factor=shade,
                illumination=True,
            )
            power = iv_df["voltage_v"] * iv_df["current_a_cm2"]
            pmax_density = float(power.max())
            area_cm2 = (params.cell_size_mm / 10.0) ** 2
            pmax_total = pmax_density * area_cm2
            efficiency = (pmax_total / (area_cm2 * params.irradiance_w_cm2)) * 100.0

            results.append(
                {
                    "num_fingers": num,
                    "shading_factor": shade,
                    "rs_ohm_cm2": rs,
                    "efficiency_pct": efficiency,
                }
            )

            if efficiency > best["eff"]:
                best = {"eff": efficiency, "num": num}

        results_path = output_dir / "batch_results.csv"
        import pandas as pd

        df_results = pd.DataFrame(results)
        df_results.to_csv(results_path, index=False)

        import matplotlib
        matplotlib.use('Agg')  # Non-interactive backend for threading
        from matplotlib.figure import Figure
        import matplotlib.pyplot as plt

        # Figure 1: Efficiency vs Fingers
        plot_path = output_dir / "efficiency_vs_fingers.png"
        fig_eff = Figure(figsize=(7.5, 5.0))
        ax_eff = fig_eff.add_subplot(111)
        ax_eff.plot(df_results["num_fingers"], df_results["efficiency_pct"], marker="o", linewidth=2, color="#1f77b4")
        ax_eff.set_xlabel("Number of Fingers")
        ax_eff.set_ylabel("Efficiency (%)")
        ax_eff.set_title("Grid Optimization Results")
        ax_eff.grid(True, alpha=0.2)
        fig_eff.tight_layout()
        fig_eff.savefig(plot_path, dpi=160)

        # Figure 2: Heatmap
        heatmap_path = None
        if best["num"] is not None:
            heatmap_path = plot_loss_heatmap(
                best["num"],
                num_busbars,
                params,
                output_dir,
            )
        
        gallery_figures = [(fig_eff, "Efficiency vs Fingers", plot_path)]
        
        # Load heatmap PNG as PIL image if it exists
        if heatmap_path and heatmap_path.exists():
            try:
                if PIL_AVAILABLE:
                    heatmap_pil = Image.open(heatmap_path)
                    # Create a dummy placeholder for the figure (we'll use PIL directly)
                    gallery_figures.append((None, "Loss Heatmap (Spatial)", heatmap_path, heatmap_pil))
            except Exception as exc:
                _append_status(f"Could not load heatmap: {exc}")
        
        def _finish_batch():
            _append_status(f"Batch saved to: {results_path}")
            _append_status(f"Graph saved to: {plot_path}")
            if heatmap_path:
                _append_status(f"Heatmap saved to: {heatmap_path}")
            _append_status(f"Best efficiency: {best['eff']:.2f}% with {best['num']} fingers")
            
            # Clear previous gallery
            for widget in grid_gallery_frame.winfo_children():
                widget.destroy()
            
            # Populate gallery
            for item in gallery_figures:
                if len(item) == 3:
                    # Normal matplotlib figure
                    fig, title, save_path = item
                    thumb_ctk, pil_img_full = _fig_to_ctk_image(fig, size=(120, 80))
                else:
                    # PIL image directly (heatmap)
                    _, title, save_path, pil_img_full = item
                    # Create thumbnail from PIL image
                    thumb_ctk = ctk.CTkImage(light_image=pil_img_full, dark_image=pil_img_full, size=(120, 80))
                
                if thumb_ctk and pil_img_full:
                    btn_thumb = ctk.CTkButton(
                        grid_gallery_frame,
                        image=thumb_ctk,
                        text=title,
                        compound="left",
                        fg_color="#2b2b2b",
                        border_width=2,
                        border_color="#3b8ed0",
                        hover_color="#36719f",
                        anchor="w",
                        height=80,
                        font=("Segoe UI", 11),
                        command=lambda img=pil_img_full, t=title: _open_image_viewer(img, t)
                    )
                    btn_thumb.pack(fill="x", padx=8, pady=4)
                    btn_thumb._thumb_image = thumb_ctk
                
                # Only close matplotlib figures, not PIL images
                if len(item) == 3 and item[0] is not None:
                    plt.close(item[0])
            
            grid_gallery_frame.update_idletasks()
            app.update()
        
        app.after(0, _finish_batch)

    def _run_batch_async() -> None:
        thread = threading.Thread(target=_run_batch, daemon=True)
        thread.start()

    def _parse_single_inputs() -> tuple[int, int, float]:
        try:
            num_fingers = int(float(single_inputs["num_fingers"].get().strip()))
            num_busbars = int(float(single_inputs["num_busbars"].get().strip()))
            finger_width = float(single_inputs["finger_width_um"].get().strip())
        except (KeyError, ValueError) as exc:
            raise ValueError("Invalid single run inputs.") from exc
        return max(1, num_fingers), max(1, num_busbars), max(0.0, finger_width)

    def _parse_single_iv_settings() -> tuple[float, float, int]:
        try:
            v_min = float(single_inputs["vmin"].get().strip())
            v_max = float(single_inputs["vmax"].get().strip())
            points = int(float(single_inputs["points"].get().strip()))
        except (KeyError, ValueError) as exc:
            raise ValueError("Invalid single run IV settings.") from exc
        return v_min, v_max, points

    def _update_single_dashboard(result: dict[str, object]) -> None:
        single_kpi_labels["efficiency"].configure(
            text=f"{result['efficiency_pct']:.3f}"
        )
        single_kpi_labels["rs"].configure(text=f"{result['rs_ohm_cm2']:.4f}")
        single_kpi_labels["jsc"].configure(text=f"{result['jsc_active_ma_cm2']:.3f}")
        single_kpi_labels["ff"].configure(text=f"{result['ff_pct']:.2f}")
        single_kpi_labels["losses"].configure(
            text=(
                f"Shading {result['loss_shading_pct']:.2f}% | "
                f"Resistive {result['loss_resistive_pct']:.2f}%"
            )
        )

    def _activate_popup(popup, modal: bool = False) -> None:
        popup.transient(app)
        popup.lift()
        popup.attributes("-topmost", True)
        popup.after(200, lambda: popup.attributes("-topmost", False))
        popup.focus_force()
        if modal:
            popup.grab_set()

    def _fig_to_ctk_image(fig, size=(300, 200)):
        """Convert Matplotlib Figure to CTkImage for thumbnails."""
        if not PIL_AVAILABLE:
            _append_status("Gallery: PIL not available")
            return None, None
        
        try:
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            
            canvas = FigureCanvasAgg(fig)
            canvas.draw()
            
            # Extract RGBA buffer and convert to PIL Image
            rgba_buffer = canvas.buffer_rgba()
            width, height = canvas.get_width_height()
            pil_image = Image.frombuffer("RGBA", (width, height), rgba_buffer, "raw", "RGBA", 0, 1)
            
            # Create thumbnail and full-size CTkImage
            ctk_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=size)
            return ctk_image, pil_image
        except Exception as exc:
            _append_status(f"Gallery conversion error: {exc}")
            return None, None
    
    def _open_image_viewer(pil_image, title="Image Viewer"):
        """Open a popup window with a larger version of the image."""
        viewer = ctk.CTkToplevel(app)
        viewer.title(title)
        viewer.geometry("920x720")
        _activate_popup(viewer, modal=False)
        
        try:
            # Create larger image for viewer
            img_large = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(850, 650))
            
            lbl_img = ctk.CTkLabel(viewer, text="", image=img_large)
            lbl_img.pack(expand=True, fill="both", padx=20, pady=20)
            
            # Keep reference to prevent garbage collection
            viewer._image_ref = img_large
        except Exception as exc:
            error_lbl = ctk.CTkLabel(viewer, text=f"Error displaying image: {exc}")
            error_lbl.pack(padx=20, pady=20)
        
        close_btn = ctk.CTkButton(viewer, text="Close", command=viewer.destroy)
        close_btn.pack(padx=12, pady=(0, 12))
    
    def _show_single_plot(result: dict[str, object], plot_path: Path) -> None:
        popup = ctk.CTkToplevel(app)
        popup.title("Single Run IV Curve")
        popup.geometry("820x620")
        _activate_popup(popup, modal=False)

        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

            figure = Figure(figsize=(7.5, 5.0), dpi=100)
            axis = figure.add_subplot(111)
            axis.plot(
                result["iv_ideal"]["voltage_v"],
                result["iv_ideal"]["current_a_cm2"],
                label="Ideal (no losses)",
                color="#1f77b4",
                linewidth=2.0,
            )
            axis.plot(
                result["iv_real"]["voltage_v"],
                result["iv_real"]["current_a_cm2"],
                label="Real (Rs + shading)",
                color="#d62728",
                linewidth=2.0,
            )
            axis.axhline(0.0, color="#333333", linewidth=0.8)
            axis.axvline(0.0, color="#333333", linewidth=0.8)
            axis.set_xlabel("Voltage (V)")
            axis.set_ylabel("Current density (A/cm2)")
            axis.grid(True, alpha=0.2)
            axis.legend(loc="best")
            figure.tight_layout()

            canvas = FigureCanvasTkAgg(figure, master=popup)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True, padx=12, pady=12)

            popup._iv_canvas = canvas
        except Exception as exc:
            label = ctk.CTkLabel(
                popup,
                text=(
                    "Plot saved to:\n"
                    f"{plot_path}\n\n"
                    f"Preview unavailable: {exc}"
                ),
            )
            label.pack(padx=12, pady=12)

        close_button = ctk.CTkButton(popup, text="Close", command=popup.destroy)
        close_button.pack(padx=12, pady=(0, 12))

    def _run_single() -> None:
        if not IV_AVAILABLE:
            _append_status("Single run unavailable. Check physics imports.")
            _append_status(f"Error: {IV_ERROR}")
            return

        if not METAL_AVAILABLE:
            _append_status("Single run unavailable. Check grid imports.")
            _append_status(f"Error: {METAL_ERROR}")
            return

        try:
            params = _parse_params_from(single_param_entries, single_param_types)
            num_fingers, num_busbars, finger_width = _parse_single_inputs()
            v_min, v_max, points = _parse_single_iv_settings()
        except ValueError as exc:
            _append_status(str(exc))
            return

        output_dir = _make_run_output_dir("single_run")

        result = run_single_simulation(
            params,
            num_fingers,
            finger_width,
            num_busbars,
            v_min,
            v_max,
            points,
        )

        # Generate all plots
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.figure import Figure
        
        # Plot 1: IV Curves
        plot_path = output_dir / "single_run_iv.png"
        fig_iv = Figure(figsize=(7.5, 5.0))
        ax_iv = fig_iv.add_subplot(111)
        ax_iv.plot(
            result["iv_ideal"]["voltage_v"],
            result["iv_ideal"]["current_a_cm2"],
            label="Ideal (no losses)",
            color="#1f77b4",
            linewidth=2.0,
        )
        ax_iv.plot(
            result["iv_real"]["voltage_v"],
            result["iv_real"]["current_a_cm2"],
            label="Real (Rs + shading)",
            color="#d62728",
            linewidth=2.0,
        )
        ax_iv.axhline(0.0, color="#333333", linewidth=0.8)
        ax_iv.axvline(0.0, color="#333333", linewidth=0.8)
        ax_iv.set_xlabel("Voltage (V)")
        ax_iv.set_ylabel("Current density (A/cm²)")
        ax_iv.legend()
        ax_iv.grid(True, alpha=0.2)
        fig_iv.tight_layout()
        fig_iv.savefig(plot_path, dpi=160)
        
        # Plot 2: Loss Heatmap
        heatmap_path = output_dir / "single_run_losses.png"
        fig_heat = Figure(figsize=(6.0, 5.0))
        ax_heat = fig_heat.add_subplot(111)
        loss_data = [
            [result["loss_shading_pct"], 0],
            [0, result["loss_resistive_pct"]]
        ]
        im = ax_heat.imshow(loss_data, cmap="YlOrRd", aspect="auto")
        ax_heat.set_xticks([0, 1])
        ax_heat.set_yticks([0, 1])
        ax_heat.set_xticklabels(["Shading", "Resistive"])
        ax_heat.set_yticklabels(["Optical", "Electrical"])
        ax_heat.set_title("Loss Breakdown")
        # Add text annotations
        for i in range(2):
            for j in range(2):
                text = ax_heat.text(j, i, f"{loss_data[i][j]:.2f}%",
                                   ha="center", va="center", color="black", fontsize=12)
        fig_heat.colorbar(im, ax=ax_heat, label="Loss (%)")
        fig_heat.tight_layout()
        fig_heat.savefig(heatmap_path, dpi=160)
        
        # Plot 3: Grid Layout
        layout_path = output_dir / "single_run_layout.png"
        fig_layout = Figure(figsize=(6.0, 6.0))
        ax_layout = fig_layout.add_subplot(111)
        cell_size = params.cell_size_mm
        busbar_width = 1.5  # mm, typical
        finger_width_mm = finger_width / 1000.0
        
        # Draw cell boundary
        ax_layout.add_patch(plt.Rectangle((0, 0), cell_size, cell_size, 
                                         fill=False, edgecolor="black", linewidth=2))
        
        # Draw busbars
        busbar_spacing = cell_size / (num_busbars + 1)
        for i in range(num_busbars):
            x_pos = (i + 1) * busbar_spacing
            ax_layout.add_patch(plt.Rectangle((x_pos - busbar_width/2, 0), 
                                             busbar_width, cell_size,
                                             fill=True, facecolor="#404040", 
                                             edgecolor="none", alpha=0.7))
        
        # Draw fingers (sample, not all to avoid clutter)
        finger_spacing = cell_size / (num_fingers + 1)
        sample_fingers = min(num_fingers, 40)  # Show max 40 fingers
        step = max(1, num_fingers // sample_fingers)
        for i in range(0, num_fingers, step):
            y_pos = (i + 1) * finger_spacing
            ax_layout.plot([0, cell_size], [y_pos, y_pos], 
                          color="#808080", linewidth=0.8, alpha=0.6)
        
        ax_layout.set_xlim(0, cell_size)
        ax_layout.set_ylim(0, cell_size)
        ax_layout.set_xlabel("Width (mm)")
        ax_layout.set_ylabel("Height (mm)")
        ax_layout.set_title(f"Grid Layout: {num_fingers} fingers, {num_busbars} busbars")
        ax_layout.set_aspect("equal")
        ax_layout.grid(True, alpha=0.2)
        fig_layout.tight_layout()
        fig_layout.savefig(layout_path, dpi=160)
        
        # Store figures for gallery
        gallery_figures = [
            (fig_iv, "IV Curves", plot_path),
            (fig_heat, "Loss Heatmap", heatmap_path),
            (fig_layout, "Grid Layout", layout_path),
        ]

        import pandas as pd

        iv_ideal_path = output_dir / "single_run_ideal_iv.csv"
        iv_real_path = output_dir / "single_run_real_iv.csv"
        summary_path = output_dir / "single_run_summary.csv"

        result["iv_ideal"].to_csv(iv_ideal_path, index=False)
        result["iv_real"].to_csv(iv_real_path, index=False)

        summary_df = pd.DataFrame(
            [
                {
                    "num_fingers": num_fingers,
                    "num_busbars": num_busbars,
                    "finger_width_um": finger_width,
                    "v_min": v_min,
                    "v_max": v_max,
                    "points": points,
                    "efficiency_pct": result["efficiency_pct"],
                    "rs_ohm_cm2": result["rs_ohm_cm2"],
                    "jsc_active_ma_cm2": result["jsc_active_ma_cm2"],
                    "ff_pct": result["ff_pct"],
                    "loss_shading_pct": result["loss_shading_pct"],
                    "loss_resistive_pct": result["loss_resistive_pct"],
                    "voc_v": result["voc_v"],
                }
            ]
        )
        summary_df.to_csv(summary_path, index=False)

        def _finish_single() -> None:
            _update_single_dashboard(result)
            _append_status(
                "Single run completed: "
                f"eff={result['efficiency_pct']:.3f}% | "
                f"rs={result['rs_ohm_cm2']:.4f}"
            )
            _append_status(f"Single run IV plot saved to: {plot_path}")
            _append_status(f"Single run ideal IV CSV: {iv_ideal_path}")
            _append_status(f"Single run real IV CSV: {iv_real_path}")
            _append_status(f"Single run summary CSV: {summary_path}")
            
            # Clear previous gallery
            for widget in gallery_frame.winfo_children():
                widget.destroy()
            
            _append_status(f"Populating gallery with {len(gallery_figures)} figures...")
            _append_status(f"Gallery container size: {gallery_container.winfo_width()}x{gallery_container.winfo_height()}")
            _append_status(f"Gallery frame size: {gallery_frame.winfo_width()}x{gallery_frame.winfo_height()}")
            
            # Populate gallery with thumbnails
            buttons_created = 0
            for idx, (fig, title, save_path) in enumerate(gallery_figures, 1):
                _append_status(f"Processing figure {idx}/{len(gallery_figures)}: {title}")
                thumb_ctk, pil_img_full = _fig_to_ctk_image(fig, size=(120, 80))
                
                if thumb_ctk and pil_img_full:
                    btn_thumb = ctk.CTkButton(
                        gallery_frame,
                        image=thumb_ctk,
                        text=title,
                        compound="left",
                        fg_color="#2b2b2b",
                        border_width=2,
                        border_color="#3b8ed0",
                        hover_color="#36719f",
                        anchor="w",
                        height=80,
                        font=("Segoe UI", 11),
                        command=lambda img=pil_img_full, t=title: _open_image_viewer(img, t)
                    )
                    btn_thumb.pack(fill="x", padx=8, pady=4)
                    # Keep reference to prevent garbage collection
                    btn_thumb._thumb_image = thumb_ctk
                    buttons_created += 1
                    _append_status(f"✓ Button created for: {title}")
                else:
                    _append_status(f"✗ Failed to convert: {title}")
                
                # Close figure to free memory
                import matplotlib.pyplot as plt
                plt.close(fig)
            
            _append_status(f"Gallery: {buttons_created}/{len(gallery_figures)} buttons created")
            
            # Force gallery frame to update and redraw
            gallery_frame.update_idletasks()
            app.update()
            
            if buttons_created == 0:
                _append_status("Warning: No gallery buttons created. Check PIL installation.")
                fallback_label = ctk.CTkLabel(
                    gallery_frame,
                    text="Gallery unavailable. Images saved to output folder.",
                    text_color="#ff6b6b"
                )
                fallback_label.pack(padx=12, pady=12)
            else:
                _append_status("Gallery frame updated and ready.")

        app.after(0, _finish_single)

    def _run_single_async() -> None:
        thread = threading.Thread(target=_run_single, daemon=True)
        thread.start()

    # Tab 1: Physics
    tab1_header = ctk.CTkLabel(tab_physics, text="Base Cell Parameters")
    tab1_header.pack(padx=16, pady=(12, 0), anchor="w")

    physics_body = ctk.CTkFrame(tab_physics)
    physics_body.pack(padx=16, pady=(8, 12), fill="both", expand=True)
    physics_body.columnconfigure(0, weight=1)
    physics_body.columnconfigure(1, weight=1)

    physics_left = ctk.CTkScrollableFrame(physics_body, height=220)
    physics_left.grid(row=0, column=0, padx=(0, 8), pady=4, sticky="nsew")
    physics_right = ctk.CTkScrollableFrame(physics_body, height=220)
    physics_right.grid(row=0, column=1, padx=(8, 0), pady=4, sticky="nsew")

    physics_geom_group = ctk.CTkFrame(physics_left)
    physics_geom_group.pack(fill="x", padx=8, pady=(8, 4))
    physics_geom_title = ctk.CTkLabel(physics_geom_group, text="Wafer Geometry")
    physics_geom_title.pack(anchor="w", padx=4, pady=(4, 2))
    physics_geom_fields = ctk.CTkFrame(physics_geom_group)
    physics_geom_fields.pack(fill="x", padx=4, pady=(0, 6))
    physics_geometry_fields = [
        "emitter_thickness_um",
        "base_thickness_um",
        "passivation_thickness_nm",
    ]
    _add_param_entries_to(
        physics_geom_fields,
        physics_geometry_fields,
        param_entries,
        param_types,
        column_count=1,
    )

    physics_doping_group = ctk.CTkFrame(physics_left)
    physics_doping_group.pack(fill="x", padx=8, pady=(8, 4))
    physics_doping_title = ctk.CTkLabel(physics_doping_group, text="Doping & Temperature")
    physics_doping_title.pack(anchor="w", padx=4, pady=(4, 2))
    physics_doping_fields_frame = ctk.CTkFrame(physics_doping_group)
    physics_doping_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    physics_doping_fields = [
        "temperature_k",
        "emitter_doping_cm3",
        "base_doping_cm3",
    ]
    _add_param_entries_to(
        physics_doping_fields_frame,
        physics_doping_fields,
        param_entries,
        param_types,
        column_count=1,
    )

    physics_diode_group = ctk.CTkFrame(physics_right)
    physics_diode_group.pack(fill="x", padx=8, pady=(8, 4))
    physics_diode_title = ctk.CTkLabel(physics_diode_group, text="Diode Parameters")
    physics_diode_title.pack(anchor="w", padx=4, pady=(4, 2))
    physics_diode_fields_frame = ctk.CTkFrame(physics_diode_group)
    physics_diode_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    physics_diode_fields = [
        "jl_ma_cm2",
        "j01_passivated_a_cm2",
        "j02_passivated_a_cm2",
        "j01_metal_a_cm2",
        "j02_metal_a_cm2",
        "ideality_factor_1",
        "ideality_factor_2",
    ]
    _add_param_entries_to(
        physics_diode_fields_frame,
        physics_diode_fields,
        param_entries,
        param_types,
        column_count=1,
    )

    iv_frame = ctk.CTkFrame(tab_physics)
    iv_frame.pack(padx=16, pady=(0, 12), fill="x")

    vmin_label = ctk.CTkLabel(iv_frame, text="Vmin (V)")
    vmin_label.pack(side="left", padx=(12, 6), pady=12)
    vmin_entry = ctk.CTkEntry(iv_frame, width=120)
    vmin_entry.insert(0, "-0.2")
    vmin_entry.pack(side="left", padx=(0, 12), pady=12)

    vmax_label = ctk.CTkLabel(iv_frame, text="Vmax (V)")
    vmax_label.pack(side="left", padx=(0, 6), pady=12)
    vmax_entry = ctk.CTkEntry(iv_frame, width=120)
    vmax_entry.insert(0, "0.8")
    vmax_entry.pack(side="left", padx=(0, 12), pady=12)

    points_label = ctk.CTkLabel(iv_frame, text="Points")
    points_label.pack(side="left", padx=(0, 6), pady=12)
    points_entry = ctk.CTkEntry(iv_frame, width=120)
    points_entry.insert(0, "401")
    points_entry.pack(side="left", padx=(0, 12), pady=12)

    tab1_controls = ctk.CTkFrame(tab_physics)
    tab1_controls.pack(padx=16, pady=(0, 8), fill="x")

    run_button = ctk.CTkButton(tab1_controls, text="Calculate Intrinsic Cell", command=_run_iv_async)
    run_button.pack(side="left", padx=12, pady=12)

    if not IV_AVAILABLE:
        warn = ctk.CTkLabel(tab1_controls, text="IV curve unavailable. Check imports.")
        warn.pack(side="left", padx=12)
    
    # Gallery for Physics tab
    physics_gallery_header = ctk.CTkLabel(tab_physics, text="Result Previews", font=("Segoe UI", 12, "bold"))
    physics_gallery_header.pack(padx=16, pady=(4, 2), anchor="w")
    
    physics_gallery_container = ctk.CTkFrame(tab_physics, fg_color="#1a1a1a", height=180)
    physics_gallery_container.pack(padx=16, pady=(0, 8), fill="both", expand=True)
    
    physics_gallery_frame = ctk.CTkScrollableFrame(physics_gallery_container, fg_color="transparent")
    physics_gallery_frame.pack(fill="both", expand=True, padx=8, pady=8)

    # Tab 2: Metallization
    tab2_header = ctk.CTkLabel(tab_grid, text="Metallization Grid Parameters")
    tab2_header.pack(padx=16, pady=(12, 0), anchor="w")

    grid_body = ctk.CTkFrame(tab_grid)
    grid_body.pack(padx=16, pady=(8, 12), fill="both", expand=True)
    grid_body.columnconfigure(0, weight=1)
    grid_body.columnconfigure(1, weight=1)

    grid_left = ctk.CTkScrollableFrame(grid_body, height=220)
    grid_left.grid(row=0, column=0, padx=(0, 8), pady=4, sticky="nsew")
    grid_right = ctk.CTkScrollableFrame(grid_body, height=220)
    grid_right.grid(row=0, column=1, padx=(8, 0), pady=4, sticky="nsew")

    grid_geometry_group = ctk.CTkFrame(grid_left)
    grid_geometry_group.pack(fill="x", padx=8, pady=(8, 4))
    grid_geometry_title = ctk.CTkLabel(grid_geometry_group, text="Grid Geometry & Sweep")
    grid_geometry_title.pack(anchor="w", padx=4, pady=(4, 2))
    grid_geometry_fields_frame = ctk.CTkFrame(grid_geometry_group)
    grid_geometry_fields_frame.pack(fill="x", padx=4, pady=(0, 6))

    grid_geometry_fields = [
        "cell_size_mm",
        "finger_width_um",
        "fingers_min",
        "fingers_max",
        "fingers_step",
    ]
    _add_param_entries(grid_geometry_fields_frame, grid_geometry_fields, column_count=1)

    grid_busbar_group = ctk.CTkFrame(grid_left)
    grid_busbar_group.pack(fill="x", padx=8, pady=(8, 4))
    grid_busbar_title = ctk.CTkLabel(grid_busbar_group, text="Collection Bars")
    grid_busbar_title.pack(anchor="w", padx=4, pady=(4, 2))
    busbar_row = ctk.CTkFrame(grid_busbar_group)
    busbar_row.pack(fill="x", padx=8, pady=(0, 8))

    busbar_label = ctk.CTkLabel(busbar_row, text="Number of Busbars")
    busbar_label.pack(side="left", padx=(4, 8), pady=8)
    busbar_entry = ctk.CTkEntry(busbar_row, width=120)
    busbar_entry.insert(0, str(defaults.get("num_busbars", 12)))
    busbar_entry.pack(side="left", pady=8)

    grid_material_group = ctk.CTkFrame(grid_right)
    grid_material_group.pack(fill="x", padx=8, pady=(8, 4))
    grid_material_title = ctk.CTkLabel(grid_material_group, text="Material & Electrical")
    grid_material_title.pack(anchor="w", padx=4, pady=(4, 2))
    grid_material_fields_frame = ctk.CTkFrame(grid_material_group)
    grid_material_fields_frame.pack(fill="x", padx=4, pady=(0, 6))

    grid_material_fields = [
        "metal_resistivity_ohm_cm",
        "metal_thickness_um",
        "contact_resistivity_ohm_cm2",
        "rsheet_ohm_sq",
        "irradiance_w_cm2",
    ]
    _add_param_entries(grid_material_fields_frame, grid_material_fields, column_count=1)

    tab2_controls = ctk.CTkFrame(tab_grid)
    tab2_controls.pack(padx=16, pady=(0, 8), fill="x")

    batch_button = ctk.CTkButton(
        tab2_controls,
        text="Run Optimization Batch",
        command=_run_batch_async,
    )
    batch_button.pack(side="left", padx=12, pady=12)

    if not METAL_AVAILABLE:
        warn_grid = ctk.CTkLabel(tab2_controls, text="Metallization grid unavailable. Check imports.")
        warn_grid.pack(side="left", padx=12)
    
    # Gallery for Grid tab
    grid_gallery_header = ctk.CTkLabel(tab_grid, text="Result Previews", font=("Segoe UI", 12, "bold"))
    grid_gallery_header.pack(padx=16, pady=(4, 2), anchor="w")
    
    grid_gallery_container = ctk.CTkFrame(tab_grid, fg_color="#1a1a1a", height=180)
    grid_gallery_container.pack(padx=16, pady=(0, 8), fill="both", expand=True)
    
    grid_gallery_frame = ctk.CTkScrollableFrame(grid_gallery_container, fg_color="transparent")
    grid_gallery_frame.pack(fill="both", expand=True, padx=8, pady=8)

    # Tab 3: Single Run
    tab3_header = ctk.CTkLabel(tab_single, text="Single Run Inputs")
    tab3_header.pack(padx=16, pady=(12, 0), anchor="w")

    single_body = ctk.CTkFrame(tab_single)
    single_body.pack(padx=16, pady=(8, 4), fill="both", expand=False)
    single_body.columnconfigure(0, weight=1)
    single_body.columnconfigure(1, weight=1)

    single_left = ctk.CTkScrollableFrame(single_body, height=120)
    single_left.grid(row=0, column=0, padx=(0, 8), pady=4, sticky="nsew")

    single_right = ctk.CTkScrollableFrame(single_body, height=120)
    single_right.grid(row=0, column=1, padx=(8, 0), pady=4, sticky="nsew")

    single_phys_group = ctk.CTkFrame(single_left)
    single_phys_group.pack(fill="x", padx=8, pady=(8, 4))
    single_phys_title = ctk.CTkLabel(single_phys_group, text="Wafer Physics")
    single_phys_title.pack(anchor="w", padx=4, pady=(4, 2))
    single_phys_fields_frame = ctk.CTkFrame(single_phys_group)
    single_phys_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    single_physics_geometry = [
        "emitter_thickness_um",
        "base_thickness_um",
        "passivation_thickness_nm",
    ]
    _add_param_entries_to(
        single_phys_fields_frame,
        single_physics_geometry,
        single_param_entries,
        single_param_types,
        column_count=1,
    )

    single_doping_group = ctk.CTkFrame(single_left)
    single_doping_group.pack(fill="x", padx=8, pady=(8, 4))
    single_doping_title = ctk.CTkLabel(single_doping_group, text="Doping & Temperature")
    single_doping_title.pack(anchor="w", padx=4, pady=(4, 2))
    single_doping_fields_frame = ctk.CTkFrame(single_doping_group)
    single_doping_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    single_physics_doping = [
        "temperature_k",
        "emitter_doping_cm3",
        "base_doping_cm3",
    ]
    _add_param_entries_to(
        single_doping_fields_frame,
        single_physics_doping,
        single_param_entries,
        single_param_types,
        column_count=1,
    )

    single_diode_group = ctk.CTkFrame(single_left)
    single_diode_group.pack(fill="x", padx=8, pady=(8, 4))
    single_diode_title = ctk.CTkLabel(single_diode_group, text="Diode Parameters")
    single_diode_title.pack(anchor="w", padx=4, pady=(4, 2))
    single_diode_fields_frame = ctk.CTkFrame(single_diode_group)
    single_diode_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    single_physics_diode = [
        "jl_ma_cm2",
        "j01_passivated_a_cm2",
        "j02_passivated_a_cm2",
        "j01_metal_a_cm2",
        "j02_metal_a_cm2",
        "ideality_factor_1",
        "ideality_factor_2",
        "rsheet_ohm_sq",
    ]
    _add_param_entries_to(
        single_diode_fields_frame,
        single_physics_diode,
        single_param_entries,
        single_param_types,
        column_count=1,
    )

    single_grid_group = ctk.CTkFrame(single_right)
    single_grid_group.pack(fill="x", padx=8, pady=(8, 4))
    single_grid_title = ctk.CTkLabel(single_grid_group, text="Metallization Grid")
    single_grid_title.pack(anchor="w", padx=4, pady=(4, 2))
    single_grid_fields_frame = ctk.CTkFrame(single_grid_group)
    single_grid_fields_frame.pack(fill="x", padx=4, pady=(0, 6))
    single_grid_fields = [
        "cell_size_mm",
        "metal_resistivity_ohm_cm",
        "metal_thickness_um",
        "contact_resistivity_ohm_cm2",
        "irradiance_w_cm2",
    ]
    _add_param_entries_to(
        single_grid_fields_frame,
        single_grid_fields,
        single_param_entries,
        single_param_types,
        column_count=1,
    )

    single_grid_extra = ctk.CTkFrame(single_right)
    single_grid_extra.pack(fill="x", padx=8, pady=(8, 4))
    single_extra_title = ctk.CTkLabel(single_grid_extra, text="Grid Geometry")
    single_extra_title.pack(anchor="w", padx=4, pady=(4, 2))

    single_fingers_row = ctk.CTkFrame(single_grid_extra)
    single_fingers_row.pack(fill="x", padx=8, pady=6)
    single_fingers_label = ctk.CTkLabel(single_fingers_row, text="Number of Fingers")
    single_fingers_label.pack(side="left", padx=(4, 8))
    single_fingers_entry = ctk.CTkEntry(single_fingers_row, width=140)
    single_fingers_entry.insert(0, str(defaults.get("fingers_min", 160)))
    single_fingers_entry.pack(side="left")
    single_inputs["num_fingers"] = single_fingers_entry

    single_busbars_row = ctk.CTkFrame(single_grid_extra)
    single_busbars_row.pack(fill="x", padx=8, pady=6)
    single_busbars_label = ctk.CTkLabel(single_busbars_row, text="Busbars")
    single_busbars_label.pack(side="left", padx=(4, 8))
    single_busbars_entry = ctk.CTkEntry(single_busbars_row, width=140)
    single_busbars_entry.insert(0, str(defaults.get("num_busbars", 12)))
    single_busbars_entry.pack(side="left")
    single_inputs["num_busbars"] = single_busbars_entry

    single_width_row = ctk.CTkFrame(single_grid_extra)
    single_width_row.pack(fill="x", padx=8, pady=6)
    single_width_label = ctk.CTkLabel(single_width_row, text="Finger Width (um)")
    single_width_label.pack(side="left", padx=(4, 8))
    single_width_entry = ctk.CTkEntry(single_width_row, width=140)
    single_width_entry.insert(0, str(defaults.get("finger_width_um", 30)))
    single_width_entry.pack(side="left")
    single_inputs["finger_width_um"] = single_width_entry

    single_iv_frame = ctk.CTkFrame(tab_single)
    single_iv_frame.pack(padx=16, pady=(0, 4), fill="x")

    single_vmin = ctk.CTkLabel(single_iv_frame, text="Vmin (V)")
    single_vmin.pack(side="left", padx=(12, 6), pady=10)
    single_vmin_entry = ctk.CTkEntry(single_iv_frame, width=120)
    single_vmin_entry.insert(0, "-0.2")
    single_vmin_entry.pack(side="left", padx=(0, 12), pady=10)
    single_inputs["vmin"] = single_vmin_entry

    single_vmax = ctk.CTkLabel(single_iv_frame, text="Vmax (V)")
    single_vmax.pack(side="left", padx=(0, 6), pady=10)
    single_vmax_entry = ctk.CTkEntry(single_iv_frame, width=120)
    single_vmax_entry.insert(0, "0.8")
    single_vmax_entry.pack(side="left", padx=(0, 12), pady=10)
    single_inputs["vmax"] = single_vmax_entry

    single_points = ctk.CTkLabel(single_iv_frame, text="Points")
    single_points.pack(side="left", padx=(0, 6), pady=10)
    single_points_entry = ctk.CTkEntry(single_iv_frame, width=120)
    single_points_entry.insert(0, "401")
    single_points_entry.pack(side="left", padx=(0, 12), pady=10)
    single_inputs["points"] = single_points_entry

    single_button = ctk.CTkButton(
        tab_single,
        text="Simulate Single Run",
        command=_run_single_async,
    )
    single_button.pack(padx=16, pady=(0, 8), anchor="w")
    
    # Results area: KPIs on left, Gallery on right
    results_container = ctk.CTkFrame(tab_single)
    results_container.pack(padx=16, pady=(0, 8), fill="both", expand=True)
    results_container.columnconfigure(0, weight=0)
    results_container.columnconfigure(1, weight=1)
    results_container.rowconfigure(0, weight=1)

    # Left side: KPIs
    kpi_frame = ctk.CTkFrame(results_container)
    kpi_frame.grid(row=0, column=0, padx=(0, 8), pady=0, sticky="nsew")

    kpi_title = ctk.CTkLabel(kpi_frame, text="Single Run KPIs")
    kpi_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))

    kpi_items = [
        ("Efficiency [%]", "efficiency"),
        ("Rs Total (Ohm cm2)", "rs"),
        ("Jsc Active (mA/cm2)", "jsc"),
        ("Fill Factor [%]", "ff"),
        ("Losses (Shading | Resistive) [%]", "losses"),
    ]

    for idx, (label_text, key) in enumerate(kpi_items, start=1):
        label = ctk.CTkLabel(kpi_frame, text=label_text)
        label.grid(row=idx, column=0, sticky="w", padx=12, pady=4)
        value = ctk.CTkLabel(kpi_frame, text="--")
        value.grid(row=idx, column=1, sticky="w", padx=12, pady=4)
        single_kpi_labels[key] = value
    
    # Right side: Gallery
    gallery_container = ctk.CTkFrame(results_container, fg_color="#1a1a1a")
    gallery_container.grid(row=0, column=1, padx=(8, 0), pady=0, sticky="nsew")
    
    gallery_header = ctk.CTkLabel(gallery_container, text="Result Previews", font=("Segoe UI", 12, "bold"))
    gallery_header.pack(padx=12, pady=(8, 4), anchor="w")
    
    gallery_frame = ctk.CTkScrollableFrame(gallery_container, fg_color="transparent")
    gallery_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def _open_delete_popup() -> None:
        popup = ctk.CTkToplevel(app)
        popup.title("Confirm Clear")
        popup.geometry("360x160")
        _activate_popup(popup, modal=True)

        label = ctk.CTkLabel(popup, text="Clear all generated outputs?")
        label.pack(padx=16, pady=(16, 12))

        def _confirm_delete() -> None:
            targets = [
                base_dir / "outputs",
            ]
            removed = 0
            for target in targets:
                if not target.exists():
                    continue
                for file_path in target.glob("*"):
                    if file_path.is_file():
                        file_path.unlink(missing_ok=True)
                        removed += 1
                    elif file_path.is_dir():
                        removed += sum(1 for _ in file_path.rglob("*"))
                        shutil.rmtree(file_path, ignore_errors=True)

            if removed == 0:
                _append_status("No data found to clear.")
            else:
                _append_status(f"Files removed: {removed}")
            popup.destroy()

        buttons = ctk.CTkFrame(popup)
        buttons.pack(padx=16, pady=(0, 16), fill="x")

        confirm_button = ctk.CTkButton(buttons, text="Clear", command=_confirm_delete)
        confirm_button.pack(side="left", padx=8, pady=8)

        cancel_button = ctk.CTkButton(buttons, text="Cancel", command=popup.destroy)
        cancel_button.pack(side="left", padx=8, pady=8)

    delete_button.configure(command=_open_delete_popup)

    app.mainloop()


if __name__ == "__main__":
    if "--cli" in sys.argv:
        _run_console_mode()
    else:
        _run_desktop_ui()
