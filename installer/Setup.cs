using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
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
                return v != null ? (v.Major + "." + v.Minor + "." + v.Build) : "1.4.0";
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

        public static void RunInstall(string installDir, bool desktopIcon, bool autostart, Action<int, string> progress)
        {
            progress(5, "Остановка старого экземпляра…");
            string exe = Path.Combine(installDir, "DitooStudio.exe");
            if (File.Exists(exe))
            {
                try
                {
                    var p = Process.Start(new ProcessStartInfo(exe, "--exit") { UseShellExecute = false, CreateNoWindow = true });
                    if (p != null) p.WaitForExit(10000);
                }
                catch { }
                bool anySame = false;
                var stopDeadline = DateTime.UtcNow.AddSeconds(10);
                while (DateTime.UtcNow < stopDeadline)
                {
                    anySame = false;
                    foreach (var rp in Process.GetProcessesByName("DitooStudio"))
                    {
                        try
                        {
                            if (rp.MainModule != null && string.Equals(rp.MainModule.FileName, exe, StringComparison.OrdinalIgnoreCase))
                                anySame = true;
                        }
                        catch { }
                        finally { rp.Dispose(); }
                    }
                    if (!anySame) break;
                    Thread.Sleep(250);
                }
                if (anySame)
                    throw new InvalidOperationException("Закройте запущенный Ditoo Studio (значок в трее → Выход) и повторите установку.");
            }

            Directory.CreateDirectory(installDir);
            string dataDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DitooStudio", "data");
            Directory.CreateDirectory(dataDir);

            string fullDestRoot = Path.GetFullPath(installDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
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
                        string outPath = Path.GetFullPath(Path.Combine(installDir, name));
                        if (!outPath.StartsWith(fullDestRoot, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("Небезопасный путь в архиве: " + entry.FullName);
                        Directory.CreateDirectory(Path.GetDirectoryName(outPath));
                        entry.ExtractToFile(outPath, true);
                        if (done % 40 == 0 || done == total)
                        {
                            int pct = 10 + (int)(80.0 * done / total);
                            progress(pct, "Распаковка файлов (" + done + "/" + total + ")…");
                        }
                    }
                }
            }

            progress(92, "Создание ярлыков…");
            string icoPath = Path.Combine(installDir, "docs", "assets", "ditoo-studio.ico");
            string smDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Ditoo Studio");
            CreateShortcut(Path.Combine(smDir, "Ditoo Studio.lnk"), exe, installDir, icoPath);
            string uninstExe = Path.Combine(installDir, "Uninstall.exe");
            if (File.Exists(uninstExe))
                CreateShortcut(Path.Combine(smDir, "Удалить Ditoo Studio.lnk"), uninstExe, installDir, icoPath);
            if (desktopIcon)
                CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Ditoo Studio.lnk"), exe, installDir, icoPath);

            progress(96, "Регистрация приложения…");
            using (var uk = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\DitooStudio"))
            {
                uk.SetValue("DisplayName", "Ditoo Studio");
                uk.SetValue("DisplayVersion", AppVersion);
                uk.SetValue("Publisher", "Ditoo Studio");
                uk.SetValue("DisplayIcon", icoPath);
                uk.SetValue("InstallLocation", installDir);
                uk.SetValue("UninstallString", "\"" + uninstExe + "\"");
                uk.SetValue("QuietUninstallString", "\"" + uninstExe + "\" --silent");
                uk.SetValue("URLInfoAbout", "https://github.com/xardlin/ditoo-studio");
                uk.SetValue("NoModify", 1, RegistryValueKind.DWord);
                uk.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }

            using (var rk = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
            {
                if (rk != null)
                {
                    if (autostart) rk.SetValue("DitooStudio", "\"" + exe + "\" --minimized");
                    else rk.DeleteValue("DitooStudio", false);
                }
            }
            progress(100, "Готово!");
        }
    }

    public class SetupForm : Form
    {
        private readonly CheckBox _chkDesktop;
        private readonly CheckBox _chkAutostart;
        private readonly CheckBox _chkLaunch;
        private readonly ProgressBar _bar;
        private readonly Label _status;
        private readonly Button _btnInstall;
        private bool _installed;

        public SetupForm()
        {
            Text = "Установка Ditoo Studio v" + InstallCore.AppVersion;
            ClientSize = new Size(460, 310);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(18, 11, 30);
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
                Text = "Панель с темами, гифками Bratz & Sailor Moon и треем для Divoom Ditoo Pro.\nПапка: " + InstallCore.DefaultInstallDir,
                Font = new Font("Segoe UI", 9),
                ForeColor = Color.FromArgb(204, 190, 218),
                Location = new Point(26, 58),
                Size = new Size(410, 42)
            };

            _chkDesktop = new CheckBox { Text = "Создать ярлык на рабочем столе", Checked = true, Location = new Point(28, 112), Size = new Size(390, 24) };
            _chkAutostart = new CheckBox { Text = "Запускать вместе с Windows (тихо в трее)", Checked = true, Location = new Point(28, 140), Size = new Size(390, 24) };
            _chkLaunch = new CheckBox { Text = "Запустить Ditoo Studio после установки", Checked = true, Location = new Point(28, 168), Size = new Size(390, 24) };

            _bar = new ProgressBar { Location = new Point(28, 206), Size = new Size(404, 20), Minimum = 0, Maximum = 100 };
            _status = new Label { Text = "Готово к установке (права администратора не нужны)", Font = new Font("Segoe UI", 8.5f), ForeColor = Color.FromArgb(190, 178, 205), Location = new Point(28, 232), Size = new Size(404, 20) };

            _btnInstall = new Button
            {
                Text = "Установить",
                Location = new Point(292, 260),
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

        private async void OnInstallClick(object sender, EventArgs e)
        {
            if (_installed)
            {
                if (_chkLaunch.Checked)
                {
                    string exe = Path.Combine(InstallCore.DefaultInstallDir, "DitooStudio.exe");
                    if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = InstallCore.DefaultInstallDir });
                }
                Close();
                return;
            }
            _btnInstall.Enabled = false;
            _chkDesktop.Enabled = _chkAutostart.Enabled = _chkLaunch.Enabled = false;
            bool desk = _chkDesktop.Checked;
            bool auto = _chkAutostart.Checked;
            try
            {
                await Task.Run(() => InstallCore.RunInstall(InstallCore.DefaultInstallDir, desk, auto, (pct, msg) =>
                {
                    BeginInvoke((Action)(() => { _bar.Value = Math.Min(100, Math.Max(0, pct)); _status.Text = msg; }));
                }));
                _installed = true;
                _status.Text = "Установка завершена! Ваши GIF хранятся отдельно и не потеряются.";
                _btnInstall.Text = _chkLaunch.Checked ? "Запустить" : "Готово";
                _btnInstall.Enabled = true;
            }
            catch (Exception ex)
            {
                _status.Text = "Ошибка: " + ex.Message;
                _btnInstall.Enabled = true;
                MessageBox.Show("Ошибка установки:\n" + ex.Message, "Ditoo Studio Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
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
            foreach (var raw in args)
            {
                string a = raw.ToLowerInvariant();
                if (a == "--silent" || a == "/verysilent" || a == "/silent") silent = true;
                else if (a == "--no-launch") noLaunch = true;
                else if (a == "--no-autostart") autostart = false;
                else if (a == "--no-desktop") desktopIcon = false;
            }

            if (silent)
            {
                try
                {
                    InstallCore.RunInstall(InstallCore.DefaultInstallDir, desktopIcon, autostart, (pct, msg) => { });
                    if (!noLaunch)
                    {
                        string exe = Path.Combine(InstallCore.DefaultInstallDir, "DitooStudio.exe");
                        if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = InstallCore.DefaultInstallDir });
                    }
                    return 0;
                }
                catch (Exception ex)
                {
                    File.WriteAllText(Path.Combine(Path.GetTempPath(), "ditoo-setup-error.txt"), ex.ToString());
                    return 1;
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
            return 0;
        }
    }
}
