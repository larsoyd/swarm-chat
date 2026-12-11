; per-user install into the Claude Code skills folder, so agents call the same path as on linux
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6C1F3B0E-2D57-4E7A-9B1C-5A0D3E8F4C21}
AppName=swarm-chat
AppVersion={#AppVersion}
AppPublisher=larsoyd
AppPublisherURL=https://github.com/larsoyd/swarm-chat
DefaultDirName={%USERPROFILE}\.claude\skills\swarm-chat
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=swarm-chat-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=swarm-chat {#AppVersion}
SetupLogging=yes
SetupIconFile=..\..\build\swarm.ico
UninstallDisplayIcon={app}\swarm.exe

[Files]
Source: "..\..\dist\swarm\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\SKILL.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; a script named swarm next to swarm.exe would win in git bash
Type: files; Name: "{app}\swarm"

[Code]
function ClaudeFound(): Boolean;
var
  Path: String;
begin
  Path := GetEnv('PATH');
  Result := (FileSearch('claude.exe', Path) <> '') or (FileSearch('claude.cmd', Path) <> '')
    or FileExists(ExpandConstant('{%USERPROFILE}\.local\bin\claude.exe'))
    or DirExists(ExpandConstant('{%USERPROFILE}\.claude'));
end;

function InitializeSetup(): Boolean;
var
  Found: Boolean;
begin
  // a git checkout in the skills folder belongs to the user, never install over it
  Result := not DirExists(ExpandConstant('{%USERPROFILE}\.claude\skills\swarm-chat\.git'));
  if not Result then begin
    SuppressibleMsgBox('swarm-chat is already a git checkout in your skills folder. Update it with git pull instead.',
      mbError, MB_OK, IDOK);
    Exit;
  end;
  Found := ClaudeFound();
  Log('claude code found=' + IntToStr(Ord(Found)));
  if not Found then
    Result := SuppressibleMsgBox('Claude Code was not found. swarm-chat is a Claude Code skill and needs it to run.'
      + #13#10#13#10 + 'Install Claude Code from https://code.claude.com/docs/en/setup'
      + #13#10#13#10 + 'Install swarm-chat anyway?', mbConfirmation, MB_YESNO, IDYES) = IDYES;
end;
