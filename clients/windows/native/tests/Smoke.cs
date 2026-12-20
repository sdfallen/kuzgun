using System;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Automation.Peers;
using System.Runtime.InteropServices;
using System.Text;

class Smoke {
    [STAThread] public static int Main(string[] args){
        Console.OutputEncoding=Encoding.UTF8;
        var a=new Application{ShutdownMode=ShutdownMode.OnExplicitShutdown};
        int code=1;
        var d=new Desktop(Path.GetFullPath("test-"+Guid.NewGuid()+".json"));
        a.Startup+=async (s,e)=>{
            try{await d.SmokeTest(args);Console.WriteLine("PASS");code=0;}
            catch(Exception ex){Console.WriteLine(ex);}
            finally{d.EndTest();}
        };
        a.Run();return code;
    }
}

partial class Desktop {
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr FindWindowEx(IntPtr parent,IntPtr after,string cls,string title);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h,int msg,int w,StringBuilder s);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,int msg,int w,int l);
    void Require(bool test,string what){
        if(!test)throw new Exception(what+" / "+Label("Status").Text+" / "+Field("Log").Text+" / "+Label("Account").Text);
        Console.WriteLine(what);
    }
    async Task Click(string name){
        var b=Btn(name);
        if(!b.IsVisible||!b.IsEnabled)throw new Exception("Unavailable "+name);
        b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        await Task.Delay(150);
    }
    async Task Until(Func<bool> condition,int ms=22000){
        var w=Stopwatch.StartNew();
        while(!condition()&&w.ElapsedMilliseconds<ms)await Task.Delay(60);
        if(!condition())Require(false,"timeout");
    }
    void Shot(Window window,string file){
        window.UpdateLayout();
        var bmp=new RenderTargetBitmap((int)window.ActualWidth,(int)window.ActualHeight,96,96,PixelFormats.Pbgra32);
        bmp.Render(window);
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var f=File.Create(file+".png"))encoder.Save(f);
    }
    public void EndTest(){Quit();}
    public async Task SmokeTest(string[] args){
        await Task.Delay(600);
        Shot(panel,"setup");
        await Click("Next");await Click("Back");await Click("Next");await Click("Next");await Click("Next");
        Require(view=="Home"&&panel.ActualHeight<=SystemParameters.WorkArea.Height,"setup");
        Shot(panel,"main");
        Console.WriteLine("working set (MiB) "+Process.GetCurrentProcess().WorkingSet64/1048576);
        await Click("Hide");Require(!panel.IsVisible&&tray.Visible,"tray");
        Require(toggle && PostMessage(handle,0x312,1,0),"open shortcut registered");
        await Until(()=>panel.IsVisible);
        await Click("Settings");await Click("Check");await Until(()=>child==null);
        Require(Label("Account").Text.Contains("doğrulandı"),"account");
        Shot(panel,"options");
        Find<CheckBox>("Voice").IsChecked=true;
        Find<CheckBox>("Follow").IsChecked=true;
        await Click("Save");
        Require(hotMic,"talk shortcut registered "+micShortcut);
        Require(overlay.Reduce||overlay.IsVisible,"cursor companion");
        await Click("Settings");
        Find<CheckBox>("Voice").IsChecked=false;
        Find<CheckBox>("Follow").IsChecked=false;
        await Click("Save");
        Field("Task").Text="İlk adımı ekranda göster.";
        Combo("Model").SelectedIndex=2;
        await Click("Drive");await Click("Send");
        Require(child==null&&view=="Home","no drive without a target");
        await Click("Guide");await Click("Send");
        Shot(panel,"permit");
        await Click("Deny");
        Require(view=="Home"&&child==null,"no worker on denial");
        await Click("Send");await Click("Allow");
        await Until(()=>child==null);
        Require(!failed&&Label("Status").Text=="Tamamlandı"&&overlay.IsVisible,"guide");
        await Task.Delay(1300);
        Shot(overlay,"guide");
        Show("Home");Shot(panel,"result");await Click("Clear");
        await Click("Dry");await Click("Send");await Click("Allow");
        await Until(()=>child==null);
        Require(Label("Status").Text=="Önizleme bitti","dry-run");
        Show("Home");await Click("Clear");
        if(args.Length==0)return;
        int pid=int.Parse(args[0]);
        var name="Freefall Local EDIT "+pid;
        await Click(args[1]=="drive"?"Drive":"BackgroundMode");
        var t=Combo("Target").Items.Cast<Target>().Single(i=>i.Pid==pid&&i.Title.EndsWith("  ·  "+name));
        Require(t.Valid(),"fixture identity");
        var field=FindWindowEx(t.H,IntPtr.Zero,"Edit",null);
        Require(field!=IntPtr.Zero,"edit");
        Combo("Target").SelectedItem=t;
        Combo("Model").SelectedIndex=0;
        Field("Task").Text=mode==3?
            "This is a disposable local test window. Its only text field already has keyboard focus. Use only the line type \"FREEFALL_OK\" once, then done. Do not press any keys or click.":
            "Click once in the center of the only white text field in the test window, then type \"BG_OK\" once. Then done. No other actions.";
        await Click("Send");
        Require(view=="Consent"&&!Btn("Allow").IsEnabled,"typed consent required");
        Field("Live").Text="live";Shot(panel,"live");await Click("Allow");
        int approvals=0;
        while(child!=null){
            await Until(()=>question!=null||child==null,95000);
            if(child==null)break;
            await Task.Delay(260);
            var line=Field("Review").Text.Trim();
            Shot(panel,"confirm");
            Console.WriteLine("requested "+line);
            if(!t.Valid()||!t.Title.EndsWith(name)||approvals>1||
              !(mode==3&&line=="type \"FREEFALL_OK\""&&approvals==0||
                mode==2&&(approvals==0&&System.Text.RegularExpressions.Regex.IsMatch(line,@"^click \d+ \d+$")||approvals==1&&line=="type \"BG_OK\""))){
                await Click("Deny");throw new Exception("unexpected operation");
            }
            approvals++;
            await Click("Allow");
        }
        Console.WriteLine(Field("Log").Text);
        var value=new StringBuilder(90);SendMessage(field,13,90,value);
        Require(approvals>0&&value.ToString()==(mode==3?"FREEFALL_OK":"BG_OK"),"exact fixture input "+value);
        Show("Home");Shot(panel,"result-"+args[1]);
    }
}
