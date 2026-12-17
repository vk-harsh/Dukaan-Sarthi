# Third-Party Software Licences (`docs/THIRD_PARTY_NOTICES.md`)

- **Generated directly from installed Python `.venv` and `desktop/package.json` + `node_modules` metadata.**
- Any component marked `NOT VERIFIED` MUST NOT be commercially redistributed without clearing its licence.
- Optional external weights (Faster-Whisper `tiny`/`small` MIT model cards / CTranslate2 MIT; optional Ollama models such as Qwen/Apache-2.0 vs Llama/Meta Community) are excluded from the `Lite` installer; model-weight commercial terms must be checked before bundling.

## Desktop / Node Direct Dependencies

| Package | Version | Declared Licence | Commercial Check |
|---|---|---|---|
| `@playwright/test` | `1.66.0` | Apache-2.0 | Permissive / Compatible |
| `@types/react` | `18.3.33` | MIT | Permissive / Compatible |
| `@types/react-dom` | `18.3.7` | MIT | Permissive / Compatible |
| `@typescript-eslint/eslint-plugin` | `7.18.0` | MIT | Permissive / Compatible |
| `@typescript-eslint/parser` | `7.18.0` | BSD-2-Clause | Permissive / Compatible |
| `@vitejs/plugin-react` | `4.7.0` | MIT | Permissive / Compatible |
| `autoprefixer` | `10.7.1` | MIT | Permissive / Compatible |
| `axios` | `1.22.0` | MIT | Permissive / Compatible |
| `clsx` | `2.1.1` | MIT | Permissive / Compatible |
| `echarts` | `5.6.0` | Apache-2.0 | Permissive / Compatible |
| `echarts-for-react` | `3.1.0` | MIT | Permissive / Compatible |
| `electron` | `45.8.1` | MIT | Permissive / Compatible |
| `electron-builder` | `24.13.3` | MIT | Permissive / Compatible |
| `eslint` | `8.57.1` | MIT | Permissive / Compatible |
| `eslint-plugin-react-hooks` | `4.6.2` | MIT | Permissive / Compatible |
| `postcss` | `8.5.35` | MIT | Permissive / Compatible |
| `react` | `18.3.1` | MIT | Permissive / Compatible |
| `react-dom` | `18.3.1` | MIT | Permissive / Compatible |
| `react-icons` | `5.7.0` | MIT | Permissive / Compatible |
| `tailwind-merge` | `2.6.2` | MIT | Permissive / Compatible |
| `tailwindcss` | `3.4.19` | MIT | Permissive / Compatible |
| `typescript` | `5.9.3` | Apache-2.0 | Permissive / Compatible |
| `vite` | `5.4.21` | MIT | Permissive / Compatible |
| `zustand` | `4.5.7` | MIT | Permissive / Compatible |

## Bundled Typography Assets (Offline)

| Asset | Path | Licence | Commercial Check |
|---|---|---|---|
| `Noto Sans Devanagari Regular` | `desktop/public/fonts/NotoSansDevanagari-Regular.ttf` | SIL Open Font License 1.1 (`notofonts/noto-fonts`, retrieved 2026-12-17) | VERIFIED (Permissive OFL) |

## Python Backend Dependencies

| Package | Version | Declared Licence | Commercial Check |
|---|---|---|---|
| `altgraph` | `0.17.5` | MIT | Permissive / Compatible |
| `annotated-doc` | `0.0.6` | MIT | Permissive / Compatible |
| `annotated-types` | `0.8.0` | MIT | Permissive / Compatible |
| `anyio` | `4.16.0` | MIT | Permissive / Compatible |
| `av` | `17.1.0` | BSD-3-Clause | Permissive / Compatible |
| `backports.asyncio.runner` | `1.2.0` | PSF-2.0 | Permissive / Compatible |
| `boolean.py` | `5.0` | BSD-2-Clause | Permissive / Compatible |
| `CacheControl` | `0.15.0` | Apache-2.0 | Permissive / Compatible |
| `certifi` | `2026.11.20` | MPL-2.0 | Permissive / Compatible |
| `cffi` | `2.1.1` | MIT-0 | Permissive / Compatible |
| `charset-normalizer` | `3.5.3` | MIT | Permissive / Compatible |
| `click` | `8.5.1` | BSD-3-Clause | Permissive / Compatible |
| `colorama` | `0.4.6` | BSD License | Permissive / Compatible |
| `coloredlogs` | `15.0.1` | MIT | Permissive / Compatible |
| `comtypes` | `1.5.0` | MIT | Permissive / Compatible |
| `contourpy` | `1.3.2` | BSD 3-Clause License   Copyright (c) 2021-2025, ContourPy De | Permissive / Compatible |
| `cryptography` | `51.0.1` | Apache-2.0 OR BSD-3-Clause | Permissive / Compatible |
| `ctranslate2` | `4.9.3` | MIT | Permissive / Compatible |
| `cycler` | `0.12.1` | Copyright (c) 2015, matplotlib project All rights reserved.  | Permissive / Compatible |
| `cyclonedx-python-lib` | `11.14.0` | Apache-2.0 | Permissive / Compatible |
| `defusedxml` | `0.7.1` | PSFL | Permissive / Compatible |
| `duckdb` | `1.5.6` | MIT License | Permissive / Compatible |
| `et_xmlfile` | `2.0.0` | MIT | Permissive / Compatible |
| `exceptiongroup` | `1.3.2` | MIT License | Permissive / Compatible |
| `fastapi` | `0.162.5` | MIT | Permissive / Compatible |
| `faster-whisper` | `1.2.1` | MIT | Permissive / Compatible |
| `filelock` | `4.1.0` | MIT | Permissive / Compatible |
| `flatbuffers` | `26.12.11` | Apache 2.0 | Permissive / Compatible |
| `fonttools` | `4.65.0` | MIT | Permissive / Compatible |
| `fpdf2` | `2.8.9` | LGPL-3.0-only | Permissive / Compatible |
| `fsspec` | `2026.9.0` | BSD-3-Clause | Permissive / Compatible |
| `h11` | `0.16.0` | MIT | Permissive / Compatible |
| `hf-xet` | `1.8.2` | Apache-2.0 | Permissive / Compatible |
| `httpcore` | `1.0.9` | BSD-3-Clause | Permissive / Compatible |
| `httpcore2` | `2.14.0` | BSD-3-Clause | Permissive / Compatible |
| `httptools` | `0.9.0` | MIT | Permissive / Compatible |
| `httpx` | `0.29.0` | BSD-3-Clause | Permissive / Compatible |
| `httpx2` | `2.14.0` | BSD-3-Clause | Permissive / Compatible |
| `huggingface_hub` | `2.7.0` | Apache-2.0 | Permissive / Compatible |
| `humanfriendly` | `10.1` | MIT | Permissive / Compatible |
| `idna` | `3.22` | BSD-3-Clause | Permissive / Compatible |
| `iniconfig` | `2.3.1` | MIT | Permissive / Compatible |
| `kiwisolver` | `1.5.1` | =========================  The Kiwi licensing terms ======== | Permissive / Compatible |
| `license-expression` | `30.4.4` | Apache-2.0 | Permissive / Compatible |
| `lxml` | `6.2.1` | BSD-3-Clause | Permissive / Compatible |
| `markdown-it-py` | `4.4.0` | MIT License | Permissive / Compatible |
| `matplotlib` | `3.10.9` | License agreement for matplotlib versions 1.3.0 and later  = | Permissive / Compatible |
| `mdurl` | `0.1.2` | MIT License | Permissive / Compatible |
| `mpmath` | `1.3.0` | BSD | Permissive / Compatible |
| `msgpack` | `1.2.4` | Apache-2.0 | Permissive / Compatible |
| `mss` | `10.2.0` | MIT License Copyright (c) 2013-2026, Mickaël 'Tiger-222' Sch | Permissive / Compatible |
| `numpy` | `2.2.6` | Copyright (c) 2005-2024, NumPy Developers.  All rights reser | Permissive / Compatible |
| `ollama` | `0.6.5` | MIT | Permissive / Compatible |
| `onnxruntime` | `1.23.2` | MIT License | Permissive / Compatible |
| `openpyxl` | `3.1.5` | MIT | Permissive / Compatible |
| `opentelemetry-api` | `1.46.1` | Apache-2.0 | Permissive / Compatible |
| `packageurl-python` | `0.17.6` | MIT | Permissive / Compatible |
| `packaging` | `26.4` | Apache-2.0 OR BSD-2-Clause | Permissive / Compatible |
| `pandas` | `2.3.3` | BSD 3-Clause License   Copyright (c) 2008-2011, AQR Capital  | Permissive / Compatible |
| `pefile` | `2024.8.26` | MIT | Permissive / Compatible |
| `pillow` | `12.3.0` | MIT-CMU | Permissive / Compatible |
| `pip` | `26.3.1` | MIT | Permissive / Compatible |
| `pip-requirements-parser` | `32.0.1` | MIT | Permissive / Compatible |
| `pip_api` | `0.0.35` | Apache License                         Version 2.0, January  | Permissive / Compatible |
| `pip_audit` | `2.10.1` | Apache Software License | Permissive / Compatible |
| `platformdirs` | `4.12.4` | MIT | Permissive / Compatible |
| `pluggy` | `1.7.0` | MIT | Permissive / Compatible |
| `protobuf` | `7.37.0` | BSD-3-Clause | Permissive / Compatible |
| `py-serializable` | `2.2.0` | Apache-2.0 | Permissive / Compatible |
| `pycparser` | `3.11` | BSD-3-Clause | Permissive / Compatible |
| `pydantic` | `2.14.4` | MIT | Permissive / Compatible |
| `pydantic-settings` | `2.15.0` | MIT | Permissive / Compatible |
| `pydantic_core` | `2.50.5` | MIT | Permissive / Compatible |
| `Pygments` | `2.21.0` | BSD-2-Clause | Permissive / Compatible |
| `pyinstaller` | `6.22.3` | GPLv2-or-later with a special exception which allows to use  | NOT VERIFIED (restrictive: GPLv2-or-later with a special exception which allows to use PyInstaller to build and distribute non-free programs (including commercial ones)) |
| `pyinstaller-hooks-contrib` | `2026.11` | Apache Software License | Permissive / Compatible |
| `pynput` | `1.8.2` | LGPLv3 | Permissive / Compatible |
| `pyparsing` | `3.3.4` | MIT | Permissive / Compatible |
| `pyreadline3` | `3.5.6` | BSD | Permissive / Compatible |
| `pytest` | `9.2.0` | MIT | Permissive / Compatible |
| `pytest-asyncio` | `1.5.0` | Apache-2.0 | Permissive / Compatible |
| `pytest-mock` | `3.17.0` | MIT | Permissive / Compatible |
| `python-dateutil` | `3.0.0` | Dual License | NOT VERIFIED (Dual License) |
| `python-dotenv` | `1.2.4` | BSD-3-Clause | Permissive / Compatible |
| `python-multipart` | `0.0.32` | Apache-2.0 | Permissive / Compatible |
| `python-pptx` | `1.0.2` | MIT | Permissive / Compatible |
| `pytz` | `2026.6` | MIT | Permissive / Compatible |
| `pywin32` | `312` | PSF | Permissive / Compatible |
| `pywin32-ctypes` | `0.2.3` | BSD-3-Clause | Permissive / Compatible |
| `pywinauto` | `0.6.9` | BSD 3-clause | Permissive / Compatible |
| `PyYAML` | `6.0.5` | MIT | Permissive / Compatible |
| `requests` | `2.34.2` | Apache-2.0 | Permissive / Compatible |
| `rich` | `15.0.0` | MIT | Permissive / Compatible |
| `setuptools` | `81.0.0` | MIT | Permissive / Compatible |
| `six` | `1.17.0` | MIT | Permissive / Compatible |
| `sortedcontainers` | `2.4.0` | Apache 2.0 | Permissive / Compatible |
| `sqlglot` | `30.40.0` | MIT | Permissive / Compatible |
| `starlette` | `1.7.0` | BSD-3-Clause | Permissive / Compatible |
| `sympy` | `1.14.0` | BSD | Permissive / Compatible |
| `tokenizers` | `0.23.3` | Apache Software License | Permissive / Compatible |
| `tomli` | `2.5.0` | MIT | Permissive / Compatible |
| `tomli_w` | `1.2.0` | MIT License | Permissive / Compatible |
| `tqdm` | `4.70.2` | MPL-2.0 AND MIT | Permissive / Compatible |
| `truststore` | `0.10.5` | MIT | Permissive / Compatible |
| `typing-inspection` | `0.4.5` | MIT | Permissive / Compatible |
| `typing_extensions` | `4.16.0` | PSF-2.0 | Permissive / Compatible |
| `tzdata` | `2026.6` | Apache-2.0 | Permissive / Compatible |
| `uiautomation` | `2.0.29` | Apache 2.0 | Permissive / Compatible |
| `urllib3` | `2.8.1` | MIT | Permissive / Compatible |
| `uvicorn` | `0.54.0` | BSD-3-Clause | Permissive / Compatible |
| `watchfiles` | `1.3.0` | MIT | Permissive / Compatible |
| `websockets` | `16.1.1` | BSD-3-Clause | Permissive / Compatible |
| `xlsxwriter` | `3.3.6` | BSD-2-Clause | Permissive / Compatible |
