; SPDX-License-Identifier: AGPL-3.0-only
; Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.
;
; Inno Setup script for the PDF Drawing Set installer. Build with packaging\installer.cmd, which
; first makes dist\PDF Drawing Set\ (packaging\build.cmd) and passes the version and author
; (packaging\meta.py: dset\__init__.py and pyproject.toml).
;
; Installs for the current user without asking for admin rights (the user may choose all users),
; adds a Start-menu shortcut, an optional desktop shortcut, PDF Drawing Set under "Open with" for
; .yaml files (Windows associates by the last extension only, so .dset.yaml can't have its own),
; and an uninstaller.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppAuthor
  #define AppAuthor "PDF Drawing Set"
#endif
#ifndef AppEmail
  #define AppEmail ""
#endif
#define AppName "PDF Drawing Set"
#define AppExe "PDF Drawing Set.exe"
#define ProgId "PDFDrawingSet.Project"

[Setup]
AppId={{6E2B7D4A-3C1F-4F8E-9A2D-5B7C1E9F0A31}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppAuthor}
AppContact={#AppEmail}
AppCopyright=(c) {#GetDateTimeString('yyyy', '', '')} {#AppAuthor}. AGPL-3.0
VersionInfoVersion={#AppVersion}
AppPublisherURL=https://github.com/kardamom/PDFDrawingSet
AppSupportURL=https://github.com/kardamom/PDFDrawingSet
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\LICENSE
SetupIconFile=..\dset\gui\dset.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=PDF-Drawing-Set-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "dset.drawingset.gui"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "dset.drawingset.gui"; Tasks: desktopicon

[Registry]
; "Open with" for .yaml files, without becoming their default program.
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueData: "PDF Drawing Set project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueData: """{app}\{#AppExe}"",0"
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.yaml\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".yaml"; ValueData: ""

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent
