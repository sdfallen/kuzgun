using System;
using Map=System.Collections.Generic.Dictionary<string,object>;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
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
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr FindWindow(string cls,string title);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h,int msg,int w,StringBuilder s);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,int msg,int w,int l);
    string Chat()=>string.Join("\n",history);
    void Require(bool test,string what){
        if(!test)throw new Exception(what+" / notice: "+Label("NoticeText").Text+" / chat: "+Chat());
        Console.WriteLine("ok  "+what);
    }
    async Task Until(Func<bool> condition,int ms=22000){
        var w=Stopwatch.StartNew();
        while(!condition()&&w.ElapsedMilliseconds<ms)await Task.Delay(40);
        if(!condition())Require(false,"timeout");
    }
    void Shot(string file){
        composer.UpdateLayout();
        var bmp=new RenderTargetBitmap((int)composer.ActualWidth,(int)composer.ActualHeight,96,96,PixelFormats.Pbgra32);
        bmp.Render(composer);
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var f=File.Create(file+".png"))encoder.Save(f);
    }
    void ShotOf(Window w,string file){
        w.UpdateLayout();
        var bmp=new RenderTargetBitmap(Math.Max(1,(int)w.ActualWidth),Math.Max(1,(int)w.ActualHeight),96,96,PixelFormats.Pbgra32);
        var bg=new System.Windows.Shapes.Rectangle{Width=w.ActualWidth,Height=w.ActualHeight,Fill=Brushes.SlateGray};
        bg.Measure(new Size(w.ActualWidth,w.ActualHeight));bg.Arrange(new Rect(0,0,w.ActualWidth,w.ActualHeight));
        bmp.Render(bg);bmp.Render((Visual)w.Content);
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bmp));
        using(var f=File.Create(file+".png"))encoder.Save(f);
    }
    /// Frames WPF composed in one second while the working pill animates.
    async Task<int> Frames(){
        int frames=0;
        EventHandler tick=(s,e)=>frames++;
        System.Windows.Media.CompositionTarget.Rendering+=tick;
        await Task.Delay(1000);
        System.Windows.Media.CompositionTarget.Rendering-=tick;
        return frames;
    }
    public void EndTest(){Quit();}
    public async Task SmokeTest(string[] args){
        await Task.Delay(700);
        Require(composer.IsVisible&&Find<FrameworkElement>("Hint").IsVisible&&!Btn("Action").IsEnabled,"empty composer");
        Shot("composer");
        Console.WriteLine("working set (MiB) "+Process.GetCurrentProcess().WorkingSet64/1048576);

        Event(new Map{{"event","look"},{"back","#1E3A8A"}});await Task.Delay(120);
        Require(((SolidColorBrush)Find<Border>("Rim").Background).Color.B==0x8A&&((SolidColorBrush)Draft.Foreground).Color.R==255,"the pill turns blue, its text stays light");
        Draft.Text="mavi hap";await Task.Delay(120);Shot("blue");
        Event(new Map{{"event","look"},{"back","#FFF4D6"}});await Task.Delay(120);
        Require(((SolidColorBrush)Draft.Foreground).Color.R==0x16&&((SolidColorBrush)Label("Hint").Foreground).Color.R==0x16,"light pill, dark text");
        Shot("light");
        Event(new Map{{"event","look"},{"keys","ctrl+alt+shift+f9"}});
        Require(opens=="ctrl+alt+shift+f9","another shortcut");
        Event(new Map{{"event","look"},{"keys","f"}});
        Require(opens=="ctrl+alt+shift+f9"&&Label("NoticeText").Text.StartsWith("Bu kısayol"),"a key alone is no shortcut");
        HideNotice();
        Event(new Map{{"event","look"},{"reset","default"}});await Task.Delay(120);
        Require(((SolidColorBrush)Find<Border>("Rim").Background).Color==Color.FromArgb(0xF5,0x21,0x22,0x26),"as it came");
        Draft.Text="taslak";
        Require(Btn("Action").IsEnabled&&!Find<FrameworkElement>("Hint").IsVisible,"send enabled with text");
        Escape();Require(Draft.Text==""&&composer.IsVisible,"Esc clears the draft");
        Escape();await Task.Delay(300);Require(!composer.IsVisible,"Esc on empty hides");
        if(toggle) Require(PostMessage(handle,0x312,1,0),"open shortcut");
        else Toggle();
        await Until(()=>composer.IsVisible);

        Start("account",new{op="account"});await Until(()=>child==null,45000);
        Require(Label("NoticeText").Text.Contains("doğrulandı"),"account");
        Start("account",new{op="account",model=Models[0]});await Until(()=>child==null,45000);
        Require(Label("NoticeText").Text=="Claude oturumu doğrulandı.","Claude account");

        Console.WriteLine("render tier "+(RenderCapability.Tier>>16));
        HideNotice();await Task.Delay(300);
        SetRunning(true,"Ölçüm");
        Console.WriteLine("frames per second, animation only "+await Frames());
        SetRunning(false);
        // Offline model: a question is echoed into the chat and answered, with no consent step.
        modelChoice=Demo;
        Draft.Text="Merhaba, ekranda ne var?";
        Submit();
        Require(Running&&Find<FrameworkElement>("Working").IsVisible&&Find<FrameworkElement>("StopGlyph").IsVisible,"runs at once");
        int fps=await Frames();
        Console.WriteLine("frames per second while working "+fps);
        Require(fps>=50,"60 FPS animation ("+fps+")");
        Shot("working");
        // The composer stays usable: what is typed now changes the running task.
        if(Running){
            Draft.Text="bir de şunu";
            Require(Running&&!Find<FrameworkElement>("Working").IsVisible&&Find<FrameworkElement>("Send").IsVisible,"typing during a task shows the draft");
            Escape();
            Require(Running&&Draft.Text==""&&Find<FrameworkElement>("Working").IsVisible,"Esc clears the draft, the task goes on");
        }
        await Until(()=>child==null,60000);
        Require(spare!=null&&!spare.HasExited,"the engine stays for the next task");
        int engine=spare.Id;
        Require(Chat().Contains("Merhaba, ekranda ne var?")&&Chat().Contains("çevrimdışı örnek"),"question and answer remembered");
        Require(!Find<FrameworkElement>("Notice").IsVisible||Label("NoticeText").Text=="","no error");
        Require(overlay.Caption.IsVisible,"answer written on the screen");
        // A long message stays long enough to read once it has finished typing.
        var essay=string.Concat(Enumerable.Repeat("Uzun bir yanıt cümlesi okunabilmeli. ",8));
        overlay.Say(essay,Below());
        await Until(()=>!overlay.Caption.Typing,20000);
        await Task.Delay(Caption.ReadMs(essay)-3000);
        Require(overlay.Caption.IsVisible&&overlay.Caption.Opacity>0,"long message still readable ("+essay.Length+" chars, "+Caption.ReadMs(essay)/1000+" s after typing)");
        ShotOf(overlay.Caption,"caption");
        // A folder summary: many lines, all of them on the screen.
        overlay.Say("Bu klasör bir asistanın kaynak kodu.\n"+string.Concat(Enumerable.Repeat("- system_controller.py: dosya, komut ve sistem işlemlerini yürütür\n",11)),Below());
        await Until(()=>!overlay.Caption.Typing,20000);
        Require(overlay.Caption.Top>=0&&overlay.Caption.Top+overlay.Caption.ActualHeight<=SystemParameters.WorkArea.Bottom+1,"folder summary fits on the screen ("+(int)overlay.Caption.ActualHeight+" px)");
        ShotOf(overlay.Caption,"summary");
        // The agent cursor glides between targets at the display's frame rate.
        overlay.Cursor.Appear(Dock());
        int hop=0;
        var hops=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(330)};
        hops.Tick+=(s2,e2)=>{hop++;overlay.Aim(300+(hop%3)*260,250+(hop%2)*180,hop%2==0);};
        hops.Start();
        int glide=await Frames();
        hops.Stop();
        Console.WriteLine("frames per second while the cursor glides "+glide);
        Require(glide>=50&&overlay.Cursor.IsVisible,"cursor glides at 60 FPS ("+glide+")");
        ShotOf(overlay.Cursor,"cursor");
        Event(new Map{{"event","aside"}});await Task.Delay(700);
        Require(!overlay.Cursor.IsVisible,"cursor docks and hides");
        await Task.Delay(400);Shot("chat");

        Event(new Map{{"event","end"},{"status","error"},{"text","bağlantı yok"}});
        Require(Find<FrameworkElement>("NoticeAction").IsVisible&&Label("NoticeText").Text.Contains("bağlantı yok"),"retry notice");
        await Task.Delay(300);Shot("notice");
        // A PC without Claude Code: one button installs, then signs in.
        modelChoice=0;
        Checked(new Map{{"event","checked"},{"need","missing"}});
        Require((string)Btn("NoticeAction").Content=="Kur"&&Find<FrameworkElement>("NoticeAction").IsVisible,"install button");
        await Task.Delay(300);Shot("setup-install");
        Event(new Map{{"event","setup"},{"step","installing"}});
        Require((string)Btn("NoticeAction").Content=="İptal","install can be cancelled");
        Event(new Map{{"event","end"},{"status","error"},{"text","x"},{"need","signed-out"}});
        Require((string)Btn("NoticeAction").Content=="Giriş yap","sign-in button after a failed task");
        await Task.Delay(300);Shot("setup-signin");
        Event(new Map{{"event","setup"},{"step","signing-in"}});await Task.Delay(300);Shot("setup-browser");
        Event(new Map{{"event","setup"},{"step","ready"}});
        Require(signedIn&&(string)Btn("NoticeAction").Content=="Tekrar dene","ready, the failed task can be sent again");
        modelChoice=Demo;
        HideNotice();ClearChat();await Task.Delay(300);

        // Push-to-talk after the key is let go, on the real engine; the microphone stays closed.
        foreach(var words in new[]{"","saat kaç"}){
            await Until(()=>child==null&&spare!=null);
            child=spare;spare=null;op="mic";Refresh();
            if(words==""){
                Event(new Map{{"event","unheard"},{"text",""}});
                Require(!Running&&child==null&&spare!=null,"silence starts nothing");
                continue;
            }
            Event(new Map{{"event","partial"},{"text","saat"}});
            Require(Label("Hint").Text=="“saat”","words show while they are spoken");
            Event(new Map{{"event","transcript"},{"text",words}});
            Require(Running&&Label("WorkTitle").Text=="“saat kaç”","spoken words start the task");
            await Until(()=>child==null);
        }
        Require(Chat().Contains("Freefall: Saat ")&&spare!=null&&spare.Id==engine,"spoken task answered by the same engine");
        HideNotice();ClearChat();await Task.Delay(300);

        // The microphone tapped: it stays open, and every sentence is a request of its own.
        await Until(()=>child==null&&spare!=null);
        hands=true;Listening(true);
        for(int i=0;i<2;i++){
            Event(new Map{{"event","partial"},{"text","saat"}});
            Event(new Map{{"event","transcript"},{"text","saat kaç"}});
            Require(Running&&hands,"sentence "+(i+1)+" starts a task, the microphone stays open");
            await Until(()=>child==null);
        }
        Require(Label("Hint").Text=="Dinleniyor…"&&Find<FrameworkElement>("Wave").IsVisible,"still listening after the tasks");
        await Task.Delay(200);Shot("hands");
        CloseMic();
        Require(!hands&&!Find<FrameworkElement>("Wave").IsVisible&&Label("Hint").Text=="Bilgisayarı kontrol et","a second tap closes it");
        HideNotice();ClearChat();

        overlay.Subtitles.Say("Toplantı saat üçte başlıyor,\nlütfen geç kalmayın.");
        await Task.Delay(400);
        Require(overlay.Subtitles.IsVisible&&overlay.Subtitles.Opacity>.95,"subtitles");
        ShotOf(overlay.Subtitles,"subtitles");
        overlay.Subtitles.Say("");await Task.Delay(500);
        Require(!overlay.Subtitles.IsVisible,"subtitles go away");

        if(args.Length<2||args[1]!="drive")return;
        // Live: the composer gives focus back to the test window, and the model types into it.
        int pid=int.Parse(args[0]);
        var window=FindWindow(null,"Freefall Local EDIT "+pid);
        var field=FindWindowEx(window,IntPtr.Zero,"Edit",null);
        Require(window!=IntPtr.Zero&&field!=IntPtr.Zero,"fixture");
        SetForegroundWindow(window);await Task.Delay(300);
        modelChoice=0; // Claude Haiku
        Appear();
        Draft.Text="Bu tek kullanımlık yerel test penceresi. Metin alanı zaten odakta. Yalnızca type \"FREEFALL_OK\" satırını bir kez kullan, sonra done.";
        Submit();
        await Task.Delay(150);
        Require(GetForegroundWindow()==window,"focus returns to the task window");
        await Until(()=>child==null,180000);
        Console.WriteLine("chat: "+Chat()+" / notice: "+Label("NoticeText").Text);
        var value=new StringBuilder(90);SendMessage(field,13,90,value);
        Require(value.ToString()=="FREEFALL_OK","typed without asking: "+value);
    }
}
