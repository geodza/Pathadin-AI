; Build with build.py. The QA variant redirects shortcuts and skips registration.
#define Product "Pathadin AI"
#ifdef Testing
  #define Programs "{app}\TestLinks\Programs"
  #define Desktop "{app}\TestLinks\Desktop"
#else
  #define Programs "{userprograms}"
  #define Desktop "{userdesktop}"
#endif

[Setup]
AppId={{182CE1C9-2406-42FD-AC38-0C4EE9BC501F}
AppName={#Product}
AppVersion={#Release}
AppVerName={#Product} {#Release}
AppPublisher=Pathadin AI
AppPublisherURL=https://github.com/geodza/Pathadin-AI
AppSupportURL=https://github.com/geodza/Pathadin-AI/issues
VersionInfoVersion={#Release}.0
VersionInfoDescription=Pathadin AI Setup
AppMutex=Local\PathadinAI.Desktop.5
CloseApplications=no
RestartApplications=no
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DefaultDirName={localappdata}\Programs\{#Product}
DisableDirPage=no
DisableProgramGroupPage=yes
DisableWelcomePage=no
ShowLanguageDialog=yes
WizardStyle=modern dynamic
WizardImageFile={#Art}\Wizard.bmp
WizardSmallImageFile={#Art}\Header.bmp
WizardImageStretch=yes
SetupIconFile={#Art}\Pathadin.ico
UninstallDisplayIcon={app}\Pathadin AI.exe
UninstallDisplayName={#Product} {#Release}
Compression=lzma2/fast
SolidCompression=yes
OutputBaseFilename=Pathadin-AI-{#Release}-Setup-x64
#ifdef Testing
CreateUninstallRegKey=no
UsePreviousAppDir=no
UsePreviousLanguage=no
UsePreviousTasks=no
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Messages]
english.WelcomeLabel1=Install [name]
english.WelcomeLabel2=[name/ver] includes the slide viewer, histology protocols and ONNX inference on the CPU.%n%nSetup works offline and installs the app for your Windows account. You can import model files after installation.%n%nFor research use only.
russian.WelcomeLabel1=Установка [name]
russian.WelcomeLabel2=В [name/ver] есть просмотр стёкол, протоколы гистологии и запуск моделей ONNX на процессоре.%n%nИнтернет для установки не требуется. Программа будет доступна в вашей учётной записи Windows. Модели можно добавить после установки.%n%nТолько для исследовательских целей.
english.FinishedLabel=Open [name] from the Start menu. It will open in your default browser.%n%nUse the icon by the clock to open the viewer, manage API settings or exit the app.
russian.FinishedLabel=Запустите [name] из меню «Пуск». Программа откроется в браузере по умолчанию.%n%nЧерез значок рядом с часами можно открыть просмотр стёкол, настроить API или выйти из программы.
english.SetupAppRunningError=Save your work, pause any analysis and exit %1 using its icon by the clock. Then click OK to continue.
russian.SetupAppRunningError=Сохраните изменения, приостановите анализ и закройте %1 через значок рядом с часами. Затем нажмите «ОК».
english.UninstallAppRunningError=Exit %1 using its icon by the clock, then click OK to continue.
russian.UninstallAppRunningError=Закройте %1 через значок рядом с часами и нажмите «ОК».

[CustomMessages]
english.Viewer=Slide viewer
russian.Viewer=Просмотр стёкол
english.Start=Launch Pathadin AI
russian.Start=Запустить Pathadin AI
english.Occupied=Choose a separate installation folder. This folder contains existing files or Pathadin AI data.
russian.Occupied=Выберите отдельную папку для установки. В этой папке уже есть файлы программы или данные Pathadin AI.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{#Programs}\Pathadin AI\Pathadin AI"; Filename: "{app}\Pathadin AI.exe"; WorkingDir: "{app}"
Name: "{#Programs}\Pathadin AI\Pathadin AI – {cm:Viewer}"; Filename: "{app}\Pathadin AI.exe"; Parameters: "--viewer"; WorkingDir: "{app}"
Name: "{#Desktop}\Pathadin AI"; Filename: "{app}\Pathadin AI.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Pathadin AI.exe"; Description: "{cm:Start}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Target, DataHome: String;
begin
  Result := True;
  if CurPageID <> wpSelectDir then Exit;
  Target := AddBackslash(ExpandFileName(WizardDirValue));
  DataHome := ExpandConstant('{localappdata}\Pathadin AI\');
  if (CompareText(Copy(Target, 1, Length(DataHome)), DataHome) = 0) or
     ((DirExists(Target + 'app') or DirExists(Target + 'runtime') or
       FileExists(Target + 'Pathadin AI.exe')) and
       not (FileExists(Target + 'Pathadin AI.exe') and FileExists(Target + 'app\desktop.py'))) then
  begin
    SuppressibleMsgBox(CustomMessage('Occupied'), mbError, MB_OK, IDOK);
    Result := False;
  end;
end;
