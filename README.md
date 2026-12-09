# Natron AI V2

> **Status: work in progress.** The engine works end to end, but it is worth optimizing: render speed, job validation, error reporting and packaging are on the to-do list.

An autonomous motion-graphics engine built on top of the open-source
[Natron](https://natrongithub.github.io/) compositor. A folder watcher picks up
JSON job files, builds a Natron node graph per task (kinetic typography with a
real alpha channel), renders it headlessly and optionally muxes the PNG
sequence to ProRes 4444 with FFmpeg.

## Features

- Watch-folder job queue (`pending -> processing -> done | failed`) with
  stable-file detection and crash recovery
- JSON job schema with validation and normalisation (`src/natronai/schema.py`)
- Text centring from real TrueType metrics (no external font libraries)
- Headless mode (`NatronRenderer -t`) and an in-GUI queue manager panel with a
  status-bar indicator
- PNG sequence with alpha, optional ProRes 4444 / QuickTime RLE output via FFmpeg
- Windows launcher (C# or C), Inno Setup installer and optional self-signed
  code signing
- Diagnostic and self-test tools (`tools/`)

## Requirements

- Windows, with a Natron 2.x portable distribution (the engine runs inside
  Natron's embedded Python 3 / PySide)
- Optional: `ffmpeg.exe` on `PATH` (or set in the panel) for `.mov` output
- Optional: Inno Setup 6 to build the installer
- No third-party pip packages are required (see `requirements.txt`)

## How to run

1. Deploy the engine into a Natron installation:
   `powershell tools\deploy.ps1 -Target "C:\Program Files\Natron"`
2. Start Natron (or the built `NatronAIV2.exe` launcher). The watcher arms
   itself and watches the queue folder, by default
   `%USERPROFILE%\Documents\NatronAI\_queue` (override with the
   `NATRONAI_QUEUE_DIR` environment variable or from the panel).
3. Drop a job into `<queue>\pending\`, e.g. generate a sample with
   `python tools\make_test_job.py --queue "C:\NatronAI\_queue" --short`.

Headless: `launcher\NatronAIV2-Watcher.bat "C:\NatronAI\_queue" --once`.

See [BUILD.md](BUILD.md) for the full build, deployment, installer and test
documentation.

## License

All rights reserved. The source is published for portfolio purposes only; no permission is granted to copy, modify or redistribute it.
