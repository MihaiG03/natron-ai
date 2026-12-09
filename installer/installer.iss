; ---------------------------------------------------------------------------
; Natron AI V2 - Inno Setup script
;
; Compile with:  iscc installer.iss
; or open in the Inno Setup IDE and press F9.
;
; Set SourceDir on the command line to point at a deployed distribution:
;   iscc /DSourceDir="D:\build\NatronAIV2" installer.iss
;
; Anti-false-positive choices made here, and why:
;
;   * PrivilegesRequired=lowest    - a per-user install into %LOCALAPPDATA% needs
;                                    no UAC prompt at all. Installers that demand
;                                    Administrator without needing it are scored
;                                    far more harshly by SmartScreen.
;   * Plain directory extraction   - every file is listed and written to disk as
;                                    itself. No self-extracting stub, no runtime
;                                    unpacking to %TEMP%\_MEIxxxx, no UPX.
;   * Full VersionInfo block       - a signed-looking, fully described PE is the
;                                    single cheapest reputation improvement.
;   * No services, no drivers, no  - nothing is registered to autostart, nothing
;     firewall rules, no listeners   listens on a socket, so no firewall prompt
;                                    is ever raised. The engine's only network
;                                    use is outbound HTTPS on 443 by the AI
;                                    assistant CLI, which Windows permits by
;                                    default for outbound connections.
; ---------------------------------------------------------------------------

#define AppName        "Natron AI V2"
#define AppVersion     "2.0.0"
#define AppVersionFull "2.0.0.0"
#define AppPublisher   "Natron AI contributors"
#define AppExeName     "NatronAIV2.exe"
#define AppDescription "Natron AI V2 - Autonomous Motion Graphics Engine"

; Directory holding the deployed distribution (bin\, Plugins\, Resources\, ...).
#ifndef SourceDir
  #define SourceDir "..\..\NatronAI"
#endif

[Setup]
AppId={{8F3A1C64-2D77-4E52-9B10-7C4A6E0D2A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppDescription}
VersionInfoVersion={#AppVersionFull}
VersionInfoProductVersion={#AppVersionFull}
VersionInfoProductName={#AppName}
VersionInfoCopyright=Copyright (C) 2026
VersionInfoOriginalFileName=NatronAIV2-Setup.exe

DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputDir=..\dist
OutputBaseFilename=NatronAIV2-Setup
SetupLogging=yes

; Per-user by default, so no UAC prompt. The user may still choose an
; all-users install, which then elevates once and only then.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
ChangesEnvironment=no
CloseApplications=yes
RestartApplications=no

; Uncomment after creating a certificate with sign.ps1 and registering a
; sign tool named "natronai" in the Inno Setup IDE (Tools > Configure Sign Tools):
;SignTool=natronai
;SignedUninstaller=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; \
    GroupDescription: "Shortcuts:"
Name: "queuedirs";   Description: "Create the watch-folder queue now"; \
    GroupDescription: "Autonomous watcher:"

[Files]
; --- application ------------------------------------------------------------
; The launcher is optional: if it was not built, the .bat fallbacks are used.
Source: "{#SourceDir}\{#AppExeName}";      DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#SourceDir}\NatronAIV2.bat";     DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\NatronAIV2-Watcher.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\README.txt";         DestDir: "{app}"; Flags: ignoreversion isreadme skipifsourcedoesntexist

; --- Natron runtime ---------------------------------------------------------
Source: "{#SourceDir}\bin\*";       DestDir: "{app}\bin";       Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\lib\*";       DestDir: "{app}\lib";       Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\Plugins\*";   DestDir: "{app}\Plugins";   Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\Resources\*"; DestDir: "{app}\Resources"; Flags: ignoreversion recursesubdirs createallsubdirs

; ffmpeg is not bundled by default. Drop ffmpeg.exe next to this script and
; uncomment the line below to ship ProRes 4444 muxing (see BUILD.md).
;Source: "ffmpeg.exe"; DestDir: "{app}\tools"; Flags: ignoreversion

[Dirs]
Name: "{code:QueueRoot}\pending";    Tasks: queuedirs
Name: "{code:QueueRoot}\processing"; Tasks: queuedirs
Name: "{code:QueueRoot}\done";       Tasks: queuedirs
Name: "{code:QueueRoot}\failed";     Tasks: queuedirs

[Icons]
Name: "{group}\{#AppName}";           Filename: "{code:LaunchTarget}"; WorkingDir: "{app}"
Name: "{group}\{#AppName} Watcher";   Filename: "{app}\NatronAIV2-Watcher.bat"; WorkingDir: "{app}"; \
    Comment: "Run the autonomous watcher without the GUI"
Name: "{autodesktop}\{#AppName}";     Filename: "{code:LaunchTarget}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{code:LaunchTarget}"; Description: "Start {#AppName}"; \
    WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Byte-compiled engine modules are generated at runtime, so remove them too.
Type: filesandordirs; Name: "{app}\Resources\NatronAI-V2\natronai\__pycache__"
Type: filesandordirs; Name: "{app}\Resources\NatronAI-V2\__pycache__"

[Code]
var
  QueuePage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  QueuePage := CreateInputDirPage(wpSelectTasks,
    'Watch folder', 'Where should Natron AI V2 look for automation jobs?',
    'Job files dropped into the pending sub-folder are rendered automatically.' + #13#10 +
    'This can be changed later in the watcher panel.',
    False, '');
  QueuePage.Add('');
  QueuePage.Values[0] := ExpandConstant('{userdocs}\NatronAI\_queue');
end;

function QueueRoot(Param: String): String;
begin
  Result := QueuePage.Values[0];
end;

{ Prefer the compiled launcher; fall back to the .bat if it was not built. }
function LaunchTarget(Param: String): String;
begin
  if FileExists(ExpandConstant('{app}\{#AppExeName}')) then
    Result := ExpandConstant('{app}\{#AppExeName}')
  else
    Result := ExpandConstant('{app}\NatronAIV2.bat');
end;

{ Seed the watcher configuration so the queue folder is already set. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigDir, Json: String;
begin
  if CurStep = ssPostInstall then
  begin
    ConfigDir := ExpandConstant('{userappdata}\NatronAIV2');
    if not DirExists(ConfigDir) then
      ForceDirectories(ConfigDir);
    if not FileExists(ConfigDir + '\watcher.json') then
    begin
      Json :=
        '{' + #13#10 +
        '  "watcher_enabled": false,' + #13#10 +
        '  "queue_dir": "' + AddBackslash(QueuePage.Values[0]) + '",' + #13#10 +
        '  "poll_interval_sec": 1.0,' + #13#10 +
        '  "ffmpeg_path": "",' + #13#10 +
        '  "keep_png_sequence": false,' + #13#10 +
        '  "strip_pictographs": true,' + #13#10 +
        '  "recover_stale_after_sec": 21600' + #13#10 +
        '}' + #13#10;
      { Inno writes UTF-16 with SaveStringToFile only when asked; the engine
        reads UTF-8 with a BOM tolerated, and this JSON is pure ASCII. }
      StringChangeEx(Json, '\', '/', True);
      SaveStringToFile(ConfigDir + '\watcher.json', Json, False);
    end;
  end;
end;
