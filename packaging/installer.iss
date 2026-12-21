; SPDX-License-Identifier: MIT
; installer.iss, from the desktop-app-style skill. Copy unchanged into <app>\packaging\.
;
; Inno Setup script. Build with packaging\installer.cmd, which makes dist\<name>\ first and passes
; every setting below (from pyproject.toml's [tool.desktop-app], through packaging\meta.py).
;
; Installs for the current user without asking for admin rights (the user may choose all users),
; adds a Start-menu shortcut, an optional desktop shortcut, optionally the app under "Open with"
; for one file type (open-with), and an uninstaller.

#ifndef AppName
  #error Build with packaging\installer.cmd
#endif
#ifndef AppAuthor
  #define AppAuthor AppName
#endif
#if ProgId == ""
  #undef ProgId
  #define ProgId StringChange(AppName, " ", "") + ".File"
#endif

[Setup]
AppId={{{#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppAuthor}
AppContact={#AppEmail}
#if AppLicence != ""
AppCopyright=(c) {#GetDateTimeString('yyyy', '', '')} {#AppAuthor}. {#AppLicence}
#else
AppCopyright=(c) {#GetDateTimeString('yyyy', '', '')} {#AppAuthor}
#endif
VersionInfoVersion={#AppVersion}
#if AppUrl != ""
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}
#endif
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
#if LicenceFile != ""
LicenseFile={#LicenceFile}
#endif
#if IconFile != ""
SetupIconFile={#IconFile}
#endif
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename={#OutBase}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#if OpenWith != ""
ChangesAssociations=yes
#endif
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"; Tasks: desktopicon

#if OpenWith != ""
[Registry]
; "Open with" for the file type, without becoming its default program.
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueData: "{#TypeName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueData: """{app}\{#AppExe}"",0"
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\{#OpenWith}\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: "{#OpenWith}"; ValueData: ""
#endif

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent
