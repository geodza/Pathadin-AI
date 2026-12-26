// Pathadin AI Windows tray launcher. Requires only the Windows .NET Framework.
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Reflection;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Pathadin AI")]
[assembly: AssemblyProduct("Pathadin AI")]
[assembly: AssemblyDescription("Pathadin AI desktop launcher")]
[assembly: AssemblyVersion("5.2.1.0")]
[assembly: AssemblyFileVersion("5.2.1.0")]

internal static class Pathadin {
    private const string Title = "Pathadin AI";
    private const string Instance = @"Local\PathadinAI.Desktop.5";
    private static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    private static readonly string App = Path.Combine(Root, "app");
    private static readonly string Home = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA")
        ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Title);
    private static readonly bool Russian = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ru";
    private const int MaxCommand = 180000;
    private static readonly SecurityIdentifier User = WindowsIdentity.GetCurrent().User;
    private static readonly string Mailbox = Instance + "." + User.Value;
    private static readonly ConcurrentQueue<string> Inbox = new ConcurrentQueue<string>();

    private static string T(string ru, string en) { return Russian ? ru : en; }
    private static void Warn(string message) {
        MessageBox.Show(message, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }

    private static Process StartServer(bool test) {
        var info = new ProcessStartInfo {
            FileName = Path.Combine(Root, "runtime", "python.exe"),
            Arguments = "-u -B desktop.py" + (test ? " --self-test" : ""),
            WorkingDirectory = App,
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
        };
        // Ignore system or developer Python settings. Keep all private data outside the installation.
        foreach (string key in new[] {"PYTHONHOME","PYTHONPATH","PYTHON_DOTENV_DISABLED","VIRTUAL_ENV"})
            info.EnvironmentVariables.Remove(key);
        info.EnvironmentVariables["LOCALAPPDATA"] = Path.GetDirectoryName(Home);
        info.EnvironmentVariables["PATHADINAI_DATA"] = Path.Combine(Home, "data");
        var child = new Process { StartInfo = info };
        child.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) {
            if (e.Data == "READY" || e.Data == "OPEN_FAILED") Inbox.Enqueue(e.Data);
        };
        // Drain output privately. It can contain local paths and provider errors.
        child.ErrorDataReceived += delegate {};
        child.Start();
        child.StandardInput.AutoFlush = true;
        child.BeginOutputReadLine();
        child.BeginErrorReadLine();
        return child;
    }

    private static bool Valid(string cmd) {
        return cmd != null && (cmd == "viewer" || cmd == "protocols" ||
            (cmd.StartsWith("slide ", StringComparison.Ordinal) && cmd.Length <= MaxCommand));
    }

    private static MemoryMappedFile OpenMailbox() {
        // Keep the Windows logon DACL (including restricted tokens) and verify ownership.
        using (var created = MemoryMappedFile.CreateOrOpen(Mailbox, MaxCommand + 4)) {
            var memory = MemoryMappedFile.OpenExisting(Mailbox,
                MemoryMappedFileRights.ReadWrite | MemoryMappedFileRights.ReadPermissions);
            if (User.Equals(memory.GetAccessControl().GetOwner(typeof(SecurityIdentifier)))) return memory;
            memory.Dispose();
            throw new UnauthorizedAccessException();
        }
    }

    private static void Listen() {
        using (var memory = OpenMailbox())
        using (var view = memory.CreateViewAccessor())
        using (var sent = new EventWaitHandle(false, EventResetMode.AutoReset, Mailbox + ".Sent"))
        using (var received = new EventWaitHandle(false, EventResetMode.AutoReset, Mailbox + ".Received")) {
            while (sent.WaitOne()) {
                int count = view.ReadInt32(0);
                if (count < 1 || count > MaxCommand) continue;
                var bytes = new byte[count];
                view.ReadArray(4, bytes, 0, count);
                view.Write(0, 0);
                view.WriteArray(4, new byte[count], 0, count);
                var cmd = Encoding.ASCII.GetString(bytes);
                if (Valid(cmd)) Inbox.Enqueue(cmd);
                received.Set();
            }
        }
    }

    private static void Forward(string cmd) {
        using (var gate = new Mutex(false, Mailbox + ".Write"))
        using (var memory = OpenMailbox())
        using (var view = memory.CreateViewAccessor())
        using (var sent = new EventWaitHandle(false, EventResetMode.AutoReset, Mailbox + ".Sent"))
        using (var received = new EventWaitHandle(false, EventResetMode.AutoReset, Mailbox + ".Received")) {
            // Serialize simultaneous shortcut activations until the tray has queued each one.
            if (!gate.WaitOne(5000)) throw new TimeoutException();
            try {
                received.Reset();
                var bytes = Encoding.ASCII.GetBytes(cmd);
                view.Write(0, bytes.Length);
                view.WriteArray(4, bytes, 0, bytes.Length);
                sent.Set();
                if (!received.WaitOne(5000)) throw new TimeoutException();
            } finally { gate.ReleaseMutex(); }
        }
    }

    private static void ShowData(bool settings) {
        try {
            var data = Path.Combine(Home, "data");
            Directory.CreateDirectory(data);
            if (settings) {
                var file = Path.Combine(Home, ".env");
                if (!File.Exists(file)) File.Copy(Path.Combine(App, ".env.example"), file);
                Process.Start(Path.Combine(Environment.SystemDirectory, "notepad.exe"), "\"" + file + "\"");
            } else {
                Process.Start(new ProcessStartInfo(data) { UseShellExecute = true });
            }
        } catch (Exception) {
            Warn(T("Не удалось открыть папку данных или файл настроек.", "Could not open the data folder or settings file."));
        }
    }

    private static int RunTray(string first) {
        Inbox.Enqueue(first);
        new Thread(delegate() {
            try { Listen(); }
            // Secondary launches report a timeout. Keep the primary session running.
            catch (IOException) {}
            catch (UnauthorizedAccessException) {}
        }) { IsBackground = true }.Start();
        using (var child = StartServer(false))
        using (var icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath))
        using (var tray = new NotifyIcon())
        using (var menu = new ContextMenuStrip())
        using (var timer = new System.Windows.Forms.Timer()) {
            bool ready = false, closing = false;
            var queue = new System.Collections.Generic.Queue<string>();
            tray.Icon = icon;
            tray.Text = T("Pathadin AI · Запуск…", "Pathadin AI · Starting…");
            tray.DoubleClick += delegate { Inbox.Enqueue("protocols"); };
            menu.Items.Add(T("Открыть протоколы H&E", "Open H&E protocols").Replace("&","&&"),
                null, delegate { Inbox.Enqueue("protocols"); });
            menu.Items.Add(T("Просмотр стёкол", "Slide viewer"), null, delegate { Inbox.Enqueue("viewer"); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(T("Папка данных", "Data folder"), null, delegate { ShowData(false); });
            menu.Items.Add(T("Настройки API (.env)", "API settings (.env)"), null, delegate { ShowData(true); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(T("Выйти из Pathadin AI", "Exit Pathadin AI"), null, delegate {
                var prompt = T("Закрыть Pathadin AI? Текущие задания прервутся. Сначала сохраните правки и приостановите анализ.",
                               "Exit Pathadin AI? Running jobs will stop. Save edits and pause active work first.");
                if (MessageBox.Show(prompt, Title, MessageBoxButtons.YesNo, MessageBoxIcon.Warning,
                                    MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                closing = true;
                menu.Enabled = false;
                tray.Text = T("Pathadin AI · Завершение…", "Pathadin AI · Shutting down…");
                try { child.StandardInput.Close(); } catch (IOException) {}
            });
            tray.ContextMenuStrip = menu;
            tray.Visible = true;
            tray.ShowBalloonTip(3000, Title, T("Запускаем локальный сервер. Страница откроется в браузере.",
                "Starting your local server. Pathadin will open in the browser."), ToolTipIcon.Info);
            timer.Interval = 200;
            timer.Tick += delegate {
                if (child.HasExited) { Application.ExitThread(); return; }
                if (closing) return;
                string msg;
                while (Inbox.TryDequeue(out msg)) {
                    if (msg == "READY") { ready = true; tray.Text = Title; }
                    else if (msg == "OPEN_FAILED") Warn(T("Не удалось открыть окно браузера. Проверьте браузер по умолчанию.",
                                                          "Unable to open the browser. Check your default browser settings."));
                    else if (Valid(msg)) queue.Enqueue(msg);
                }
                try {
                    while (ready && queue.Count > 0) child.StandardInput.WriteLine(queue.Dequeue());
                } catch (IOException) { Application.ExitThread(); }
            };
            timer.Start();
            try { Application.Run(); }
            finally {
                timer.Stop();
                tray.Visible = false;
                if (!child.HasExited && !closing) child.StandardInput.Close();
            }
            if (!child.HasExited) child.WaitForExit();
            if (!closing) {
                string problem = child.ExitCode == 19 ?
                    T("Не удалось заблокировать папку данных. Проверьте, не запущена ли другая копия Pathadin AI.",
                      "Cannot lock the data folder. Check whether another copy of Pathadin AI is running.") :
                    child.ExitCode == 13 ?
                    T("Нет доступа к папке данных. Проверьте права на запись.", "Check write access to your data folder.") :
                    T("Локальный сервер остановлен. Перезапустите Pathadin AI. Если ошибка повторится, переустановите приложение.",
                      "The local server stopped. Restart Pathadin AI. If the problem persists, reinstall the application.");
                Warn(problem + " (" + child.ExitCode + ")");
            }
            return child.ExitCode;
        }
    }

    [STAThread]
    public static int Main(string[] args) {
        bool test = args.Length == 1 && args[0] == "--self-test";
        try {
            if (test) {
                using (var child = StartServer(true)) {
                    if (!child.WaitForExit(120000)) { child.Kill(); return 18; }
                    return child.ExitCode;
                }
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string cmd = "protocols";
            if (args.Length == 1) {
                if (args[0] == "--viewer") cmd = "viewer";
                else if (File.Exists(args[0]))
                    cmd = "slide " + Convert.ToBase64String(Encoding.UTF8.GetBytes(Path.GetFullPath(args[0])));
                else {
                    Warn(T("Выбранный файл недоступен. Откройте стекло из приложения.",
                           "The selected file is unavailable. Use the slide picker to try again."));
                    cmd = "viewer";
                }
            }
            bool first;
            using (var mutex = new Mutex(true, Instance, out first)) {
                if (!first) {
                    try { Forward(cmd); }
                    catch (Exception) {
                        Warn(T("Приложение уже запускается или завершается. Повторите попытку через несколько секунд.",
                               "Pathadin is starting or shutting down. Try again in a few seconds."));
                        return 19;
                    }
                    return 0;
                }
                try { return RunTray(cmd); }
                finally { mutex.ReleaseMutex(); }
            }
        } catch (Exception) {
            if (!test) Warn(T("Не удалось запустить Pathadin AI. Проверьте установку приложения.",
                              "Could not start Pathadin AI. Check the installation."));
            return 12;
        }
    }
}
