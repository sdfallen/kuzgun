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
    [DllImport("user32.dll")] static extern bool GetWindowDisplayAffinity(IntPtr h,out uint affinity);
    struct Spot{public int X,Y;}
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Spot p);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out Spot p);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x,int y);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags,int x,int y,int data,IntPtr extra);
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
    /// Smoke.exe mic: hands-free listening through a change of model and a stopped task. It opens the microphone.
    async Task Hearing(){
        Func<string,Task> heard=async what=>{
            await Until(()=>Label("Hint").Text=="Dinleniyor…"&&child==null&&spare!=null);
            Require(hands&&Find<FrameworkElement>("Wave").IsVisible,what);
            Label("Hint").Text="-";
        };
        modelChoice=Demo;Switch();
        StartMic();ReleaseMic();
        Require(hands,"a tap");
        Label("Hint").Text="-";await heard("the engine listens");
        int first=spare.Id;
        modelChoice=0;Switch();
        await heard("another model: its engine listens now");
        Require(spare.Id!=first,"it is another engine");first=spare.Id;
        modelChoice=Demo;Switch();
        await heard("and back");
        Draft.Text="Merhaba, ekranda ne var?";Submit();
        Require(Running,"a task");
        modelChoice=0;Switch(); // while the task runs: the engine that hears is ended with it
        Label("Hint").Text="-";
        await heard("the model changed during a task");
        Draft.Text="Merhaba";Submit();await Task.Delay(300);Stop();
        await Until(()=>child==null);await Task.Delay(800); // the engine tells it when its microphone closes
        Require(hands&&Find<FrameworkElement>("Wave").IsVisible,"a stopped task leaves the microphone open");
        CloseMic();
        Require(!hands&&!Find<FrameworkElement>("Wave").IsVisible,"a second tap closes it");
    }
    public async Task SmokeTest(string[] args){
        await Task.Delay(700);
        if(args.Contains("mic")){await Hearing();return;}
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
        double pill()=>Find<Grid>("Composer").ActualWidth;
        Draft.Clear();await Task.Delay(400);
        Require(pill()==Small&&Find<Grid>("ActionRoom").ActualWidth==0,"small while there is nothing to send");
        Draft.Text="Hava bugün nasıl olacak, şemsiye alayım mı";await Task.Delay(400);
        Require(pill()>Small&&pill()<Wide&&Draft.LineCount==1&&Find<Grid>("ActionRoom").ActualWidth>20,"it widens with the words ("+pill()+")");
        Draft.Text=string.Concat(Enumerable.Repeat("uzun bir istek ",12));await Task.Delay(400);
        Require(pill()==Wide&&Draft.LineCount>1,"no wider than "+Wide);Shot("wide");
        Draft.Clear();await Task.Delay(400);
        Require(pill()==Small,"and small again");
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
        Require(Log.Plain("12.5 cmd 3.1  type \"gizli söz\"")=="12.5 cmd 3.1  type (9 harf)"&&!Log.Plain("12.5   posted: unicode('gizli')").Contains("gizli")
            &&Log.Plain("12.5 cmd 1.1  click 519 243")=="12.5 cmd 1.1  click 519 243","the log leaves out what was typed");
        var log=Path.GetFullPath("log-copy.txt");Log.Copy(log);
        var written=File.ReadAllText(log);
        Require(written.Contains("=== Kuzgun 0.6.0 açıldı. Windows")&&written.Contains("bildirim: Claude oturumu doğrulandı.")&&written.Contains(" kapandı, kod "),"the log keeps what happened");
        Require(composer.ContextMenu.Items.OfType<MenuItem>().Any(m=>(string)m.Header==LogTitle)&&tray.ContextMenuStrip.Items.Cast<System.Windows.Forms.ToolStripItem>().Any(m=>m.Text==LogTitle),"the log is in both menus");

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
        // A task whose time has come starts by itself, also from the hidden pill; two of them one after the other.
        Disappear();await Until(()=>!composer.IsVisible,5000);
        Event(new Map{{"event","due"},{"text","Zamanı gelen bir"}});Event(new Map{{"event","due"},{"text","Zamanı gelen iki"}});
        Require(Running&&composer.IsVisible&&due.Count==1,"a timed task starts by itself, the next one waits");
        await Until(()=>due.Count==0&&child==null,60000);
        Require(Chat().Contains("Zamanı gelen bir")&&Chat().Contains("Zamanı gelen iki"),"both were done");
        // Somebody is typing: it waits, and the words stay.
        Draft.Text="yarım kalmış bir cümle";
        Event(new Map{{"event","due"},{"text","Zamanı gelen üç"}});
        Require(!Running&&due.Count==1&&Draft.Text=="yarım kalmış bir cümle","it does not take the words away");
        Draft.Clear();await Until(()=>due.Count==0&&child==null,60000);
        Require(Chat().Contains("Zamanı gelen üç"),"then it comes");
        engine=spare.Id;
        // A long message stays long enough to read once it has finished typing.
        var essay=string.Concat(Enumerable.Repeat("Uzun bir yanıt cümlesi okunabilmeli. ",8));
        overlay.Say(essay,Pill());
        int flow=await Frames();
        Console.WriteLine("frames per second while the words flow "+flow);
        Require(flow>=50&&overlay.Caption.Typing,"words flow at 60 FPS ("+flow+")");
        await Until(()=>!overlay.Caption.Typing,20000);
        await Task.Delay(Caption.ReadMs(essay)-3000);
        Require(overlay.Caption.IsVisible&&overlay.Caption.Opacity>0,"long message still readable ("+essay.Length+" chars, "+Caption.ReadMs(essay)/1000+" s after typing)");
        ShotOf(overlay.Caption,"caption");
        // A folder summary: many lines, all of them on the screen.
        overlay.Say("Bu klasör bir asistanın kaynak kodu.\n"+string.Concat(Enumerable.Repeat("- system_controller.py: dosya, komut ve sistem işlemlerini yürütür\n",11)),Pill());
        await Until(()=>!overlay.Caption.Typing,20000);
        Require(overlay.Caption.Plate.Top>=0&&overlay.Caption.Plate.Bottom<=SystemParameters.WorkArea.Bottom+1,"folder summary fits on the screen ("+(int)overlay.Caption.ActualHeight+" px)");
        ShotOf(overlay.Caption,"summary");
        // The agent cursor glides between targets at the display's frame rate.
        overlay.Cursor.Appear(Dock());await Task.Delay(400);
        // Sentences right after each other: none is written over before it was read.
        overlay.Caption.Fade();await Task.Delay(300);
        overlay.Say("Birinci cümle.",Pill());await Task.Delay(120);overlay.Say("İkinci cümle.",Pill());
        Require(overlay.Caption.Shown=="Birinci cümle.\nİkinci cümle.","an unread sentence stays above the next");
        await Until(()=>!overlay.Caption.Typing,5000);ShotOf(overlay.Caption,"sentences");
        await Task.Delay(3000);overlay.Say("Üçüncü cümle.",Pill());
        Require(overlay.Caption.Shown=="Üçüncü cümle.","what was read makes room");
        overlay.Caption.Fade();
        // The words never lie on the composer, wherever the cursor is.
        overlay.Say("Kısa bir yanıt.",Pill());
        var plate=overlay.Caption.Plate;
        Require(plate.Top>=Pill().Bottom&&Math.Abs(plate.X+plate.Width/2-Pill().X-Pill().Width/2)<20,"a resting cursor: the words come centred under the composer");
        overlay.Aim(Pill().Right+60,Pill().Top+20,false);await Task.Delay(500);
        Require(overlay.Cursor.Opacity>.9,"the cursor is back when it goes to work");
        overlay.Caption.Fade();overlay.Say("Kısa bir yanıt, imleç hapın hemen yanında.",Pill());
        Require(!overlay.Caption.Plate.IntersectsWith(Pill()),"a cursor beside the composer: the words do not lie on it");
        overlay.Aim(700,400,false);await Task.Delay(500);
        overlay.Caption.Fade();overlay.Say("Kısa bir yanıt, imleç uzakta.",Pill());
        Require(Math.Abs(overlay.Caption.Plate.Top+overlay.Caption.Plate.Height/2-408)<3,"a cursor at work: the words are beside it");
        int hop=0;
        var hops=new System.Windows.Threading.DispatcherTimer{Interval=TimeSpan.FromMilliseconds(330)};
        hops.Tick+=(s2,e2)=>{hop++;overlay.Aim(300+(hop%3)*260,250+(hop%2)*180,hop%2==0);};
        hops.Start();
        int glide=await Frames();
        hops.Stop();
        Console.WriteLine("frames per second while the cursor glides "+glide);
        Require(glide>=50&&overlay.Cursor.IsVisible,"cursor glides at 60 FPS ("+glide+")");
        ShotOf(overlay.Cursor,"cursor");
        foreach(var one in new Window[]{composer,overlay.Caption,overlay.Cursor}){
            GetWindowDisplayAffinity(new System.Windows.Interop.WindowInteropHelper(one).Handle,out uint kept);
            Require(kept==0x11,"the model does not see "+one.GetType().Name);
        }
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
        Require(Chat().Contains("Kuzgun: Saat ")&&spare!=null&&spare.Id==engine,"spoken task answered by the same engine");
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

        // A lesson: a place for it, a triangle and two sentences, written and drawn at 60 FPS; the answer waits for its end.
        Map part(string verb,Map what)=>new Map{{"event","draw"},{"verb",verb},{"args",what},{"width",1280},{"height",720},
            {"x",0.0},{"y",0.0},{"w",SystemParameters.PrimaryScreenWidth},{"h",SystemParameters.PrimaryScreenHeight}};
        object[] at(params double[] p)=>p.Cast<object>().ToArray();
        Event(part("ellipse",new Map{{"x",60},{"y",60},{"w",300},{"h",80}}));
        Event(part("sheet",new Map{{"x",200.0},{"y",200.0},{"w",880.0},{"h",400.0},{"calm",false},{"ground","#ffffff"},{"beside",true},
            {"words",new Map{{"x",666.0},{"y",200.0},{"w",410.0},{"h",400.0}}}}));
        Event(part("figure",new Map{{"lines",new object[]{new Map{{"pts",new object[]{at(300,340),at(380,470),at(550,470),at(300,340)}},{"color","blue"},{"width",3.0},{"tip",false},{"dashed",false}}}},
            {"notes",new object[]{new Map{{"x",460.0},{"y",484.0},{"text","8 cm"},{"color","blue"},{"size",14},{"of","taban"}}}}}));
        Event(part("explain",new Map{{"text","En büyük açı, en uzun kenarın karşısındadır."},{"color","red"}}));
        Event(part("explain",new Map{{"text","Kosinüs teoremi: 13² = 7² + 8² - 2·7·8·cos θ"},{"color","blue"}}));
        Require(overlay.Teaching,"a lesson begins");
        await Task.Delay(700);
        int drawn=await Frames();
        Console.WriteLine("frames per second during a lesson "+drawn);
        Require(drawn>=50&&overlay.Teaching,"written and drawn at 60 FPS ("+drawn+")");
        overlay.Say("Cevap 120 derece.",Pill());
        Require(!overlay.Caption.Typing,"the answer waits for the lesson");
        await Until(()=>!overlay.Teaching,9000);await Task.Delay(150);
        Require(overlay.Caption.IsVisible,"then it is written");
        GetWindowDisplayAffinity(new System.Windows.Interop.WindowInteropHelper(overlay).Handle,out uint hidden);
        Require(hidden==0x11,"the model does not see what it drew");
        ShotOf(overlay,"lesson");
        overlay.Rest();await Task.Delay(300);
        Require(overlay.IsVisible,"the lesson stays after the task");
        int marks=overlay.Marks;
        mouse_event(0x800,0,0,0,IntPtr.Zero);await Task.Delay(700); // the user's wheel, by no notch at all
        Require(marks==2&&overlay.Marks==1&&overlay.IsVisible,"a turn of the wheel takes the mark away, not the lesson");
        var cross=Application.Current.Windows.OfType<Cross>().Single(w=>w.IsVisible);
        var button=new System.Windows.Interop.WindowInteropHelper(cross).Handle;
        var middle=cross.PointToScreen(new Point(14,14));
        Require(WindowFromPoint(new Spot{X=(int)middle.X,Y=(int)middle.Y})==button,"its X can be pressed");
        GetCursorPos(out Spot before);SetCursorPos((int)middle.X,(int)middle.Y);await Task.Delay(60);
        mouse_event(2,0,0,0,IntPtr.Zero);mouse_event(4,0,0,0,IntPtr.Zero);await Task.Delay(400);
        SetCursorPos(before.X,before.Y);
        Require(!overlay.IsVisible&&!cross.IsVisible,"and the lesson goes with it");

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
