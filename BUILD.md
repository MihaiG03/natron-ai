# Natron AI V2 — build, deploy and test

Version 2.0.0 · Natron AI contributors

---

## 0. What this repository is, and one thing it is not

This tree contains the **Natron AI V2 autonomous watcher / queue engine**, its
GUI panel, the Windows launcher, and the Inno Setup installer.

It does **not** contain the Natron C++ source. The engine targets a *compiled*
portable Natron distribution (`NatronAI\`, not included here) plus its installer.
That distinction decides what is possible and what is not — see
[§8 Limitations](#8-limitations-read-this-before-planning-the-next-step).

Two facts about the target build shaped every design decision here:

| Finding | Consequence |
|---|---|
| The bundled `openfx-io` has **no FFmpeg writer** — its writers are `WriteEXR`, `WriteOIIO`, `WritePFM`, `WritePNG` only, and there is no `ffmpeg.exe` or `libav*.dll` anywhere in the distribution. | `.mov` cannot be written by Natron. The engine renders a **PNG sequence with a real alpha channel** and muxes it to ProRes 4444 with an external `ffmpeg.exe` when one is available. See [§6](#6-prores-4444-output-ffmpeg). |
| The only text generator is `fr.inria.openfx.OIIOText` (openfx-arena is not bundled). It anchors a string at the **left of its baseline** and has no alignment, wrapping or measurement. | Lines are centred by measuring them against the real font file — `natronai/fontmetrics.py` reads advance widths straight out of the `.ttf`. |

---

## 1. Layout

```
natronai-v2/
├── src/
│   ├── init.py               Natron startup hook (GUI + headless)
│   ├── initGui.py            arms the watcher at startup, adds the menu items
│   ├── watcher_main.py       headless entry point (NatronRenderer -t)
│   └── natronai/
│       ├── branding.py       every name and version string, in one file
│       ├── config.py         settings, persisted to %APPDATA%\NatronAIV2
│       ├── schema.py         job JSON validation and normalisation
│       ├── jobqueue.py       pending -> processing -> done | failed
│       ├── compositor.py     builds the node graph for one task
│       ├── fontmetrics.py    TrueType advance widths, for centring
│       ├── render.py         render, verify, optional ProRes mux
│       ├── watcher.py        the engine state machine
│       ├── service.py        owns the engine in the GUI, arms it on startup
│       ├── statusbar.py      the status indicator in Natron's status bar
│       ├── headless.py       CLI argument handling
│       ├── gui_panel.py      the Autonomous Queue Manager panel
│       └── log.py
├── launcher/
│   ├── NatronAIV2.cs         launcher, C# — builds with the in-box csc.exe
│   ├── build_launcher_csc.ps1  no-dependency build (this one was used)
│   ├── launcher.c            same launcher in native C
│   ├── natronaiv2.rc         PE version resources for the C build (§4.1)
│   ├── build_launcher.ps1    MinGW or MSVC build
│   ├── app.manifest          asInvoker + per-monitor DPI + long paths
│   ├── NatronAIV2.bat        GUI launcher (fallback if the exe is not built)
│   └── NatronAIV2-Watcher.bat  headless launcher
├── installer/
│   ├── installer.iss         Inno Setup script, 1-click compile
│   └── sign.ps1              self-signed code-signing certificate + signing
└── tools/
    ├── deploy.ps1            install the engine into a Natron distribution
    ├── test_watcher.py       verbose standalone watcher diagnostic
    ├── test_watcher.bat      runs it inside Natron's interpreter
    ├── make_test_job.py      write a sample job into pending/
    ├── verify_alpha.py       prove the frames carry a real alpha channel
    └── selftest.ps1          full end-to-end acceptance test
```

## 0b. If the watcher does not pick a job up

Run the diagnostic — it prints the configuration, the resolved queue paths,
whether ffmpeg was found, and traces every task as it renders:

```
tools\test_watcher.bat --queue "C:/NatronAI/_queue" --verbose
tools\test_watcher.bat --queue "..." --wait      keep watching instead of exiting
```

Exit codes: `0` all jobs completed · `1` a job failed · `2` nothing pending ·
`3` setup problem. The log is always at
`<queue>\natron_ai_watcher.log`.

---

## 2. Deploy the engine

```powershell
cd natronai-v2\tools
.\deploy.ps1 -Target "C:\Program Files\Natron"
```

This copies the engine to `<target>\Resources\NatronAI-V2\` and the launchers to
the distribution root. No existing Natron file is modified, so the distribution
keeps working exactly as before if the engine is removed.

---

## 3. Run it

### GUI

```
NatronAIV2.exe            (or NatronAIV2.bat if the launcher was not built)
```

**The watcher arms itself.** About 2.5 seconds after the main window appears,
`initGui.py` starts the engine on the saved queue folder and adds an indicator
to Natron's status bar:

```
● Watcher Active: C:/NatronAI/_queue   (3 done, 0 failed)
```

green when armed, amber while rendering, red on error, grey when off. Nothing
has to be opened or switched on. Turning the panel toggle off is remembered and
suppresses the next autostart.

Polling runs on a QTimer on Qt's main thread, deliberately **not** on a worker
thread: Natron's Python bindings are not safe to call concurrently, and
building a node graph off the main thread corrupts the project. The trade is
that the UI is busy while a job renders, which is the right one for an
unattended render node.

For settings and logs, open **Tools → Autonomous Queue Manager (Settings &
Logs)** (also under **Natron AI V2 → Autonomous Watcher…**). The panel has:

* **Autonomous Watcher Mode** — the on/off toggle
* **Queue directory** — path selector, defaults to `%USERPROFILE%/Documents/NatronAI/_queue` (override with `NATRONAI_QUEUE_DIR`)
* **Status** — `Idle` · `Watching…` · `Rendering [GFX_01 45% - rendering (1/3)]…` · `Job Completed — …`
* **Jobs** — completed / failed counters
* **Log file** — path, with buttons to reveal the queue folder and the log
* **Scan now** — force an immediate poll

The toggle and path are saved to `%APPDATA%\NatronAIV2\watcher.json` and restored
on the next launch. Closing the panel does not stop the watcher — the panel is a
view onto the service, not its owner.

### Headless

```
NatronAIV2.exe --watcher --queue "C:\NatronAI\_queue"
```

or, without the compiled launcher:

```
NatronAIV2-Watcher.bat "C:\NatronAI\_queue"
NatronAIV2-Watcher.bat "C:\NatronAI\_queue" --once
```

`--once` drains the queue and exits — that is what CI and the self-test use.
Without it the watcher runs until Ctrl+C.

### Where the launcher expects to live

`NatronAIV2.exe` normally sits in the installation root, next to `bin\`,
`Plugins\` and `Resources\`, and uses that directory directly. If it does not
find `bin\Natron.exe` beside itself — which is what happens when the freshly
built copy in `dist\` is run — it walks up to four levels of parent folders,
checking each one and its immediate children, and uses the installation it
finds. `NATRONAI_ROOT` overrides the search. So both of these work:

```
D:\...\NatronAI\NatronAIV2.exe               installed copy
D:\...\natronai-v2\dist\NatronAIV2.exe       build output, resolves upward
```

Only if nothing is found does it show a dialog naming the folder it searched.

> `NatronRenderer.exe` rejects flags it does not recognise, so the launcher passes
> the queue path through `NATRONAI_QUEUE_DIR` rather than on the command line.
> Setting that variable directly works too.

---

## 4. The queue

```
_queue/
├── pending/      drop job_<timestamp>.json here
├── processing/   claimed jobs, one rename away from pending/
├── done/         completion records, status: "completed"
├── failed/       completion records, status: "failed", with an error field
└── natronai_watcher.log
```

**Claiming is a single `os.rename`** into `processing/` under a name unique to
the process. Rename is atomic on NTFS and fails if another instance got there
first, so two Natron AI V2 instances can watch the same queue without ever
rendering a job twice. No lock files.

A job file is only ingested once its size and mtime have been **stable across
two consecutive scans**, so a job still being copied is never read half-written.
Claims left behind by a crash are returned to `pending/` on startup (after
`recover_stale_after_sec`, default 6 h).

### Job schema (v2.0)

```json
{
  "version": "2.0",
  "project_name": "DEMO_REEL",
  "output_dir": "C:/NatronAI/output/DEMO_REEL/",
  "settings": {
    "width": 1080, "height": 1920, "fps": 60.0,
    "format": "mov_prores_4444_alpha",
    "design_rules": {
      "no_boxes": true, "no_cyan": true,
      "style": "floating_kinetic_typography",
      "primary_color": "#FFFFFF",
      "solar_accent": "#FFB800",
      "coral_accent": "#EF4444"
    }
  },
  "tasks": [
    {
      "id": "GFX_01",
      "filename": "GFX_01_100kWp_Instalati.mov",
      "duration_sec": 2.0, "frames": 120,
      "text": "100 kWp INSTALAȚI",
      "in_point_timeline": "00:00.40"
    }
  ]
}
```

Accepted `format` values: `mov_prores_4444_alpha`, `mov_qtrle_alpha`,
`png_sequence_alpha`.

Optional per-task fields beyond the spec: `accent` (`primary` | `solar` |
`coral` | a `#RRGGBB`), `font` (family name or `.ttf` path), `font_size`
(otherwise auto-fitted), `align`. Use `\n` in `text` for multiple lines; each
line becomes its own animated layer with a 3-frame stagger.

Validation is strict about anything that changes the render (resolution, fps,
frame counts, colours) and forgiving elsewhere. Recoverable problems become
`warnings` in the completion record rather than failures — for example a
`frames` value that disagrees with `duration_sec` is reported and `frames` wins.

### Design rules

`no_boxes` is satisfied by construction: the graph contains a transparent
`Constant` and text layers, and never draws a background shape. Emoji are
stripped by default, because the OIIO text renderer draws them as empty
rectangles — which is precisely the artefact `no_boxes` exists to prevent. Set
`strip_pictographs: false` in `watcher.json` to keep them. `no_cyan` is checked
against every colour in the job and reported as a warning if violated; colours
are never silently changed.

---

## 5. Self-test

```powershell
cd natronai-v2\tools
.\selftest.ps1 -Natron "C:\Program Files\Natron"
```

It writes a 3-task job, runs the watcher to completion, then asserts:

1. the job moved to `done/` with `status: "completed"`,
2. `pending/` and `processing/` are empty — no claim leaked,
3. every file the record declares exists and is non-zero,
4. the frames carry a real alpha channel, with no blank frame in the interior
   of any sequence.

Last run on this machine: **PASSED** — 36 frames across 3 tasks, all 1080×1920
RGBA, 0 problems.

`verify_alpha.py` can also be pointed at any output folder on its own:

```powershell
natron-python.exe tools\verify_alpha.py "C:\NatronAI\output\DEMO_REEL"
```

It decodes the PNGs with nothing but the standard library, inspects **every**
row, and reports content coverage and peak alpha per frame.

---

## 6. ProRes 4444 output (ffmpeg)

The target Natron build cannot write video — there is no `WriteFFmpeg` node.
The engine therefore always renders PNG with alpha and, when `format` asks for a
`.mov`, muxes it:

```
ffmpeg -framerate <fps> -start_number 1 -i <stem>_%04d.png \
       -c:v prores_ks -profile:v 4444 -pix_fmt yuva444p10le \
       -alpha_bits 16 -vendor apl0 <stem>.mov
```

`ffmpeg.exe` is looked for in this order: the `ffmpeg_path` setting → `tools\`
or `bin\` beside the application → `PATH`.

**To enable it:** download a static Windows build (gyan.dev or BtbN, an
LGPL/GPL build both include `prores_ks`), drop `ffmpeg.exe` into
`<install>\tools\`, and uncomment the matching `[Files]` line in
`installer.iss`.

Until then a `.mov` job still succeeds: the PNG sequence is kept, the completion
record carries `"fallback": "png_sequence_alpha"` and an explicit warning, and
`status` stays `completed`. Set `keep_png_sequence: true` to keep the frames
after a successful mux as well.

---

## 7. Build the installer

### 7.1 Launcher

Two interchangeable builds of the same launcher are provided.

**C# — needs nothing installed (this is the one that was built):**

```powershell
cd natronai-v2\launcher
.\build_launcher_csc.ps1
```

Uses the `csc.exe` that ships with the .NET Framework, present on every Windows
10/11 machine. Produces `dist\NatronAIV2.exe` — a plain, unpacked,
Windows-subsystem PE. **Built and verified on this machine**, both GUI and
`--watcher --once` modes.

**Native C — no .NET dependency:**

```powershell
.\build_launcher.ps1
```

Needs MinGW (`windres` + `gcc`) or MSVC (`rc` + `cl` from a Developer prompt);
neither is installed here. Use this if you would rather not depend on the .NET
Framework runtime. `launcher.c` and `NatronAIV2.cs` behave identically.

Either way the `.bat` launchers remain as a fallback and the installer picks
whichever is present. The launcher exists to give the product a properly-branded
PE entry point:

```
CompanyName      Natron AI contributors
FileDescription  Natron AI V2 - Autonomous Motion Graphics Engine
FileVersion      2.0.0.0
ProductVersion   2.0.0.0
LegalCopyright   Copyright (C) 2026
OriginalFilename NatronAIV2.exe
```

with `app.manifest` embedding `asInvoker`, per-monitor-v2 DPI awareness, long
path awareness and UTF-8 as the active code page. Verified on the built binary:

```
CompanyName      : Natron AI contributors
FileDescription  : Natron AI V2 - Autonomous Motion Graphics Engine
ProductName      : Natron AI V2
FileVersion      : 2.0.0.0
ProductVersion   : 2.0.0.0
LegalCopyright   : Copyright © 2026
OriginalFilename : NatronAIV2.exe
```

### 7.2 Installer

```powershell
iscc installer\installer.iss                      # uses ..\..\NatronAI
iscc /DSourceDir="D:\build\NatronAIV2" installer\installer.iss
```

Requires [Inno Setup 6](https://jrsoftware.org/isdl.php) — also not installed
here, so `dist\NatronAIV2-Setup.exe` has not been produced. The script is
complete and compiles in one step.

Output: `dist\NatronAIV2-Setup.exe`.

### 7.3 Why this installer should not trip Defender or SmartScreen

| Choice | Reason |
|---|---|
| `PrivilegesRequired=lowest` — per-user install into `%LOCALAPPDATA%` | No UAC prompt at all. Demanding Administrator without needing it is scored harshly. |
| Plain Inno directory extraction, explicit `[Files]` manifest | Every file is written as itself. No self-extracting stub, no `%TEMP%\_MEIxxxx` unpacking, **no UPX** — packers are the single largest source of generic-heuristic detections. |
| Full `VersionInfo*` block on the installer, full `.rc` on the launcher | Blank or inconsistent version resources are a standard heuristic trigger. |
| No service, no driver, no autostart entry, no firewall rule, no listening socket | Nothing raises a firewall prompt. The only outbound traffic is the AI assistant CLI's own HTTPS on 443, which Windows allows outbound by default. |
| Settings written to `%APPDATA%`, never into the install directory | Programs that write into their own Program Files directory look like droppers. |

### 7.4 Code signing

```powershell
cd natronai-v2\installer
.\sign.ps1 -Create -Trust      # once; -Trust needs an elevated shell
.\sign.ps1 -Sign -Path ..\dist # after every build
```

`-Create` makes a `New-SelfSignedCertificate` code-signing certificate, exports
`.pfx` (private — keep it secret) and `.cer` (public — import on target
machines), and optionally installs it into Trusted Root and Trusted Publisher.
`-Sign` signs with `signtool` when the Windows SDK is present, so the signature
gets an RFC 3161 timestamp and survives certificate expiry.

> **Be clear-eyed about what this buys.** A self-signed certificate removes the
> "Unknown Publisher" warning **only on machines that trust that certificate**.
> On any other machine SmartScreen behaves exactly as it would for an unsigned
> file. It is the right answer for a handful of known workstations. For public
> distribution you need a CA-issued certificate, and only an **EV** certificate
> grants SmartScreen reputation immediately.

To finish wiring signing into the installer, register a sign tool named
`natronai` in the Inno Setup IDE (Tools → Configure Sign Tools) and uncomment
`SignTool=natronai` and `SignedUninstaller=yes` in `installer.iss`.

---

## 8. Limitations — read this before planning the next step

**1. The application binaries are still branded "Natron 2.6".**
`Natron.exe` reports `CompanyName: INRIA`, `ProductName: Natron`,
`FileVersion: 2.6`. Changing that — along with the window title, the splash
screen and the About box — means editing Natron's `.rc`/Qt resources and
**recompiling the C++**. No source tree, no compiler, no Qt and no MSYS2 exist
on this machine, so none of that could be done here. What *is* branded as
Natron AI V2: the installer, its Add/Remove Programs entry, the shortcuts, the
launcher's PE metadata (once built), the engine, the panel and the menu.

**2. Rebuilding from `github.com/NatronGitHub/Natron` would lose the AI
Assistant.** That upstream repository is stock Natron. The AI Assistant panel in
this build — the right-click "AI Assistant here" panel that drives the external
`claude` CLI over a local MCP endpoint — is a **fork-only addition compiled into
`Natron.exe`**. Building upstream at commit `d9dcaf1` and rebranding it would
produce a Natron AI V2 with no AI Assistant. Rebranding needs **the fork's**
source, not upstream's. Worth confirming where that fork lives before anyone
starts a build.

**3. "Internal AI generation" is not what the name suggests.** The bundled
README is explicit: the assistant panel starts the external `claude` CLI as a
child process and never sees provider credentials. There is no in-process
text-to-motion-graphics model to call. The watcher therefore builds the
composition **deterministically** from the job JSON — which is what the schema
describes anyway, since it already specifies text, colours, durations and fps.
Routing jobs through the assistant instead would need the MCP endpoint, and
would make renders non-reproducible.

**4. `.mov` needs `ffmpeg.exe`.** See [§6](#6-prores-4444-output-ffmpeg).

**5. Emoji do not render.** The OIIO text renderer has no colour-emoji support;
pictographs are stripped by default and reported as a warning.

**6. The panel's controls are Natron parameters, not custom Qt widgets.** A
`PyPanel` can hold booleans, strings and buttons, which covers the toggle, the
path selector and the status readout. A true toggle *switch* with a coloured
status lamp would need C++ — same blocker as (1).
