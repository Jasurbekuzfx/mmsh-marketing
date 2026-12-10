; Inno Setup Script for FREIGHT INTELLIGENCE PRO (Windows 10/11 64-bit)
; Build with: iscc installer\FreightIntelligencePro.iss

#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif

#ifndef MyAppPublisher
  #define MyAppPublisher "MMSH"
#endif

#ifndef MyAppURL
  #define MyAppURL "https://example.com/mmsh-freight-intelligence-pro"
#endif

#define MyAppName "MMSH FREIGHT INTELLIGENCE PRO"
#define MyAppExeName "MMSH_Freight_Intelligence_Pro.exe"

[Setup]
AppId={{8E4A1B32-7C9D-4F2A-9D5E-1A2B3C4D5E6F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\MMSH_Freight_Intelligence_Pro
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=no
DisableDirPage=no
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\icons\freight_intelligence.ico
WizardSmallImageFile=..\assets\icons\mmsh_wizard_small.bmp
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=..\Installer
OutputBaseFilename=MMSH_Freight_Intelligence_Pro_Setup
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; One-folder PyInstaller output
Source: "..\dist\MMSH_Freight_Intelligence_Pro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icons\freight_intelligence.ico"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icons\freight_intelligence.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: string;
  Choice: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\FreightIntelligencePro');
    if DirExists(DataDir) then
    begin
      Choice := MsgBox(
        'Do you also want to delete your FREIGHT INTELLIGENCE PRO user data?' + #13#10 + #13#10 +
        'Location: ' + DataDir + #13#10 +
        '(Includes SQLite database, encrypted Telegram sessions, encryption keys, settings, and logs.)' + #13#10 + #13#10 +
        'Select NO to preserve your data for future upgrades or reinstallation.',
        mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2
      );
      if Choice = IDYES then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
