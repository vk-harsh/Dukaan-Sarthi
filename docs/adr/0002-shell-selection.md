# ADR 0002: Desktop Shell Selection (`Lite` Browser `--app` vs `Electron`)

- **Status:** Accepted (Phase 13 E7)
- **Context:** Dukaan Sarthi targets both low-end 4 GB / HDD kirana shop PCs (`Lite`, Tier `S`) and higher-memory multi-feature PCs (`Plus`/`Pro`, Tier `M`/`L`), sharing one single React + Vite frontend bundle served locally on `127.0.0.1`.
- **Comparison (`results/shell_benchmark.json`):**
  - **Edge / Chrome `--app=http://127.0.0.1:<port>` (`Lite` recommended shell):** Reuses Microsoft Edge already preinstalled on Windows 10/11, adds `0 MB` to the installer, and keeps UI overhead to the browser's shared engine. Trade-off: relies on the OS browser print preview dialog rather than silent thermal printer routing, and does not run the transparent desktop overlay window.
  - **Electron 31 (`Plus`/`Pro` recommended shell):** Provides silent printer selection, native OS file dialogs, hardware global hotkeys, and desktop spotlight overlays. Trade-off: adds Electron runtime binary (~100+ MB unpacked) and ~180–260 MiB extra RAM footprint.
- **Decision:** Keep ONE React + TypeScript codebase for both shells. Default Tier `S` (`Lite`) to the lightweight `--app` launcher and Tier `L` (`Pro`) to Electron, allowing owners to switch cleanly without changing any backend or React code.
