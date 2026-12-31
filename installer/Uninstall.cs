using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace DitooUninstall
{
    static class Program
    {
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

        [STAThread]
        static void Main(string[] args)
        {
            bool silent = false;
            foreach (var a in args)
                if (a.Equals("--silent", StringComparison.OrdinalIgnoreCase) || a.Equals("/VERYSILENT", StringComparison.OrdinalIgnoreCase))
                    silent = true;

            string appDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (!silent)
            {
                var r = MessageBox.Show(
                    "Удалить Ditoo Studio с этого компьютера?\n\nВаши сохранённые GIF-файлы и настройки в %LOCALAPPDATA%\\DitooStudio\\data останутся нетронутыми.",
                    "Удаление Ditoo Studio",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question
                );
                if (r != DialogResult.Yes) return;
            }

            // 1. Validate ownership and safe paths BEFORE stopping any process or touching registry.
            string dataRoot = Path.GetFullPath(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DitooStudio")).TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
            string appFull = Path.GetFullPath(appDir).TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
            string regLoc = null;
            try
            {
                using (var uk = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\DitooStudio"))
                    if (uk != null) regLoc = uk.GetValue("InstallLocation") as string;
            }
            catch { }
            bool matchesReg = !string.IsNullOrEmpty(regLoc)
                && string.Equals(Path.GetFullPath(regLoc).TrimEnd('\\', '/') + Path.DirectorySeparatorChar, appFull, StringComparison.OrdinalIgnoreCase);
            bool regMissing = string.IsNullOrEmpty(regLoc);
            bool overlapsData = appFull.StartsWith(dataRoot, StringComparison.OrdinalIgnoreCase)
                || dataRoot.StartsWith(appFull, StringComparison.OrdinalIgnoreCase)
                || HasReparsePoint(appDir)
                || HasReparsePoint(dataRoot);
            bool hasMarker = File.Exists(Path.Combine(appDir, ".ditoo_install_marker"));
            bool isSafeOwned = hasMarker && !overlapsData && (matchesReg || regMissing);
            if (!isSafeOwned)
            {
                if (!silent)
                    MessageBox.Show("Не удалось безопасно подтвердить папку установки:\n" + appDir + "\nУдаление отменено, чтобы не затронуть ваши данные или другую копию Ditoo Studio.", "Удаление Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                Environment.ExitCode = 1;
                return;
            }

            // 2. Stop this exact installation cleanly before deleting files.
            string exe = Path.Combine(appDir, "DitooStudio.exe");
            if (File.Exists(exe))
            {
                try
                {
                    using (var p = Process.Start(new ProcessStartInfo(exe, "--exit") { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = appDir }))
                    {
                        if (p != null) p.WaitForExit(10000);
                    }
                }
                catch { }
                bool stillRunning = false;
                var stopDeadline = DateTime.UtcNow.AddSeconds(10);
                string exeFull = Path.GetFullPath(exe);
                while (DateTime.UtcNow < stopDeadline)
                {
                    stillRunning = false;
                    foreach (var rp in Process.GetProcessesByName("DitooStudio"))
                    {
                        try
                        {
                            if (rp.MainModule != null && string.Equals(Path.GetFullPath(rp.MainModule.FileName), exeFull, StringComparison.OrdinalIgnoreCase))
                                stillRunning = true;
                        }
                        catch (System.ComponentModel.Win32Exception) { stillRunning = true; }
                        catch (InvalidOperationException) { }
                        finally { rp.Dispose(); }
                    }
                    if (!stillRunning) break;
                    Thread.Sleep(250);
                }
                if (stillRunning)
                {
                    if (!silent)
                        MessageBox.Show("Не удалось остановить Ditoo Studio.\nЗакройте его в трее (правый клик → Выход) и повторите удаление.", "Удаление Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    Environment.ExitCode = 1;
                    return;
                }
            }

            // 3. Synchronously delete payload files/dirs (keep Uninstall.exe, marker, and any local data/ dir).
            string selfExe = Path.GetFullPath(Application.ExecutablePath);
            string markerPath = Path.GetFullPath(Path.Combine(appDir, ".ditoo_install_marker"));
            string localDataDir = Path.GetFullPath(Path.Combine(appDir, "data")).TrimEnd('\\', '/');
            try
            {
                foreach (string file in Directory.GetFiles(appDir))
                {
                    string fp = Path.GetFullPath(file);
                    if (string.Equals(fp, selfExe, StringComparison.OrdinalIgnoreCase)) continue;
                    if (string.Equals(fp, markerPath, StringComparison.OrdinalIgnoreCase)) continue;
                    File.Delete(fp);
                }
                foreach (string dir in Directory.GetDirectories(appDir))
                {
                    string dp = Path.GetFullPath(dir).TrimEnd('\\', '/');
                    if (string.Equals(dp, localDataDir, StringComparison.OrdinalIgnoreCase)) continue;
                    Directory.Delete(dp, true);
                }
            }
            catch (Exception dex)
            {
                if (!silent)
                    MessageBox.Show("Не удалось удалить часть файлов:\n" + dex.Message + "\nЗакройте Ditoo Studio и повторите удаление.", "Удаление Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Environment.ExitCode = 1;
                return;
            }

            // 4. Schedule self-removal of ONLY Uninstall.exe (+ empty appDir) via UTF-16LE EncodedCommand.
            int selfPid = Process.GetCurrentProcess().Id;
            string escSelf = selfExe.Replace("'", "''");
            string escDir = appDir.Replace("'", "''");
            string psScript =
                "Wait-Process -Id " + selfPid + " -ErrorAction SilentlyContinue; "
                + "Start-Sleep -Milliseconds 300; "
                + "Remove-Item -LiteralPath '" + escSelf + "' -Force -ErrorAction SilentlyContinue; "
                + "if ((Test-Path -LiteralPath '" + escDir + "') -and -not (Get-ChildItem -LiteralPath '" + escDir + "' -Force -ErrorAction SilentlyContinue)) { "
                + "Remove-Item -LiteralPath '" + escDir + "' -Force -ErrorAction SilentlyContinue }";
            string encodedCmd = Convert.ToBase64String(Encoding.Unicode.GetBytes(psScript));
            try
            {
                using (var psProc = Process.Start(new ProcessStartInfo("powershell.exe", "-NoProfile -WindowStyle Hidden -EncodedCommand " + encodedCmd)
                {
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden,
                    WorkingDirectory = Path.GetTempPath()
                }))
                {
                    if (psProc == null)
                    {
                        Environment.ExitCode = 1;
                        return;
                    }
                }
            }
            catch (Exception px)
            {
                if (!silent)
                    MessageBox.Show("Файлы программы удалены, но не удалось запустить самоудаление Uninstall.exe:\n" + px.Message, "Удаление Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                Environment.ExitCode = 1;
                return;
            }

            // 5. Remove shared Windows integration first, then delete the ownership marker last.
            if (matchesReg)
            {
                try
                {
                    string desktopLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Ditoo Studio.lnk");
                    if (File.Exists(desktopLnk)) File.Delete(desktopLnk);
                }
                catch { }
                try
                {
                    string smDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Ditoo Studio");
                    if (Directory.Exists(smDir))
                    {
                        foreach (string lnkName in new[] { "Ditoo Studio.lnk", "Удалить Ditoo Studio.lnk" })
                        {
                            string lp = Path.Combine(smDir, lnkName);
                            if (File.Exists(lp)) File.Delete(lp);
                        }
                        if (!Directory.EnumerateFileSystemEntries(smDir).Any())
                            Directory.Delete(smDir, false);
                    }
                }
                catch { }
                try
                {
                    using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
                        if (k != null) k.DeleteValue("DitooStudio", false);
                }
                catch { }
                try
                {
                    Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\DitooStudio", false);
                }
                catch { }
            }
            try { if (File.Exists(markerPath)) File.Delete(markerPath); } catch { }

            if (!silent)
                MessageBox.Show("Ditoo Studio удалён.\nВаши GIF и настройки сохранены в %LOCALAPPDATA%\\DitooStudio\\data.", "Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
