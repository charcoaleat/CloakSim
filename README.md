# CloakSim for Maya 2026

Source-first Maya 2026 C++ deformer plugin with a ready-to-use package.

## Layout

- `src/` — C++ source and Maya node registration.
- `build/` — reproducible Windows/MSVC build scripts.
- `package/` — installable Python UI, icons, and the current prebuilt `cloakSimV2Dynamic.mll`.

## Build

Install Maya 2026 with the developer kit and Visual Studio C++ tools. From the repository root run:

    powershell -ExecutionPolicy Bypass -File .\build\build_cpf_dynamic_mesh.ps1

The output is written to `build/cloakSimV2Dynamic.mll` and copied into `package/`. Set `MAYA_LOCATION` if Maya is installed elsewhere.

## Install

Copy the contents of `package/` to `Documents/maya/2026/scripts/CloakSimV2/`, then launch the included Maya Python launcher.

## Development

Keep source changes in `src/`. After changing C++, rebuild and commit both source/build-script changes and the refreshed package binary.
