; Instalador para Windows. Uso: iscc /DVERSION=0.1.0 instalador.iss
[Setup]
AppId=sincronizar-microfonos-obs
AppName=Sincronizar micrófonos para OBS
AppVersion={#VERSION}
AppPublisher=El poderoso OBS
DefaultDirName={commonappdata}\obs-studio\plugins\sincronizar-microfonos
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
OutputDir=..\release
OutputBaseFilename=Sincronizar-microfonos-{#VERSION}-windows
WizardStyle=modern

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "..\release\RelWithDebInfo\sincronizar-microfonos\bin\64bit\*.dll"; DestDir: "{app}\bin\64bit"; Flags: ignoreversion
