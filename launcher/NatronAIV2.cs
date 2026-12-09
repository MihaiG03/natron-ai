// Natron AI V2 launcher.
//
// Functionally identical to launcher.c, but buildable with the csc.exe that
// ships with the .NET Framework on every Windows 10/11 machine, so a working
// NatronAIV2.exe can be produced without installing MinGW or Visual Studio.
//
//   NatronAIV2.exe                       -> Natron GUI with the watcher panel
//   NatronAIV2.exe --watcher [--queue D] -> headless watcher in NatronRenderer
//   NatronAIV2.exe --watcher --gui       -> GUI, watcher armed on startup
//
// Any other argument is forwarded to Natron unchanged.
//
// Built as a Windows-subsystem binary so the GUI case never flashes a console.
// The headless case attaches to the parent console (or allocates one) so the
// watcher log stays visible.

using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Natron AI V2 - Autonomous Motion Graphics Engine")]
[assembly: AssemblyDescription("Natron AI V2 - Autonomous Motion Graphics Engine")]
[assembly: AssemblyCompany("Natron AI contributors")]
[assembly: AssemblyProduct("Natron AI V2")]
[assembly: AssemblyCopyright("Copyright © 2026")]
[assembly: AssemblyVersion("2.0.0.0")]
[assembly: AssemblyFileVersion("2.0.0.0")]
[assembly: AssemblyInformationalVersion("2.0.0.0")]

internal static class Launcher
{
    [DllImport("kernel32.dll")]
    private static extern bool AttachConsole(int processId);

    [DllImport("kernel32.dll")]
    private static extern bool AllocConsole();

    private const int AttachParentProcess = -1;

    private static string ExeDirectory
    {
        get { return Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location); }
    }

    private static bool IsInstallRoot(string directory)
    {
        return directory != null &&
               File.Exists(Path.Combine(directory, @"bin\Natron.exe"));
    }

    /// <summary>
    /// Locate the Natron installation root.
    ///
    /// Normally the launcher sits in it, next to bin\. When it does not - most
    /// often because the freshly built copy in dist\ was run directly - walk a
    /// few levels up and check each ancestor and its immediate children, so
    /// running from the build output works instead of failing outright. In a
    /// real installation the first check succeeds and nothing is searched.
    /// </summary>
    private static string ResolveRoot()
    {
        string start = ExeDirectory;
        if (IsInstallRoot(start))
        {
            return start;
        }

        string environmentRoot = Environment.GetEnvironmentVariable("NATRONAI_ROOT");
        if (IsInstallRoot(environmentRoot))
        {
            return environmentRoot;
        }

        DirectoryInfo directory = new DirectoryInfo(start);
        for (int depth = 0; depth < 4 && directory != null; depth++)
        {
            if (IsInstallRoot(directory.FullName))
            {
                return directory.FullName;
            }
            try
            {
                foreach (DirectoryInfo child in directory.GetDirectories())
                {
                    if (IsInstallRoot(child.FullName))
                    {
                        return child.FullName;
                    }
                }
            }
            catch (UnauthorizedAccessException)
            {
                // an unreadable folder on the way up is not fatal
            }
            directory = directory.Parent;
        }
        return null;
    }

    private static bool HasFlag(string[] args, string flag)
    {
        foreach (string arg in args)
        {
            if (string.Equals(arg, flag, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }
        return false;
    }

    private static string FlagValue(string[] args, string flag)
    {
        for (int i = 0; i < args.Length - 1; i++)
        {
            if (string.Equals(args[i], flag, StringComparison.OrdinalIgnoreCase))
            {
                return args[i + 1];
            }
        }
        return null;
    }

    private static void PrepareEnvironment(string root, string queue)
    {
        string bin = Path.Combine(root, "bin");
        Environment.SetEnvironmentVariable(
            "PATH", bin + ";" + Environment.GetEnvironmentVariable("PATH"));

        Environment.SetEnvironmentVariable(
            "OFX_PLUGIN_PATH", Path.Combine(root, @"Plugins\OFX\Natron"));

        string engine = Path.Combine(root, @"Resources\NatronAI-V2");
        Environment.SetEnvironmentVariable("NATRONAI_HOME", engine);
        Environment.SetEnvironmentVariable("NATRON_PLUGIN_PATH", engine);

        Environment.SetEnvironmentVariable(
            "NATRONAI_FONT_DIR", Path.Combine(root, @"Resources\Fonts"));

        string ocio = Path.Combine(
            root, @"Resources\OpenColorIO-Configs\blender\config.ocio");
        if (File.Exists(ocio))
        {
            Environment.SetEnvironmentVariable("OCIO", ocio);
        }

        if (!string.IsNullOrEmpty(queue))
        {
            Environment.SetEnvironmentVariable("NATRONAI_QUEUE_DIR", queue);
        }
    }

    private static string ForwardedArguments(string[] args)
    {
        StringBuilder builder = new StringBuilder();
        for (int i = 0; i < args.Length; i++)
        {
            string arg = args[i];
            if (string.Equals(arg, "--watcher", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(arg, "--gui", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(arg, "--once", StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }
            if (string.Equals(arg, "--queue", StringComparison.OrdinalIgnoreCase))
            {
                i++;                       // skip its value too
                continue;
            }
            builder.Append(" \"").Append(arg).Append('"');
        }
        return builder.ToString();
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string root = ResolveRoot();
        if (root == null)
        {
            MessageBox.Show(
                "Natron AI V2 could not find the Natron installation.\n\n" +
                "It looked next to this launcher:\n" + ExeDirectory + "\\bin\\Natron.exe\n" +
                "and in the folders around it.\n\n" +
                "Run the copy of NatronAIV2.exe that sits in the installation " +
                "root - the folder that contains bin\\, Plugins\\ and Resources\\ - " +
                "or set NATRONAI_ROOT to that folder.",
                "Natron AI V2", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        bool watcher = HasFlag(args, "--watcher");
        bool gui = !watcher || HasFlag(args, "--gui");

        PrepareEnvironment(root, FlagValue(args, "--queue"));

        string executable;
        string arguments;

        if (watcher && !gui)
        {
            if (HasFlag(args, "--once"))
            {
                Environment.SetEnvironmentVariable("NATRONAI_ONCE", "1");
            }
            // Show the watcher log in whatever console started us.
            if (!AttachConsole(AttachParentProcess))
            {
                AllocConsole();
            }
            executable = Path.Combine(root, @"bin\NatronRenderer.exe");
            arguments = "-t \"" + Path.Combine(root, @"Resources\NatronAI-V2\watcher_main.py") + "\"";
        }
        else
        {
            if (watcher)
            {
                Environment.SetEnvironmentVariable("NATRONAI_WATCHER_AUTOSTART", "1");
            }
            executable = Path.Combine(root, @"bin\Natron.exe");
            arguments = ForwardedArguments(args);
        }

        if (!File.Exists(executable))
        {
            MessageBox.Show(
                "Natron AI V2 could not find:\n\n" + executable +
                "\n\nThe launcher must sit in the installation root, next to bin\\.",
                "Natron AI V2", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        ProcessStartInfo startInfo = new ProcessStartInfo(executable, arguments);
        startInfo.WorkingDirectory = root;
        startInfo.UseShellExecute = false;   // inherit our environment and console

        try
        {
            using (Process child = Process.Start(startInfo))
            {
                if (watcher && !gui)
                {
                    child.WaitForExit();
                    return child.ExitCode;
                }
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(
                "Could not start Natron AI V2.\n\n" + executable + "\n\n" + error.Message,
                "Natron AI V2", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        return 0;
    }
}
