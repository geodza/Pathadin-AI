; Build using ISCC 7 with --define=Stage=<the extracted Pathadin Workspace folder>.
#ifndef Stage
  #error Stage must point to the extracted Pathadin Workspace directory
#endif
#if !FileExists(Stage + "\Pathadin Workspace.exe") || !FileExists(Stage + "\runtime\pythonw.exe") || !FileExists(Stage + "\app\desktop_main.py") || !FileExists(Stage + "\app\object_count.py")
  #error Stage is not the Pathadin Workspace desktop payload
#endif
#define Product "Pathadin Workspace"
#define Title "Pathadin Workspace 0.5.1"
#define Art SourcePath + "art\"
#define Example Stage + "\app\ready_models\testisai-pyramid-9\"
#if FileExists(Example + "model.onnx")
  #if !FileExists(Example + "NOTICE.txt") || !FileExists(Example + "LICENSE-Lunit.txt") || !FileExists(Example + "recipe.json") || !FileExists(Example + "model.sha256")
    #error The bundled research model requires its licence, notice, recipe and checksum
  #endif
  #define IncludeExample
#endif

#ifdef Testing
  #ifndef Scratch
    #error Testing requires a separate absolute Scratch directory
  #endif
  #define InstallHome Scratch + "\User\Programs\Pathadin Workspace 0.5.1"
  #define Programs Scratch + "\User\TestLinks\Programs"
  #define Desktop Scratch + "\User\TestLinks\Desktop"
#else
  #define InstallHome "{localappdata}\Programs\Pathadin Workspace 0.5.1"
  #define Programs "{userprograms}"
  #define Desktop "{userdesktop}"
#endif

[Setup]
#ifdef Testing
AppId={{D0DEF7D2-727E-4C0D-8DEA-878B82EF910D}
SetupMutex=Local\PathadinWorkspaceSetupQA.051
CreateUninstallRegKey=no
OutputBaseFilename=Workspace-QA
#else
AppId={{2143DAB9-66BF-49B4-9297-F9BCBA8804EC}
SetupMutex=Local\PathadinWorkspaceSetup.051
OutputBaseFilename=Pathadin-Research-0.5.1-Setup-x64
#endif
AppName={#Product}
AppVersion=0.5.1
AppVerName={#Title}
AppPublisher=Pathadin AI
VersionInfoVersion=0.5.1.0
VersionInfoDescription=Pathadin Research 0.5.1 offline setup
#ifdef IncludeExample
InfoBeforeFile={#Example}NOTICE.txt
#endif
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
PrivilegesRequired=lowest
CloseApplications=no
RestartApplications=no
ChangesAssociations=no
ChangesEnvironment=no
AlwaysRestart=no
DefaultDirName={#InstallHome}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
UsePreviousAppDir=no
UsePreviousGroup=no
UsePreviousLanguage=no
UsePreviousSetupType=no
UsePreviousTasks=no
UsePreviousUserInfo=no
AllowUNCPath=no
LanguageDetectionMethod=none
ShowLanguageDialog=yes
WizardStyle=modern dynamic
WizardImageFile={#Art}Wizard.bmp
WizardSmallImageFile={#Art}Header.bmp
WizardImageStretch=yes
SetupIconFile={#Art}Pathadin.ico
UninstallDisplayIcon={app}\Pathadin Workspace.exe
UninstallDisplayName={#Title}
UninstallFilesDir={app}\.setup
Compression=lzma2/fast
SolidCompression=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Messages]
english.WelcomeLabel2=Install [name/ver] offline for your Windows account. The application opens in its own desktop window.%n%nYour slides, models and earlier Pathadin installations stay in place. Setup will not start the app.%n%nFor research use only.
russian.WelcomeLabel2=Установка [name/ver] для текущей учётной записи Windows без подключения к интернету. Приложение работает в отдельном окне.%n%nУстановщик сохранит ваши стёкла, модели и предыдущие версии Pathadin. Приложение не запустится автоматически.%n%nТолько для исследований.
german.WelcomeLabel2=[name/ver] wird offline für Ihr Windows-Konto installiert. Die Anwendung öffnet sich in einem eigenen Fenster.%n%nIhre Objektträger, Modelle und früheren Pathadin-Installationen bleiben erhalten. Die Anwendung startet nicht automatisch.%n%nNur für Forschungszwecke.
french.WelcomeLabel2=Installez [name/ver] hors ligne pour votre compte Windows. L’application s’ouvre dans sa propre fenêtre.%n%nVos lames, modèles et versions précédentes de Pathadin restent en place. L’application ne sera pas lancée automatiquement.%n%nRéservé à la recherche.
spanish.WelcomeLabel2=Instale [name/ver] sin conexión para su cuenta de Windows. La aplicación se abre en una ventana propia.%n%nSe conservan las láminas, los modelos y las versiones anteriores de Pathadin. La aplicación no se iniciará automáticamente.%n%nSolo para investigación.
italian.WelcomeLabel2=Installa [name/ver] offline per il tuo account Windows. L’applicazione si apre in una finestra dedicata.%n%nI vetrini, i modelli e le versioni precedenti di Pathadin rimangono invariati. L’applicazione non si avvia automaticamente.%n%nSolo per la ricerca.

[CustomMessages]
english.Occupied=The installation folder already exists or is unavailable. Setup has left your files in place. Use the portable ZIP or remove this version through Windows Settings before reinstalling.
russian.Occupied=Папка установки уже существует или недоступна. Ваши файлы сохранены. Используйте переносной ZIP-архив или удалите эту версию в параметрах Windows перед повторной установкой.
german.Occupied=Der Installationsordner ist bereits vorhanden oder nicht verfügbar. Ihre Dateien bleiben erhalten. Verwenden Sie das portable ZIP-Archiv oder deinstallieren Sie diese Version vor der Neuinstallation in den Windows-Einstellungen.
french.Occupied=Le dossier d’installation existe déjà ou est indisponible. Vos fichiers sont conservés. Utilisez l’archive ZIP portable ou désinstallez cette version dans les paramètres Windows avant de la réinstaller.
spanish.Occupied=La carpeta de instalación ya existe o no está disponible. Se han conservado los archivos. Utilice el ZIP portátil o desinstale esta versión desde Configuración de Windows antes de volver a instalarla.
italian.Occupied=La cartella di installazione esiste già o non è disponibile. I file sono stati conservati. Usa il file ZIP portatile o disinstalla questa versione dalle impostazioni di Windows prima di reinstallarla.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist

[Icons]
Name: "{#Programs}\{#Title}"; Filename: "{app}\Pathadin Workspace.exe"; WorkingDir: "{app}"; Check: CanCreateLink('{#Programs}\{#Title}')
Name: "{#Desktop}\{#Title}"; Filename: "{app}\Pathadin Workspace.exe"; WorkingDir: "{app}"; Tasks: desktopicon; Check: CanCreateLink('{#Desktop}\{#Title}')

[Code]
function DriveKind(Root: String): Integer;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function LocalFolder(const Name: String): Boolean;
var
  Kind: Integer;
begin
  Result := False;
  if (Length(Name) < 3) or (Name[2] <> ':') or (Name[3] <> '\') then Exit;
  Kind := DriveKind(Copy(Name, 1, 3));
  Result := (Kind = 2) or (Kind = 3);
end;

function CanCreateLink(const Name: String): Boolean;
var
  Base: String;
begin
  Base := ExpandConstant(Name);
  Result := False;
  if not LocalFolder(Base) then Exit;
  Result := not (FileExists(Base + '.lnk') or FileExists(Base + '.url') or
    FileExists(Base + '.exe') or FileExists(Base) or DirExists(Base) or DirExists(Base + '.lnk'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target: String;
begin
  Target := RemoveBackslashUnlessRoot(ExpandFileName(ExpandConstant('{app}')));
  Result := CustomMessage('Occupied');
  if CompareText(Target, ExpandFileName(ExpandConstant('{#InstallHome}'))) <> 0 then Exit;
  if not LocalFolder(Target) then Exit;
  if DirExists(Target) or FileExists(Target) then Exit;
  Result := '';
end;
