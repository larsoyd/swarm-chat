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

[Files]
Source: "..\..\dist\swarm\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\SKILL.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; a script named swarm next to swarm.exe would win in git bash
Type: files; Name: "{app}\swarm"

[Code]
function InitializeSetup(): Boolean;
begin
  // a git checkout in the skills folder belongs to the user, never install over it
  Result := not DirExists(ExpandConstant('{%USERPROFILE}\.claude\skills\swarm-chat\.git'));
  if not Result then
    SuppressibleMsgBox('swarm-chat is already a git checkout in your skills folder. Update it with git pull instead.',
      mbError, MB_OK, IDOK);
end;
