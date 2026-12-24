using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;

namespace DitooStudio
{
    static class NativeMethods
    {
        public const int JobObjectExtendedLimitInformation = 9;
        public const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        public static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string name);

        [DllImport("kernel32.dll")]
        public static extern bool SetInformationJobObject(IntPtr hJob, int infoType, IntPtr lpJobObjectInfo, uint cbJobObjectInfoLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool CloseHandle(IntPtr hObject);

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        // Matches web UI palette: --bg #120d1b, --text #f7edf5, subtle plum border #382b46 (COLORREF = 0x00BBGGRR)
        public static void ApplyDarkTitleBar(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero) return;
            try
            {
                int dark = 1;
                int hr = DwmSetWindowAttribute(hwnd, 20, ref dark, sizeof(int));
                if (hr != 0) DwmSetWindowAttribute(hwnd, 19, ref dark, sizeof(int));
                int caption = 0x001B0D12;
                int text = 0x00F5EDF7;
                int border = 0x00462B38;
                DwmSetWindowAttribute(hwnd, 35, ref caption, sizeof(int));
                DwmSetWindowAttribute(hwnd, 36, ref text, sizeof(int));
                DwmSetWindowAttribute(hwnd, 34, ref border, sizeof(int));
            }
            catch { }
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct JOBOBJECT_BASIC_LIMIT_INFORMATION
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct IO_COUNTERS
        {
            public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
            public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        {
            public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
            public IO_COUNTERS IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        public static IntPtr CreateKillOnCloseJob()
        {
            IntPtr hJob = CreateJobObject(IntPtr.Zero, null);
            if (hJob == IntPtr.Zero) return IntPtr.Zero;
            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            int len = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
            IntPtr ptr = Marshal.AllocHGlobal(len);
            try
            {
                Marshal.StructureToPtr(info, ptr, false);
                SetInformationJobObject(hJob, JobObjectExtendedLimitInformation, ptr, (uint)len);
            }
            finally
            {
                Marshal.FreeHGlobal(ptr);
            }
            return hJob;
        }
    }

    static class Program
    {
        public static string MutexName = "DitooStudioShellMutex";
        public static string ShowEventName = "DitooStudioShowEvent";
        public static string ExitEventName = "DitooStudioExitEvent";

        private static string ComputeScopeId(string dir)
        {
            using (var sha = System.Security.Cryptography.SHA256.Create())
            {
                byte[] b = sha.ComputeHash(Encoding.UTF8.GetBytes(Path.GetFullPath(dir).TrimEnd('\\', '/').ToLowerInvariant()));
                return BitConverter.ToString(b, 0, 6).Replace("-", "");
            }
        }

        [STAThread]
        static void Main(string[] args)
        {
            bool startMinimized = false;
            bool requestExit = false;
            int preferredPort = 18787;
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i].ToLowerInvariant();
                if (a == "--minimized" || a == "--tray") startMinimized = true;
                else if (a == "--exit" || a == "--quit") requestExit = true;
                else if (a == "--port" && i + 1 < args.Length)
                {
                    int parsedPort;
                    if (int.TryParse(args[++i], out parsedPort) && parsedPort >= 1 && parsedPort <= 65535)
                        preferredPort = parsedPort;
                }
            }

            // Scope exit event to this exact installation so upgrading/uninstalling one copy never kills another.
            // Keep MutexName and ShowEventName shared because the single BLE speaker link only allows one active studio.
            string scope = ComputeScopeId(AppDomain.CurrentDomain.BaseDirectory);
            ExitEventName = "DitooStudioExit_" + scope;

            if (requestExit)
            {
                for (int i = 0; i < 10; i++)
                {
                    try
                    {
                        using (var ev = EventWaitHandle.OpenExisting(ExitEventName)) { ev.Set(); break; }
                    }
                    catch { Thread.Sleep(150); }
                }
                string ownExe = Path.GetFullPath(Application.ExecutablePath);
                int ownPid = Process.GetCurrentProcess().Id;
                for (int i = 0; i < 40; i++)
                {
                    bool running = false;
                    foreach (var p in Process.GetProcessesByName("DitooStudio"))
                    {
                        try
                        {
                            if (p.Id != ownPid && p.MainModule != null && string.Equals(Path.GetFullPath(p.MainModule.FileName), ownExe, StringComparison.OrdinalIgnoreCase))
                                running = true;
                        }
                        catch { }
                        finally { p.Dispose(); }
                    }
                    if (!running) break;
                    Thread.Sleep(200);
                }
                return;
            }

            bool isNew;
            using (var mutex = new Mutex(true, MutexName, out isNew))
            {
                if (!isNew)
                {
                    if (!startMinimized)
                    {
                        for (int i = 0; i < 15; i++)
                        {
                            try
                            {
                                using (var ev = EventWaitHandle.OpenExisting(ShowEventName)) { ev.Set(); break; }
                            }
                            catch { Thread.Sleep(150); }
                        }
                    }
                    return;
                }

                using (var showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, ShowEventName))
                using (var exitEvent = new EventWaitHandle(false, EventResetMode.AutoReset, ExitEventName))
                {
                    Application.EnableVisualStyles();
                    Application.SetCompatibleTextRenderingDefault(false);
                    Application.Run(new MainForm(startMinimized, preferredPort, showEvent, exitEvent));
                }
            }
        }
    }

    public class MainForm : Form
    {
        private readonly string _appRoot;
        private readonly string _stateRoot;
        private readonly int _preferredPort;
        private readonly NotifyIcon _tray;
        private readonly ToolStripMenuItem _autostartItem;
        private readonly Label _splashLabel;
        private readonly IntPtr _job;
        private readonly EventWaitHandle _showEvent;
        private readonly EventWaitHandle _exitEvent;
        private Task _ipcTask;
        private WebView2 _webView;
        private Process _launcherProc;
        private bool _ownsLauncher;
        private bool _jobAssigned;
        private string _serverUrl = "";
        private string _csrfToken = "";
        private bool _forceExit;
        private bool _balloonShown;
        private bool _ready;
        private readonly Icon _appIcon;

        public MainForm(bool startMinimized, int preferredPort, EventWaitHandle showEvent, EventWaitHandle exitEvent)
        {
            _preferredPort = preferredPort;
            _showEvent = showEvent;
            _exitEvent = exitEvent;
            _appRoot = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            _stateRoot = (File.Exists(Path.Combine(_appRoot, "portable.marker")) || Directory.Exists(Path.Combine(_appRoot, ".venv")))
                ? _appRoot
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DitooStudio");
            Directory.CreateDirectory(Path.Combine(_stateRoot, "state"));
            Directory.CreateDirectory(Path.Combine(_stateRoot, "logs"));

            Text = "Ditoo Studio ✨";
            Size = new Size(1160, 780);
            MinimumSize = new Size(760, 560);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(18, 13, 27);

            string icoPath = Path.Combine(_appRoot, "docs", "assets", "ditoo-studio.ico");
            _appIcon = File.Exists(icoPath) ? new Icon(icoPath) : SystemIcons.Application;
            Icon = _appIcon;

            _splashLabel = new Label
            {
                Dock = DockStyle.Fill,
                Text = "Запуск Ditoo Studio ✨\nПодключаю панель управления…",
                ForeColor = Color.FromArgb(255, 190, 224),
                BackColor = Color.FromArgb(18, 13, 27),
                Font = new Font("Segoe UI", 14, FontStyle.Regular),
                TextAlign = ContentAlignment.MiddleCenter
            };
            Controls.Add(_splashLabel);

            _job = NativeMethods.CreateKillOnCloseJob();
            StartIpcListeners();

            var menu = new ContextMenuStrip();
            var openItem = new ToolStripMenuItem("✨ Открыть Ditoo Studio", null, (s, e) => RestoreWindow());
            openItem.Font = new Font(openItem.Font, FontStyle.Bold);
            var cloudItem = new ToolStripMenuItem("🎀 Родные гифки колонки", null, (s, e) => SendApiPost("/api/hardware", "{\"kind\":\"cloud_channel\"}"));
            var mixItem = new ToolStripMenuItem("🔀 Микс тем", null, (s, e) => SendApiPost("/api/themes/mix", "{}"));
            _autostartItem = new ToolStripMenuItem("🚀 Автозапуск с Windows", null, (s, e) => ToggleAutostart());
            _autostartItem.Checked = IsAutostartEnabled();
            var exitItem = new ToolStripMenuItem("🚪 Выход", null, (s, e) => QuitApp());
            menu.Items.AddRange(new ToolStripItem[] { openItem, new ToolStripSeparator(), cloudItem, mixItem, new ToolStripSeparator(), _autostartItem, new ToolStripSeparator(), exitItem });

            _tray = new NotifyIcon
            {
                Icon = _appIcon,
                Text = "Ditoo Studio — управление Ditoo Pro",
                ContextMenuStrip = menu,
                Visible = true
            };
            _tray.DoubleClick += (s, e) => RestoreWindow();
            _tray.MouseClick += (s, e) => { if (e.Button == MouseButtons.Left) RestoreWindow(); };

            Resize += OnFormResize;
            FormClosing += OnFormClosing;
            Shown += OnFirstShown;
            if (startMinimized)
            {
                ShowInTaskbar = false;
                WindowState = FormWindowState.Minimized;
                Opacity = 0;
            }
            Task.Run(() => StartBackendAndLoad(startMinimized));
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            NativeMethods.ApplyDarkTitleBar(Handle);
        }

        private void OnFirstShown(object sender, EventArgs e)
        {
            if (Opacity == 0)
            {
                Hide();
                Opacity = 1;
                ShowInTaskbar = true;
            }
        }

        private void StartIpcListeners()
        {
            _ipcTask = Task.Run(() =>
            {
                var handles = new WaitHandle[] { _showEvent, _exitEvent };
                while (!_forceExit)
                {
                    try
                    {
                        int idx = WaitHandle.WaitAny(handles, 500);
                        if (_forceExit || IsDisposed) break;
                        if (idx == 0) BeginInvoke((Action)RestoreWindow);
                        else if (idx == 1) { BeginInvoke((Action)QuitApp); break; }
                    }
                    catch (ObjectDisposedException) { break; }
                    catch (InvalidOperationException) { break; }
                }
            });
        }

        private string ResolvePythonExe()
        {
            string rtPy = Path.Combine(_appRoot, "runtime", "python.exe");
            if (File.Exists(rtPy)) return rtPy;
            string venvPy = Path.Combine(_appRoot, ".venv", "Scripts", "python.exe");
            if (File.Exists(venvPy)) return venvPy;
            return "python.exe";
        }

        private bool TryProbeLiveServer(string candUrl)
        {
            Uri u;
            if (!Uri.TryCreate(candUrl, UriKind.Absolute, out u) || u.Scheme != "http" || u.Host != "127.0.0.1" || !string.IsNullOrEmpty(u.UserInfo))
                return false;
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(u.GetLeftPart(UriPartial.Authority) + "/api/health");
                req.Method = "GET";
                req.Timeout = 1000;
                req.ReadWriteTimeout = 1000;
                req.AllowAutoRedirect = false;
                string health;
                using (var resp = req.GetResponse())
                using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                    health = sr.ReadToEnd();
                if (health.Contains("\"ditoo-studio\"") && Regex.IsMatch(health, "\"ready\"\\s*:\\s*true"))
                {
                    string baseUrl = u.GetLeftPart(UriPartial.Authority);
                    _serverUrl = baseUrl;
                    try
                    {
                        var hreq = (HttpWebRequest)WebRequest.Create(baseUrl + "/");
                        hreq.Timeout = 1500;
                        hreq.AllowAutoRedirect = false;
                        using (var hresp = hreq.GetResponse())
                        using (var hsr = new StreamReader(hresp.GetResponseStream(), Encoding.UTF8))
                        {
                            string html = hsr.ReadToEnd();
                            var cm = Regex.Match(html, "name=\"ditoo-csrf\" content=\"([^\"]+)\"");
                            if (cm.Success) _csrfToken = cm.Groups[1].Value;
                        }
                    }
                    catch { }
                    return true;
                }
            }
            catch { }
            return false;
        }

        private bool TryAttachExisting(string runtimeFile)
        {
            try
            {
                if (File.Exists(runtimeFile))
                {
                    string txt = File.ReadAllText(runtimeFile, Encoding.UTF8);
                    var m = Regex.Match(txt, "\"url\"\\s*:\\s*\"(http://127\\.0\\.0\\.1:\\d+)\"");
                    if (m.Success && TryProbeLiveServer(m.Groups[1].Value))
                        return true;
                }
            }
            catch { }
            int basePort = (_preferredPort >= 1 && _preferredPort <= 65535) ? _preferredPort : 18787;
            int maxPort = Math.Min(65535, basePort + 9);
            for (int p = basePort; p <= maxPort; p++)
            {
                if (TryProbeLiveServer("http://127.0.0.1:" + p))
                    return true;
            }
            return false;
        }

        private void StartBackendAndLoad(bool startMinimized)
        {
            string runtimeFile = Path.Combine(_stateRoot, "state", "runtime.json");
            // Reuse an already-running Ditoo Studio backend (e.g. launched via start.bat) without killing it.
            if (TryAttachExisting(runtimeFile))
            {
                _ownsLauncher = false;
                _ready = true;
                if (!_forceExit && !IsDisposed)
                    BeginInvoke((Action)(() => InitWebViewOrFallback(startMinimized)));
                return;
            }

            string launcher = Path.Combine(_appRoot, "bootstrap", "launcher.py");
            var psi = new ProcessStartInfo
            {
                FileName = ResolvePythonExe(),
                Arguments = "-X utf8 \"" + launcher + "\" --no-browser --port " + _preferredPort,
                WorkingDirectory = _appRoot,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            psi.EnvironmentVariables["DITOO_APP_ROOT"] = _appRoot;
            psi.EnvironmentVariables["DITOO_STATE_ROOT"] = _stateRoot;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";

            try { if (File.Exists(runtimeFile)) File.Delete(runtimeFile); } catch { }

            try
            {
                _launcherProc = Process.Start(psi);
                _ownsLauncher = _launcherProc != null;
                if (_launcherProc != null && _job != IntPtr.Zero)
                    _jobAssigned = NativeMethods.AssignProcessToJobObject(_job, _launcherProc.Handle);
            }
            catch (Exception ex)
            {
                if (!_forceExit && !IsDisposed)
                    BeginInvoke((Action)(() => _splashLabel.Text = "Не удалось запустить сервер:\n" + ex.Message));
                return;
            }
            var deadline = DateTime.UtcNow.AddSeconds(30);
            DateTime? exitGrace = null;
            while (DateTime.UtcNow < deadline && !_forceExit)
            {
                try
                {
                    if (File.Exists(runtimeFile))
                    {
                        string txt = File.ReadAllText(runtimeFile, Encoding.UTF8);
                        var m = Regex.Match(txt, "\"url\"\\s*:\\s*\"(http://127\\.0\\.0\\.1:\\d+)\"");
                        if (m.Success && TryProbeLiveServer(m.Groups[1].Value))
                            break;
                    }
                }
                catch { }
                if (_launcherProc != null && _launcherProc.HasExited)
                {
                    // Another launcher may have won Local\DitooStudioInstanceMutex and is still warming up.
                    if (TryAttachExisting(runtimeFile))
                    {
                        _ownsLauncher = false;
                        break;
                    }
                    if (!exitGrace.HasValue) exitGrace = DateTime.UtcNow.AddSeconds(5);
                    else if (DateTime.UtcNow >= exitGrace.Value) break;
                }
                Thread.Sleep(350);
            }

            if (string.IsNullOrEmpty(_serverUrl))
            {
                string msg = (_launcherProc != null && _launcherProc.HasExited)
                    ? ("Сервер завершился (код " + _launcherProc.ExitCode + ").\nПроверьте logs\\server.log")
                    : "Сервер Ditoo Studio не ответил за 30 сек.\nПроверьте logs\\server.log";
                if (!_forceExit && !IsDisposed)
                    BeginInvoke((Action)(() => _splashLabel.Text = msg));
                return;
            }
            _ready = true;
            if (!_forceExit && !IsDisposed)
                BeginInvoke((Action)(() => InitWebViewOrFallback(startMinimized)));
        }

        private async void InitWebViewOrFallback(bool startMinimized)
        {
            if (_forceExit || IsDisposed) return;
            try
            {
                string udf = Path.Combine(_stateRoot, "webview2");
                Directory.CreateDirectory(udf);
                var env = await CoreWebView2Environment.CreateAsync(null, udf);
                if (_forceExit || IsDisposed) return;
                _webView = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Color.FromArgb(18, 11, 30) };
                await _webView.EnsureCoreWebView2Async(env);
                if (_forceExit || IsDisposed)
                {
                    try { _webView.Dispose(); _webView = null; } catch { }
                    return;
                }
                _webView.CoreWebView2.Settings.AreDevToolsEnabled = false;
                _webView.CoreWebView2.Settings.AreDefaultContextMenusEnabled = true;
                _webView.CoreWebView2.Settings.IsStatusBarEnabled = false;
                _webView.CoreWebView2.NewWindowRequested += (s, e) =>
                {
                    e.Handled = true;
                    OpenExternalIfSafe(e.Uri);
                };
                _webView.CoreWebView2.NavigationStarting += (s, e) =>
                {
                    if (!IsLocalAppUri(e.Uri) && !e.Uri.StartsWith("about:", StringComparison.OrdinalIgnoreCase))
                    {
                        e.Cancel = true;
                        OpenExternalIfSafe(e.Uri);
                    }
                };
                Controls.Add(_webView);
                _webView.BringToFront();
                _splashLabel.Visible = false;
                _webView.Source = new Uri(_serverUrl);
            }
            catch
            {
                _splashLabel.Text = "WebView2 Runtime не найден.\nОткрываю в окне браузера: " + _serverUrl;
                if (!startMinimized) OpenAppFallback();
            }
        }

        private bool IsLocalAppUri(string uri)
        {
            Uri target, baseUri;
            if (!Uri.TryCreate(uri, UriKind.Absolute, out target) || !Uri.TryCreate(_serverUrl, UriKind.Absolute, out baseUri))
                return false;
            return string.Equals(target.Scheme, baseUri.Scheme, StringComparison.OrdinalIgnoreCase)
                && string.Equals(target.Host, baseUri.Host, StringComparison.OrdinalIgnoreCase)
                && target.Port == baseUri.Port
                && string.IsNullOrEmpty(target.UserInfo);
        }

        private void OpenExternalIfSafe(string uri)
        {
            try
            {
                Uri parsed;
                if (Uri.TryCreate(uri, UriKind.Absolute, out parsed) && (parsed.Scheme == "https" || parsed.Scheme == "http"))
                    Process.Start(new ProcessStartInfo(parsed.AbsoluteUri) { UseShellExecute = true });
            }
            catch { }
        }

        private void OpenAppFallback()
        {
            try { Process.Start(new ProcessStartInfo("msedge.exe", "--app=" + _serverUrl) { UseShellExecute = true }); }
            catch { OpenExternalIfSafe(_serverUrl); }
        }

        private void RefreshCsrfToken()
        {
            try
            {
                using (var wc = new WebClient { Encoding = Encoding.UTF8 })
                {
                    string html = wc.DownloadString(_serverUrl + "/");
                    var cm = Regex.Match(html, "name=\"ditoo-csrf\" content=\"([^\"]+)\"");
                    if (cm.Success) _csrfToken = cm.Groups[1].Value;
                }
            }
            catch { }
        }

        private void SendApiPost(string path, string jsonBody, bool retried = false)
        {
            if (!_ready || string.IsNullOrEmpty(_serverUrl)) return;
            Task.Run(() =>
            {
                try
                {
                    var req = (HttpWebRequest)WebRequest.Create(_serverUrl + path);
                    req.Method = "POST";
                    req.ContentType = "application/json";
                    req.Timeout = 3000;
                    if (!string.IsNullOrEmpty(_csrfToken)) req.Headers["X-Ditoo-Token"] = _csrfToken;
                    byte[] bytes = Encoding.UTF8.GetBytes(jsonBody);
                    req.ContentLength = bytes.Length;
                    using (var st = req.GetRequestStream()) st.Write(bytes, 0, bytes.Length);
                    using (var resp = req.GetResponse()) { }
                }
                catch (WebException wex)
                {
                    var hr = wex.Response as HttpWebResponse;
                    if (!retried && hr != null && hr.StatusCode == HttpStatusCode.Forbidden)
                    {
                        RefreshCsrfToken();
                        SendApiPost(path, jsonBody, true);
                    }
                }
                catch { }
            });
        }

        private bool IsAutostartEnabled()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", false))
                    return key != null && key.GetValue("DitooStudio") != null;
            }
            catch { return false; }
        }

        private void ToggleAutostart()
        {
            bool enable = !_autostartItem.Checked;
            try
            {
                using (var key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
                {
                    if (key == null) return;
                    if (enable) key.SetValue("DitooStudio", "\"" + Application.ExecutablePath + "\" --minimized");
                    else key.DeleteValue("DitooStudio", false);
                }
                _autostartItem.Checked = enable;
            }
            catch { }
        }

        private void RestoreWindow()
        {
            ShowInTaskbar = true;
            Show();
            WindowState = FormWindowState.Normal;
            Activate();
            BringToFront();
        }

        private void OnFormResize(object sender, EventArgs e)
        {
            if (!_forceExit && WindowState == FormWindowState.Minimized && Visible)
            {
                Hide();
                if (!_balloonShown)
                {
                    _balloonShown = true;
                    _tray.ShowBalloonTip(2500, "Ditoo Studio ✨", "Свёрнуто в трей — клик по иконке вернёт окно.", ToolTipIcon.Info);
                }
            }
        }

        private void OnFormClosing(object sender, FormClosingEventArgs e)
        {
            if (!_forceExit && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                Hide();
                if (!_balloonShown)
                {
                    _balloonShown = true;
                    _tray.ShowBalloonTip(2500, "Ditoo Studio ✨", "Свёрнуто в трей — колонка продолжает работать. Двойной клик откроет окно.", ToolTipIcon.Info);
                }
            }
        }

        private void QuitApp()
        {
            if (_forceExit) return;
            _forceExit = true;
            try { if (_ipcTask != null && Task.CurrentId != _ipcTask.Id) _ipcTask.Wait(750); } catch { }
            try { _tray.Visible = false; _tray.Dispose(); } catch { }
            try { if (_webView != null) _webView.Dispose(); } catch { }
            try
            {
                if (_ownsLauncher && _launcherProc != null && !_launcherProc.HasExited && !_jobAssigned)
                    _launcherProc.Kill();
            }
            catch { }
            try { if (_job != IntPtr.Zero) NativeMethods.CloseHandle(_job); } catch { }
            try { if (_appIcon != null && _appIcon != SystemIcons.Application) _appIcon.Dispose(); } catch { }
            Application.Exit();
        }
    }
}
