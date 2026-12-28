using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Pathadin Workspace")]
[assembly: AssemblyProduct("Pathadin AI • Research workspace")]
[assembly: AssemblyVersion("0.5.0.0")]

static class Launch {
    [STAThread]
    static int Main(string[] args) {
        bool test = args.Length == 1 && args[0] == "--self-test";
        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
#if WORKSTATION
            // This local build is adjacent to the portable folder and the prepared development tree.
            string work = Path.GetFullPath(Path.Combine(root, @"..\..\work"));
            string python = Path.Combine(work, @"pathadin-env\Scripts\pythonw.exe");
            string app = Path.Combine(root, @"Pathadin Workspace\app");
#else
            string python = Path.Combine(root, "runtime", "pythonw.exe");
            string app = Path.Combine(root, "app");
#endif
            if (!File.Exists(python) || !File.Exists(Path.Combine(app, "desktop_main.py")))
                throw new FileNotFoundException("Extract the entire Pathadin Workspace folder before opening it.");
            var info = new ProcessStartInfo(python) {
                WorkingDirectory=app, UseShellExecute=false, CreateNoWindow=true,
                RedirectStandardError=true, Arguments="-B -u desktop_main.py"
            };
            foreach(string k in new[]{"PYTHONHOME","PYTHONPATH","QT_PLUGIN_PATH","QT_QPA_PLATFORM_PLUGIN_PATH",
                                       "QT_QPA_PLATFORM","PATHADINAI_DATA","OPENSLIDE_PATH","QT_STYLE_OVERRIDE"})
                info.EnvironmentVariables.Remove(k);
#if WORKSTATION
            info.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
            info.EnvironmentVariables["PYTHONPATH"]=String.Join(";",new[]{
                Path.Combine(work,@"concept\qt"),Path.Combine(work,"is-runtime"),
                Path.Combine(work,"protocol-runtime"),Path.Combine(work,"runtime"),Path.Combine(work,"gpu")});
            info.EnvironmentVariables["PYTHONUTF8"]="1";
            info.EnvironmentVariables["PYTHON_DOTENV_DISABLED"]="1";
#endif
            if(test) info.Arguments+=" --self-test";
            else foreach(string arg in args) {
                if(arg.StartsWith(@"\\") || arg.StartsWith("//")) continue;
                string path=Path.GetFullPath(arg);
                if(!path.StartsWith(@"\\") && new DriveInfo(Path.GetPathRoot(path)).DriveType != DriveType.Network)
                    info.Arguments+=" \""+path+"\"";
            }
            using(var child=Process.Start(info)) {
                string err=child.StandardError.ReadToEnd();
                child.WaitForExit();
                if(child.ExitCode != 0 && !test) {
                    if (err.Length > 1200) err=err.Substring(err.Length-1200);
                    MessageBox.Show("The desktop preview stopped unexpectedly.\n\n"+err,"Pathadin Workspace",
                                    MessageBoxButtons.OK,MessageBoxIcon.Error);
                }
                return child.ExitCode;
            }
        } catch(Exception e) {
            if(!test) MessageBox.Show(e.Message,"Pathadin Workspace",MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
