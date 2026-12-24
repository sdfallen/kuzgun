using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

/// What happened, for finding out later why something went wrong: the requests, the engine's steps and
/// times, the errors. It stays on this PC; the menu puts a copy on the desktop. Text that was typed or
/// read is not in it, only how long it was.
static class Log {
    const long Limit=2<<20; // two files of this size at most
    static readonly object gate=new object();
    static readonly string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
    static string file;
    static StreamWriter now;
    static string Old=>Path.ChangeExtension(file,".old.log");

    internal static void Open(string folder){
        file=Path.Combine(folder,"kuzgun.log");
        Write("=== Kuzgun "+typeof(Log).Assembly.GetName().Version.ToString(3)+" açıldı. "+Computer());
    }
    internal static void Write(string line){
        if(file==null||line==null)return;
        lock(gate)try{
            if(now==null){
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                now=new StreamWriter(new FileStream(file,FileMode.Append,FileAccess.Write,FileShare.ReadWrite|FileShare.Delete),new UTF8Encoding(false)){AutoFlush=true};
            }
            now.WriteLine(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff ")+line.Replace(home,"~").Replace(home.Replace("\\","\\\\"),"~"));
            if(now.BaseStream.Length<Limit)return;
            now.Dispose();now=null;
            File.Delete(Old);File.Move(file,Old);
        }catch(Exception){now=null;} // a full disk or a locked file must not stop a task
    }
    /// A line of the engine's own trace.
    internal static void Engine(int id,string line)=>Write("motor "+id+"  "+Plain(line));
    internal static string Plain(string line){
        line=Regex.Replace(line,"^(\\S+ cmd \\S+\\s+\\w*type\\b[^\"]*)\"(.*)\"",m=>m.Groups[1].Value+"("+m.Groups[2].Length+" harf)");
        line=Regex.Replace(line,"unicode\\(.*$","yazı");
        return Regex.Replace(line,"^(\\S+\\s+read \\d+ characters|\\s+transcript: .*?;).*$","$1");
    }
    /// Both files, the older first.
    internal static void Copy(string to){
        lock(gate)using(var all=new FileStream(to,FileMode.Create))
            foreach(var part in new[]{Old,file}.Where(File.Exists))
                using(var from=new FileStream(part,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))from.CopyTo(all);
    }
    [DllImport("kernel32.dll")] static extern bool GetPhysicallyInstalledSystemMemory(out long kilobytes);
    static string Computer(){
        try{
            string of(string key,string name)=>Convert.ToString(Registry.GetValue(@"HKEY_LOCAL_MACHINE\"+key,name,""));
            const string windows=@"SOFTWARE\Microsoft\Windows NT\CurrentVersion";
            GetPhysicallyInstalledSystemMemory(out long memory);
            var screens=System.Windows.Forms.Screen.AllScreens.Select(s=>s.Bounds.Width+"x"+s.Bounds.Height);
            return of(windows,"ProductName")+" "+of(windows,"DisplayVersion")+" ("+of(windows,"CurrentBuildNumber")+"), "+
                of(@"HARDWARE\DESCRIPTION\System\CentralProcessor\0","ProcessorNameString").Trim()+", "+(memory>>20)+" GB, ekran "+
                string.Join(" + ",screens)+", dil "+System.Globalization.CultureInfo.CurrentUICulture.Name;
        }catch(Exception ex){return ex.Message;}
    }
}
