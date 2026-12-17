# Operating System & Hardware Support Matrix (`docs/SUPPORT_MATRIX.md`)

| Component | Version / Runtime | Minimum Windows OS | Bitness | CPU / ISA Requirements | Measured Memory Footprint (A8/E6) |
|---|---|---|---|---|---|
| Electron Desktop Shell (`Plus`/`Pro`) | `electron` 31.x (Chromium) | Windows 10 v1809+ (Build >= 17763) | 64-bit (`x64`) | `x86_64` | ~180–260 MiB RSS (renderer + main) |
| Lightweight Browser `--app` Shell (`Lite`) | Edge / Chrome already on Windows 10/11 | Windows 10 v1809+ | 64-bit (or 32-bit OS browser fallback) | `x86_64` | Minimal additional overhead (~80–130 MiB) |
| Python FastAPI + DuckDB Backend | Python 3.10.x + DuckDB 1.5.x | Windows 10 / Server 2016+ | 64-bit (`win_amd64` official wheel) | `x86_64` | 168.6 MiB RSS @ 10k rows; 258.2 MiB @ 100k; 643.7 MiB @ 500k |
| Faster-Whisper Speech (`tiny` / `small`) | `faster-whisper` / `ctranslate2` int8 CPU | Windows 10 64-bit | 64-bit | SSE4.2 / AVX2 recommended | `tiny`: 643.7 MiB RSS (6.5s / 5s clip); `small`: 1,142.3 MiB RSS (30.1s / 5s clip) |

## Hardware Profiles (`backend/config/hardware_profiles.json`)
- **Tier `S` (`Dhimi` / Light):** Installed RAM <= 4 GB **OR** Available RAM < 2.5 GB **OR** <= 2 cores **OR** HDD storage -> **Recommended Plan: Lite** (keyboard/mouse, DuckDB `256MB` / `1` thread, no voice model loaded, browser `--app` shell).
- **Tier `M` (`Theek` / Standard):** Installed RAM >= 6 GB and Available RAM >= 2.5 GB -> **Recommended Plan: Plus** (Whisper `tiny` lazy-loaded on mic press & unloaded on idle, DuckDB `512MB` / `2` threads).
- **Tier `L` (`Tez` / Pro):** Installed RAM >= 14 GB, Available RAM >= 4.5 GB, >= 4 cores -> **Recommended Plan: Pro** (Whisper `small` optional, DuckDB `1024MB` / `4` threads, Electron shell).
- **Unsupported OS Guard:** Older Windows (<1809) or 32-bit runtime displays an explicit plain-language notice in Setup Assistant and falls back safely instead of crashing.
- **Installer Format Note (E6/J4):** PyInstaller builds MUST prefer `--onedir` over `--onefile` so low-end HDD PCs do not unpack hundreds of MB to `%TEMP%` on every startup.
