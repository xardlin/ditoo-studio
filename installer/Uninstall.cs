using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace DitooUninstall
{
    static class Program
    {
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

            string exe = Path.Combine(appDir, "DitooStudio.exe");
            if (File.Exists(exe))
            {
                try
                {
                    var p = Process.Start(new ProcessStartInfo(exe, "--exit") { UseShellExecute = false, CreateNoWindow = true });
                    if (p != null) p.WaitForExit(8000);
                }
                catch { }
            }
            Thread.Sleep(500);

            try
            {
                string desktopLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Ditoo Studio.lnk");
                if (File.Exists(desktopLnk)) File.Delete(desktopLnk);
            }
            catch { }

            try
            {
                string smDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Ditoo Studio");
                if (Directory.Exists(smDir)) Directory.Delete(smDir, true);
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

            // Self-delete installation directory after this process exits (safety: must end with DitooStudio)
            if (Path.GetFileName(appDir).Equals("DitooStudio", StringComparison.OrdinalIgnoreCase))
            {
                string cmdArgs = "/c ping 127.0.0.1 -n 3 >nul & rmdir /s /q \"" + appDir + "\"";
                try
                {
                    Process.Start(new ProcessStartInfo("cmd.exe", cmdArgs)
                    {
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        WindowStyle = ProcessWindowStyle.Hidden,
                        WorkingDirectory = Path.GetTempPath()
                    });
                }
                catch { }
            }

            if (!silent)
                MessageBox.Show("Ditoo Studio удалён.\nВаши GIF и настройки сохранены в %LOCALAPPDATA%\\DitooStudio\\data.", "Ditoo Studio", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
