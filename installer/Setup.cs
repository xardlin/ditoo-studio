using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace DitooSetup
{
    static class InstallCore
    {
        public static string DefaultInstallDir
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "DitooStudio"); }
        }

        public static string AppVersion
        {
            get
            {
                var v = Assembly.GetExecutingAssembly().GetName().Version;
                return v != null ? (v.Major + "." + v.Minor + "." + v.Build) : "1.9.0";
            }
        }

        public static void CreateShortcut(string lnkPath, string targetPath, string workDir, string iconPath, string args = "")
        {
            Directory.CreateDirectory(Path.GetDirectoryName(lnkPath));
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(t);
            try
            {
                object lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
                Type lt = lnk.GetType();
                lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { targetPath });
                lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { workDir });
                if (!string.IsNullOrEmpty(args))
                    lt.InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { args });
                if (File.Exists(iconPath))
                    lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { iconPath });
                lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
                Marshal.FinalReleaseComObject(lnk);
            }
            finally
            {
                Marshal.FinalReleaseComObject(shell);
            }
        }

        public static void WriteErrorLog(string phase, Exception ex)
        {
            string entry = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " [" + phase + "] " + ex.ToString() + Environment.NewLine;
            try
            {
                string logDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DitooStudio", "logs");
                Directory.CreateDirectory(logDir);
                File.AppendAllText(Path.Combine(logDir, "setup-error.log"), entry);
                return;
            }
            catch { }
            try
            {
                File.WriteAllText(Path.Combine(Path.GetTempPath(), "ditoo-setup-error.txt"), entry);
            }
            catch { }
        }

        private static void RetryIo(Action op, string phase)
        {
            int[] delays = new int[] { 250, 500, 800, 1200 };
            for (int i = 0; ; i++)
            {
                try
                {
                    op();
                    return;
                }
                catch (Exception ex)
                {
                    if ((ex is IOException || ex is UnauthorizedAccessException) && i < delays.Length)
                    {
                        Thread.Sleep(delays[i]);
                        continue;
                    }
                    throw new IOException("[" + phase + "] " + ex.GetType().Name + ": " + ex.Message, ex);
                }
            }
        }

        private static bool HasReparsePoint(string path)
        {
            try
            {
                string cur = Path.GetFullPath(path).TrimEnd('\\', '/');
                while (!string.IsNullOrEmpty(cur))
                {
                    if ((Directory.Exists(cur) || File.Exists(cur)) && (File.GetAttributes(cur) & FileAttributes.ReparsePoint) != 0)
                        return true;
                    string parent = Path.GetDirectoryName(cur);
                    if (string.IsNullOrEmpty(parent) || parent == cur) break;
                    cur = parent;
                }
            }
            catch { return true; }
            return false;
        }

        private const uint TOKEN_QUERY = 0x0008;
        private const int TokenIntegrityLevel = 25;
        private const uint SECURITY_MANDATORY_MEDIUM_RID = 0x2000;
        private const int ERROR_INSUFFICIENT_BUFFER = 122;

        [StructLayout(LayoutKind.Sequential)]
        private struct TOKEN_MANDATORY_LABEL
        {
            public IntPtr Sid;
            public uint Attributes;
        }

        [DllImport("kernel32.dll")]
        private static extern IntPtr GetCurrentProcess();

        [DllImport("kernel32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool CloseHandle(IntPtr hObject);

        [DllImport("advapi32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool OpenProcessToken(IntPtr ProcessHandle, uint DesiredAccess, out IntPtr TokenHandle);

        [DllImport("advapi32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool GetTokenInformation(
            IntPtr TokenHandle,
            int TokenInformationClass,
            IntPtr TokenInformation,
            uint TokenInformationLength,
            out uint ReturnLength);

        [DllImport("advapi32.dll")]
        private static extern IntPtr GetSidSubAuthorityCount(IntPtr pSid);

        [DllImport("advapi32.dll")]
        private static extern IntPtr GetSidSubAuthority(IntPtr pSid, uint nSubAuthority);

        public static bool IsLowIntegrityProcess()
        {
            IntPtr hToken = IntPtr.Zero;
            IntPtr buffer = IntPtr.Zero;
            try
            {
                if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, out hToken) || hToken == IntPtr.Zero)
                    return false;

                uint returnLength = 0;
                bool ok = GetTokenInformation(hToken, TokenIntegrityLevel, IntPtr.Zero, 0, out returnLength);
                int lastErr = Marshal.GetLastWin32Error();
                if (ok || lastErr != ERROR_INSUFFICIENT_BUFFER || returnLength == 0
                    || returnLength < (uint)Marshal.SizeOf(typeof(TOKEN_MANDATORY_LABEL))
                    || returnLength > int.MaxValue)
                    return false;

                buffer = Marshal.AllocHGlobal((int)returnLength);
                if (!GetTokenInformation(hToken, TokenIntegrityLevel, buffer, returnLength, out returnLength))
                    return false;

                TOKEN_MANDATORY_LABEL tml = (TOKEN_MANDATORY_LABEL)Marshal.PtrToStructure(buffer, typeof(TOKEN_MANDATORY_LABEL));
                if (tml.Sid == IntPtr.Zero)
                    return false;

                IntPtr countPtr = GetSidSubAuthorityCount(tml.Sid);
                if (countPtr == IntPtr.Zero)
                    return false;

                byte count = Marshal.ReadByte(countPtr);
                if (count == 0)
                    return false;

                IntPtr ridPtr = GetSidSubAuthority(tml.Sid, (uint)(count - 1));
                if (ridPtr == IntPtr.Zero)
                    return false;

                uint integrityRid = unchecked((uint)Marshal.ReadInt32(ridPtr));
                return integrityRid < SECURITY_MANDATORY_MEDIUM_RID;
            }
            catch
            {
                return false;
            }
            finally
            {
                if (buffer != IntPtr.Zero)
                    Marshal.FreeHGlobal(buffer);
                if (hToken != IntPtr.Zero)
                    CloseHandle(hToken);
            }
        }

        public static void RunInstall(string installDir, bool desktopIcon, bool autostart, Action<int, string> progress)
        {
            if (IsLowIntegrityProcess())
                throw new InvalidOperationException(
                    "Windows запустил установщик с низким уровнем целостности (Low Integrity) — "
                    + "вероятно, эта метка унаследована от папки с файлом.\n"
                    + "Скопируйте установщик в «Загрузки» или на «Рабочий стол» и запустите оттуда (или пересоберите релиз).");

            installDir = Path.GetFullPath(installDir).TrimEnd('\\', '/');
            string dataRoot = Path.GetFullPath(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DitooStudio")).TrimEnd('\\', '/');
            string instCmp = installDir + Path.DirectorySeparatorChar;
            string dataCmp = dataRoot + Path.DirectorySeparatorChar;
            if (HasReparsePoint(installDir) || HasReparsePoint(dataRoot))
                throw new InvalidOperationException("Путь установки или данных не может проходить через символьную ссылку/junction.");
            if (instCmp.StartsWith(dataCmp, StringComparison.OrdinalIgnoreCase) || dataCmp.StartsWith(instCmp, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Нельзя устанавливать программу в папку данных: " + dataRoot);
            if (Directory.Exists(installDir))
            {
                bool hasAny = Directory.EnumerateFileSystemEntries(installDir).Any();
                bool hasMarker = File.Exists(Path.Combine(installDir, ".ditoo_install_marker"));
                bool hasPortable = File.Exists(Path.Combine(installDir, "portable.marker"));
                bool hasUserDirs = Directory.Exists(Path.Combine(installDir, "data")) || Directory.Exists(Path.Combine(installDir, "state"));
                if (hasPortable || (hasUserDirs && !hasMarker))
                    throw new InvalidOperationException("В папке найдена переносимая (Portable) копия или пользовательские данные Ditoo Studio. Выберите другую папку, чтобы не потерять GIF и настройки: " + installDir);
                if (hasAny && !hasMarker)
                    throw new InvalidOperationException("Папка установки не пуста и не принадлежит Ditoo Studio: " + installDir);
            }

            string dataDir = Path.Combine(dataRoot, "data");
            if (File.Exists(dataDir))
                throw new InvalidOperationException("Путь данных занят файлом: " + dataDir);
            string parentDir = Path.GetDirectoryName(installDir);
            if (string.IsNullOrEmpty(parentDir))
                throw new InvalidOperationException("Нельзя устанавливать программу в корень диска: " + installDir);
            RetryIo(() => Directory.CreateDirectory(parentDir), "create_parent");
            string stageDir = Path.Combine(parentDir, ".ditoo_stage_" + Guid.NewGuid().ToString("N").Substring(0, 8));
            string backupDir = Path.Combine(parentDir, ".ditoo_backup_" + Guid.NewGuid().ToString("N").Substring(0, 8));
            string exe = Path.Combine(installDir, "DitooStudio.exe");
            bool hadExisting = false;
            bool backedUp = false;
            bool swapped = false;
            string phase = "stage_create";
            string warnings = "";

            try
            {
                // Stage extraction first so any disk/IO failure never corrupts the existing install
                RetryIo(() => Directory.CreateDirectory(stageDir), "stage_create");
                phase = "stage_extract";
                string fullStageRoot = Path.GetFullPath(stageDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("DitooPayload.zip"))
                {
                    if (stream == null) throw new InvalidOperationException("В установщике отсутствует архив DitooPayload.zip");
                    using (var za = new ZipArchive(stream, ZipArchiveMode.Read))
                    {
                        int total = Math.Max(1, za.Entries.Count);
                        int done = 0;
                        foreach (var entry in za.Entries)
                        {
                            done++;
                            string name = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                            if (string.IsNullOrEmpty(entry.Name)) continue;
                            string outPath = Path.GetFullPath(Path.Combine(stageDir, name));
                            if (!outPath.StartsWith(fullStageRoot, StringComparison.OrdinalIgnoreCase))
                                throw new InvalidOperationException("Небезопасный путь в архиве: " + entry.FullName);
                            Directory.CreateDirectory(Path.GetDirectoryName(outPath));
                            entry.ExtractToFile(outPath, true);
                            if (done % 40 == 0 || done == total)
                            {
                                int pct = 5 + (int)(75.0 * done / total);
                                progress(pct, "Распаковка файлов (" + done + "/" + total + ")…");
                            }
                        }
                    }
                }
                if (!File.Exists(Path.Combine(stageDir, "DitooStudio.exe")))
                    throw new InvalidOperationException("Повреждённый установщик: отсутствует DitooStudio.exe");
                File.WriteAllText(Path.Combine(stageDir, ".ditoo_install_marker"), AppVersion);

                progress(84, "Остановка старого экземпляра…");
                if (File.Exists(exe))
                {
                    try
                    {
                        using (var p = Process.Start(new ProcessStartInfo(exe, "--exit") { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = installDir }))
                        {
                            if (p != null) p.WaitForExit(10000);
                        }
                    }
                    catch { }
                    bool anySame = false;
                    var stopDeadline = DateTime.UtcNow.AddSeconds(10);
                    string exeFull = Path.GetFullPath(exe);
                    while (DateTime.UtcNow < stopDeadline)
                    {
                        anySame = false;
                        foreach (var rp in Process.GetProcessesByName("DitooStudio"))
                        {
                            try
                            {
                                if (rp.MainModule != null && string.Equals(Path.GetFullPath(rp.MainModule.FileName), exeFull, StringComparison.OrdinalIgnoreCase))
                                    anySame = true;
                            }
                            catch (System.ComponentModel.Win32Exception) { anySame = true; }
                            catch (InvalidOperationException) { }
                            finally { rp.Dispose(); }
                        }
                        if (!anySame) break;
                        Thread.Sleep(250);
                    }
                    if (anySame)
                        throw new InvalidOperationException("Закройте запущенный Ditoo Studio (значок в трее → Выход) и повторите установку.");
                }

                progress(88, "Активация новой версии…");
                hadExisting = Directory.Exists(installDir);
                if (hadExisting)
                {
                    phase = "backup_old";
                    RetryIo(() => Directory.Move(installDir, backupDir), "backup_old");
                    backedUp = true;
                }
                phase = "activate_new";
                RetryIo(() => Directory.Move(stageDir, installDir), "activate_new");
                swapped = true;
                phase = "create_data_dir";
                RetryIo(() => Directory.CreateDirectory(dataDir), "create_data_dir");

                progress(94, "Регистрация приложения…");
                phase = "registry";
                string icoPath = Path.Combine(installDir, "docs", "assets", "ditoo-studio.ico");
                string uninstExe = Path.Combine(installDir, "Uninstall.exe");
                using (var uk = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\DitooStudio"))
                {
                    uk.SetValue("DisplayName", "Ditoo Studio");
                    uk.SetValue("DisplayVersion", AppVersion);
                    uk.SetValue("Publisher", "Ditoo Studio");
                    if (File.Exists(icoPath)) uk.SetValue("DisplayIcon", icoPath);
                    uk.SetValue("InstallLocation", installDir);
                    if (File.Exists(uninstExe))
                    {
                        uk.SetValue("UninstallString", "\"" + uninstExe + "\"");
                        uk.SetValue("QuietUninstallString", "\"" + uninstExe + "\" --silent");
                    }
                    uk.SetValue("URLInfoAbout", "https://github.com/xardlin/ditoo-studio");
                    uk.SetValue("NoModify", 1, RegistryValueKind.DWord);
                    uk.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                }

                using (var rk = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
                {
                    if (rk != null)
                    {
                        if (autostart) rk.SetValue("DitooStudio", "\"" + exe + "\" --minimized");
                        else rk.DeleteValue("DitooStudio", false);
                    }
                }

                progress(97, "Создание ярлыков…");
                phase = "shortcuts";
                try
                {
                    string smDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Ditoo Studio");
                    CreateShortcut(Path.Combine(smDir, "Ditoo Studio.lnk"), exe, installDir, icoPath);
                    if (File.Exists(uninstExe))
                        CreateShortcut(Path.Combine(smDir, "Удалить Ditoo Studio.lnk"), uninstExe, installDir, icoPath);
                }
                catch (Exception sx)
                {
                    WriteErrorLog("shortcut_startmenu", sx);
                    warnings += "Не удалось создать ярлыки в меню «Пуск». ";
                }
                string deskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Ditoo Studio.lnk");
                try
                {
                    if (desktopIcon)
                        CreateShortcut(deskLnk, exe, installDir, icoPath);
                    else if (File.Exists(deskLnk))
                        File.Delete(deskLnk);
                }
                catch (Exception dx)
                {
                    WriteErrorLog("shortcut_desktop", dx);
                    warnings += "Не удалось обновить ярлык на рабочем столе. ";
                }

                if (Directory.Exists(backupDir))
                {
                    try { Directory.Delete(backupDir, true); } catch { }
                }
                progress(100, string.IsNullOrEmpty(warnings) ? "Готово!" : ("Готово! (" + warnings.Trim() + ")"));
            }
            catch (Exception origEx)
            {
                WriteErrorLog(phase, origEx);
                string rollbackNote = "";
                if (swapped)
                {
                    string failedDir = stageDir + "_failed";
                    try
                    {
                        if (Directory.Exists(installDir))
                            RetryIo(() => Directory.Move(installDir, failedDir), "rollback_vacate");
                    }
                    catch (Exception rx)
                    {
                        rollbackNote = "\nНе удалось освободить папку для отката: " + rx.Message + (backedUp ? ("\nСтарая версия сохранена в: " + backupDir) : "");
                    }
                    if (backedUp && Directory.Exists(backupDir) && !Directory.Exists(installDir))
                    {
                        try
                        {
                            RetryIo(() => Directory.Move(backupDir, installDir), "rollback_restore");
                            try { if (Directory.Exists(failedDir)) Directory.Delete(failedDir, true); } catch { }
                        }
                        catch (Exception rx)
                        {
                            rollbackNote = "\nНе удалось восстановить старую версию (" + rx.Message + "). Резервная копия: " + backupDir;
                        }
                    }
                    else if (!hadExisting && Directory.Exists(failedDir))
                    {
                        try { Directory.Delete(failedDir, true); } catch { }
                    }
                }
                else if (backedUp && Directory.Exists(backupDir) && !Directory.Exists(installDir))
                {
                    try { RetryIo(() => Directory.Move(backupDir, installDir), "rollback_restore"); }
                    catch (Exception rx)
                    {
                        rollbackNote = "\nНе удалось восстановить старую версию (" + rx.Message + "). Резервная копия: " + backupDir;
                    }
                }
                if (!string.IsNullOrEmpty(rollbackNote))
                    throw new IOException(origEx.Message + rollbackNote, origEx);
                throw;
            }
            finally
            {
                if (Directory.Exists(stageDir))
                {
                    try { Directory.Delete(stageDir, true); } catch { }
                }
            }
        }
    }

    public class SetupForm : Form
    {
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        private static void ApplyDarkTitleBar(IntPtr hwnd)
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

        private readonly string _installDir;
        private readonly CheckBox _chkDesktop;
        private readonly CheckBox _chkAutostart;
        private readonly CheckBox _chkLaunch;
        private readonly ProgressBar _bar;
        private readonly Label _status;
        private readonly Button _btnInstall;
        private bool _installing;
        public bool Installed { get; private set; }

        public SetupForm(string installDir, bool desktopIcon, bool autostart, bool launchAfter)
        {
            _installDir = Path.GetFullPath(installDir);
            Text = "Установка Ditoo Studio v" + InstallCore.AppVersion;
            ClientSize = new Size(460, 326);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(18, 13, 27);
            ForeColor = Color.FromArgb(245, 232, 248);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            var title = new Label
            {
                Text = "Ditoo Studio ✨  v" + InstallCore.AppVersion,
                Font = new Font("Segoe UI", 16, FontStyle.Bold),
                ForeColor = Color.FromArgb(255, 138, 200),
                Location = new Point(24, 20),
                Size = new Size(412, 34)
            };
            var sub = new Label
            {
                Text = "Панель с темами, гифками Bratz & Sailor Moon и треем для Divoom Ditoo Pro.\nПапка: " + _installDir,
                UseMnemonic = false,
                Font = new Font("Segoe UI", 9),
                ForeColor = Color.FromArgb(204, 190, 218),
                Location = new Point(26, 56),
                Size = new Size(410, 56)
            };

            _chkDesktop = new CheckBox { Text = "Создать ярлык на рабочем столе", Checked = desktopIcon, Location = new Point(28, 122), Size = new Size(390, 24) };
            _chkAutostart = new CheckBox { Text = "Запускать вместе с Windows (тихо в трее)", Checked = autostart, Location = new Point(28, 150), Size = new Size(390, 24) };
            _chkLaunch = new CheckBox { Text = "Запустить Ditoo Studio после установки", Checked = launchAfter, Location = new Point(28, 178), Size = new Size(390, 24) };

            _bar = new ProgressBar { Location = new Point(28, 218), Size = new Size(404, 20), Minimum = 0, Maximum = 100 };
            _status = new Label { Text = "Готово к установке (права администратора не нужны)", Font = new Font("Segoe UI", 8.5f), ForeColor = Color.FromArgb(190, 178, 205), Location = new Point(28, 244), Size = new Size(404, 22) };

            _btnInstall = new Button
            {
                Text = "Установить",
                Location = new Point(292, 274),
                Size = new Size(140, 34),
                BackColor = Color.FromArgb(255, 102, 178),
                ForeColor = Color.FromArgb(20, 10, 30),
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI", 10, FontStyle.Bold)
            };
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.Click += OnInstallClick;

            Controls.AddRange(new Control[] { title, sub, _chkDesktop, _chkAutostart, _chkLaunch, _bar, _status, _btnInstall });
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            ApplyDarkTitleBar(Handle);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (_installing && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                return;
            }
            base.OnFormClosing(e);
        }

        private async void OnInstallClick(object sender, EventArgs e)
        {
            if (Installed)
            {
                if (_chkLaunch.Checked)
                {
                    try
                    {
                        string exe = Path.Combine(_installDir, "DitooStudio.exe");
                        if (File.Exists(exe))
                        {
                            using (var lp = Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = _installDir })) { }
                        }
                    }
                    catch (Exception lex)
                    {
                        MessageBox.Show("Установка завершена, но не удалось автоматически запустить приложение:\n" + lex.Message, "Ditoo Studio Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    }
                }
                Close();
                return;
            }
            _installing = true;
            _btnInstall.Enabled = false;
            _chkDesktop.Enabled = _chkAutostart.Enabled = _chkLaunch.Enabled = false;
            bool desk = _chkDesktop.Checked;
            bool auto = _chkAutostart.Checked;
            try
            {
                await Task.Run(() => InstallCore.RunInstall(_installDir, desk, auto, (pct, msg) =>
                {
                    if (!IsDisposed)
                        BeginInvoke((Action)(() => { _bar.Value = Math.Min(100, Math.Max(0, pct)); _status.Text = msg; }));
                }));
                Installed = true;
                _status.Text = "Установка завершена! Ваши GIF хранятся отдельно и не потеряются.";
                _chkLaunch.Enabled = true;
                _btnInstall.Text = _chkLaunch.Checked ? "Запустить" : "Готово";
                _btnInstall.Enabled = true;
            }
            catch (Exception ex)
            {
                _status.Text = "Ошибка: " + ex.Message;
                _chkDesktop.Enabled = _chkAutostart.Enabled = _chkLaunch.Enabled = true;
                _btnInstall.Enabled = true;
                MessageBox.Show("Ошибка установки:\n" + ex.Message + "\n\nЛог: %LOCALAPPDATA%\\DitooStudio\\logs\\setup-error.log", "Ditoo Studio Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            finally
            {
                _installing = false;
            }
        }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            bool silent = false;
            bool noLaunch = false;
            bool autostart = true;
            bool desktopIcon = true;
            string customDir = InstallCore.DefaultInstallDir;
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i].ToLowerInvariant();
                if (a == "--silent" || a == "/verysilent" || a == "/silent") silent = true;
                else if (a == "--no-launch") noLaunch = true;
                else if (a == "--no-autostart") autostart = false;
                else if (a == "--no-desktop") desktopIcon = false;
                else if (a == "--dir" && i + 1 < args.Length) customDir = args[++i];
            }
            customDir = Path.GetFullPath(customDir);

            if (silent)
            {
                try
                {
                    InstallCore.RunInstall(customDir, desktopIcon, autostart, (pct, msg) => { });
                    if (!noLaunch)
                    {
                        string exe = Path.Combine(customDir, "DitooStudio.exe");
                        if (File.Exists(exe))
                        {
                            using (var lp = Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = customDir })) { }
                        }
                    }
                    return 0;
                }
                catch (Exception ex)
                {
                    try { Console.Error.WriteLine(ex.ToString()); } catch { }
                    try { File.WriteAllText(Path.Combine(Path.GetTempPath(), "ditoo-setup-error.txt"), ex.ToString()); } catch { }
                    return 1;
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var form = new SetupForm(customDir, desktopIcon, autostart, !noLaunch);
            Application.Run(form);
            return form.Installed ? 0 : 1;
        }
    }
}
