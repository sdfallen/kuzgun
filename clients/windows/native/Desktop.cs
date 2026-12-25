using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using Forms=System.Windows.Forms;
using Map=System.Collections.Generic.Dictionary<string,object>;

[assembly:AssemblyTitle("Kuzgun")] // how the Task Manager calls it
[assembly:AssemblyProduct("Kuzgun")]
[assembly:AssemblyVersion("0.6.0.0")]

partial class Desktop {
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint flags,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr hwnd,uint cmd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    [DllImport("user32.dll")] internal static extern int GetWindowLong(IntPtr h,int n);
    [DllImport("user32.dll")] internal static extern int SetWindowLong(IntPtr h,int n,int value);
    [DllImport("user32.dll")] internal static extern bool SetWindowDisplayAffinity(IntPtr h,uint flags);
    delegate void WinEvent(IntPtr hook,uint ev,IntPtr hwnd,int obj,int child,uint thread,uint time);
    [DllImport("user32.dll")] static extern IntPtr SetWinEventHook(uint min,uint max,IntPtr module,WinEvent fn,uint pid,uint thread,uint flags);
    [DllImport("user32.dll")] static extern bool IsWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int SetWindowRgn(IntPtr h,IntPtr region,bool draw);
    [DllImport("gdi32.dll")] static extern IntPtr CreateRectRgn(int left,int top,int right,int bottom);
    [DllImport("gdi32.dll")] static extern int CombineRgn(IntPtr to,IntPtr a,IntPtr b,int how);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int width,int height,uint flags);

    const int ExStyle=-20, NoActivate=0x08000000, ToolWindow=0x80;
    readonly Window composer;
    readonly string engine=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"engine");
    readonly Overlay overlay=new Overlay();
    readonly Forms.NotifyIcon tray=new Forms.NotifyIcon();
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    readonly string prefs=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"FreefallDesktop","prefs.json");
    readonly int self=Process.GetCurrentProcess().Id;
    readonly IntPtr handle;
    bool hands,offline; // hands: the microphone was tapped and stays open; offline: speech is recognized on this PC
    bool signedIn,quitting,hotMic,micHeld,started,failed,answered,toggle,voice=true;
    int micKey,modelChoice,pace; // pace: how long it stops before each step, see Paces
    string op,lastTask="",modelName="",micShortcut="";
    Process child; // the engine while a task (or its microphone) uses it
    int serial; // of the last request sent to the engine
    bool sending,attending; // attending: the user is typing to a running task: it waits
    DispatcherTimer timer,timeout,noticeTimer;
    Storyboard working,listening;
    Action noticeAct; // what the notice's button does
    Process spare; // the next task's engine, already prepared
    string spareModel;
    IntPtr before; // the last foreground window that is not ours: the task's window
    WinEvent watch;
    readonly System.Collections.Generic.List<string> history=new System.Collections.Generic.List<string>();

    T Find<T>(string key) where T:class => (T)composer.FindName(key);
    Button Btn(string key)=>Find<Button>(key);
    TextBox Draft=>Find<TextBox>("Task");
    TextBlock Label(string key)=>Find<TextBlock>(key);
    void Visible(string name,bool yes)=>Find<FrameworkElement>(name).Visibility=yes?Visibility.Visible:Visibility.Collapsed;
    bool Running=>child!=null&&op=="run";
    // The planner, fastest first. Claude models run through the user's Claude Code CLI,
    // GPT-6.1 Terra and custom names through their Codex CLI (ChatGPT plan).
    static readonly string[] Models={"claude-cli:claude-haiku-5-5","claude-cli:claude-sonnet-5-6","gpt-6.1-terra",null,"demo"};
    static readonly string[] Paces={"En hızlı","Dengeli (adımları izleyebilirsin)","Dikkatli (yavaş yavaş gösterir)"};
    static readonly string[] ModelTitles={"Claude Haiku 5.5 (en hızlı)","Claude Sonnet 5.6","GPT-6.1 Terra (Codex)","Özel Codex modeli","Çevrimdışı örnek"};
    const int Custom=3, Demo=4;
    string Model=>modelChoice==Custom?modelName:Models[modelChoice];

    static readonly CubicEase Out=new CubicEase{EasingMode=EasingMode.EaseOut};
    static void Animate(Animatable target,DependencyProperty property,double to,int ms,double? from=null,IEasingFunction ease=null){
        var a=new DoubleAnimation(to,TimeSpan.FromMilliseconds(ms)){EasingFunction=ease??Out};
        if(from.HasValue)a.From=from.Value;
        target.BeginAnimation(property,a);
    }
    static void Animate(UIElement target,DependencyProperty property,double to,int ms,double? from=null,IEasingFunction ease=null){
        var a=new DoubleAnimation(to,TimeSpan.FromMilliseconds(ms)){EasingFunction=ease??Out};
        if(from.HasValue)a.From=from.Value;
        target.BeginAnimation(property,a);
    }

    static bool smooth;
    static void SixtyFps(){
        // WPF's default target is already 60 Hz; pin it so no timeline runs slower.
        if(smooth)return;smooth=true;
        Timeline.DesiredFrameRateProperty.OverrideMetadata(typeof(Timeline),new FrameworkPropertyMetadata{DefaultValue=60});
    }

    public Desktop(string testPrefs=null){
        SixtyFps();
        if(testPrefs!=null){
            prefs=testPrefs;
            engine=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"stage","engine");
        }
        Log.Open(Path.GetDirectoryName(prefs));
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Composer.xaml"))
            composer=(Window)XamlReader.Load(stream);
        handle=Data.Unseen(composer,ToolWindow); // never part of the screen the model sees
        HwndSource.FromHwnd(handle).AddHook(Keys);
        watch=(hook,ev,h,obj,kid,thread,time)=>{
            // A Store app that opens can come to lie above windows that are always on top, and stay there.
            if(h!=handle)SetWindowPos(handle,(IntPtr)(-1),0,0,0,0,0x13); // TOPMOST; NOSIZE|NOMOVE|NOACTIVATE
            GetWindowThreadProcessId(h,out int pid);
            if(h!=IntPtr.Zero&&pid!=self&&pid>0)before=h;
        };
        SetWinEventHook(3,3,IntPtr.Zero,watch,0,0,0); // EVENT_SYSTEM_FOREGROUND, out of context
        before=GetForegroundWindow();
        working=Loops();listening=Waves();

        composer.Activated+=(s,e)=>Look();
        Draft.TextChanged+=(s,e)=>{if(Draft.Text.Length==1)Look();Think();Refresh();};
        Draft.PreviewMouseLeftButtonDown+=(s,e)=>{if(Running&&!attending)Attend();};
        composer.Deactivated+=(s,e)=>Resume();
        Draft.PreviewKeyDown+=Typing;
        Draft.GotKeyboardFocus+=(s,e)=>Animate(Find<Border>("Halo"),UIElement.OpacityProperty,1,160);
        Draft.LostKeyboardFocus+=(s,e)=>Animate(Find<Border>("Halo"),UIElement.OpacityProperty,0,220);
        Btn("Action").Click+=(s,e)=>{if(Running&&Draft.Text.Trim()=="")Stop();else Submit();};
        Btn("NoticeAction").Click+=(s,e)=>{HideNotice();noticeAct?.Invoke();};
        Btn("Mic").PreviewMouseLeftButtonDown+=(s,e)=>{e.Handled=true;Btn("Mic").CaptureMouse();StartMic();};
        Btn("Mic").PreviewMouseLeftButtonUp+=(s,e)=>{ReleaseMic();Btn("Mic").ReleaseMouseCapture();};
        Btn("Mic").LostMouseCapture+=(s,e)=>ReleaseMic();
        foreach(var key in new[]{"Rim"})
            Find<Border>(key).MouseLeftButtonDown+=(s,e)=>{
                if(e.LeftButton!=MouseButtonState.Pressed||e.OriginalSource is TextBox)return;
                composer.DragMove();Save();
            };
        Find<Grid>("Composer").SizeChanged+=(s,e)=>{if(e.HeightChanged)Shape();};
        Find<Border>("Notice").SizeChanged+=(s,e)=>Shape();
        Find<Border>("Notice").IsVisibleChanged+=(s,e)=>Shape();
        composer.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape&&!(e.OriginalSource is TextBox)){e.Handled=true;Escape();}};
        composer.Closing+=(s,e)=>{if(!quitting){e.Cancel=true;Disappear();}};
        composer.ContextMenu=Menu();

        using(var icon=Assembly.GetExecutingAssembly().GetManifestResourceStream("Kuzgun.ico"))
            tray.Icon=new System.Drawing.Icon(icon,Forms.SystemInformation.SmallIconSize);
        tray.Text="Kuzgun";tray.Visible=true;
        tray.MouseClick+=(s,e)=>{if(e.Button==Forms.MouseButtons.Left)Toggle();};
        var menu=new Forms.ContextMenuStrip();
        menu.Items.Add("Kuzgun’u aç",null,(s,e)=>Appear());
        menu.Items.Add("Görevi durdur",null,(s,e)=>Stop());
        menu.Items.Add(LogTitle,null,(s,e)=>HandLog());
        menu.Items.Add("Çıkış",null,(s,e)=>Quit());
        tray.ContextMenuStrip=menu;

        Load();Refresh();Appear();
        Prewarm();
    }

    // Composer --------------------------------------------------------------

    void Refresh(){
        bool empty=Draft.Text.Length==0;
        Visible("Hint",empty&&!Running);Visible("Working",empty&&Running);
        Visible("Send",!Running||!empty);Visible("StopGlyph",Running&&empty);
        Btn("Action").ToolTip=Running&&empty?"Durdur (Esc × 2)":"Gönder";
        Btn("Action").IsEnabled=Running||!empty;
        Btn("Mic").IsEnabled=voice&&(child==null||op=="run"||op=="mic");
        Btn("Mic").ToolTip=hands?"Sürekli dinliyor. Kapatmak için dokun":voice?"Basılı tut ve konuş, sürekli dinlemesi için bir kez dokun"+(hotMic?"  ("+micShortcut+")":""):"Bağlam menüsünden bas-konuşu aç";
        Fit();
    }

    // The pill is as small as Skydive's and widens to both sides for what it has to show. Its window keeps
    // its size, so nothing jumps while it grows; beside the pill it is cut away and takes no clicks.
    const double Small=240, Wide=420, Around=75; // Around: what is not text in it, with both buttons
    double wide=Small,least;
    bool acting; // is there something to send or to stop?
    double Long(string text)=>text.Split('\n').Max(line=>new FormattedText(line,System.Globalization.CultureInfo.CurrentUICulture,
        FlowDirection.LeftToRight,new Typeface(composer.FontFamily,FontStyles.Normal,FontWeights.Medium,FontStretches.Normal),
        Draft.FontSize,Brushes.White,1).WidthIncludingTrailingWhitespace);
    void Fit(){
        bool act=Running||Draft.Text.Length>0;
        if(act!=acting){
            acting=act;
            var room=Find<Grid>("ActionRoom");
            Animate(room,FrameworkElement.WidthProperty,act?28:0,170);
            Animate(room,UIElement.OpacityProperty,act?1:0,act?200:90);
        }
        double need=Around+(Draft.Text.Length>0?Long(Draft.Text)+14:Running?Long(Label("WorkTitle").Text)+30:Long(Label("Hint").Text)-20);
        if(Running)least=need=Math.Max(need,least); // it does not go to and fro with every step
        need=Math.Ceiling(Math.Max(Small,Math.Min(Wide,need)));
        Draft.Width=need-Around; // at once: the words must not break while the pill is on its way
        if(need==wide)return;
        wide=need;Shape();
        var grow=new DoubleAnimation(wide,TimeSpan.FromMilliseconds(200)){EasingFunction=Out};
        grow.Completed+=(s,e)=>Shape();
        Find<Grid>("Composer").BeginAnimation(FrameworkElement.WidthProperty,grow);
    }
    void Show(string where,string words){Label(where).Text=words;Fit();}
    /// The part of the window that is there for the mouse and the eye: the pill, the notice and their shadows.
    void Shape(){
        if(composer.ActualWidth==0)return;
        var dpi=VisualTreeHelper.GetDpi(composer);
        var region=CreateRectRgn(0,0,0,0);
        foreach(var key in new[]{"Composer","Notice"}){
            var part=Find<FrameworkElement>(key);
            if(part.Visibility!=Visibility.Visible||part.ActualHeight==0)continue;
            double half=(key=="Composer"?Math.Max(wide,part.ActualWidth):part.ActualWidth)/2+10,middle=composer.ActualWidth/2;
            double top=part.TranslatePoint(new Point(),composer).Y;
            var one=CreateRectRgn((int)((middle-half)*dpi.DpiScaleX),(int)((top-8)*dpi.DpiScaleY),
                (int)Math.Ceiling((middle+half)*dpi.DpiScaleX),(int)Math.Ceiling((top+part.ActualHeight+13)*dpi.DpiScaleY));
            CombineRgn(region,region,one,2); // OR
            DeleteObject(one);
        }
        if(SetWindowRgn(handle,region,true)==0)DeleteObject(region); // else it belongs to Windows now
    }
    void Typing(object s,KeyEventArgs e){
        bool shift=(Keyboard.Modifiers&ModifierKeys.Shift)!=0;
        if(e.Key==Key.Enter&&shift){
            int at=Draft.CaretIndex;Draft.Text=Draft.Text.Insert(at,"\n");Draft.CaretIndex=at+1;e.Handled=true;
        }else if(e.Key==Key.Enter){e.Handled=true;Submit();}
        else if(e.Key==Key.Escape){e.Handled=true;Escape();}
    }
    void Escape(){
        if(Running&&Draft.Text!=""){Draft.Clear();return;}
        if(Running){Stop();return;}
        if(Draft.Text!="")Draft.Clear();else Disappear();
    }
    void Appear(){
        bool shown=composer.IsVisible;
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)&~NoActivate);
        composer.Opacity=shown?composer.Opacity:0;
        composer.Show();composer.Activate();
        Draft.Focus();
        if(Running)Attend();
        if(shown)return;
        var scale=Find<ScaleTransform>("ComposerScale");
        var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.35};
        Animate(scale,ScaleTransform.ScaleXProperty,1,260,.94,spring);
        Animate(scale,ScaleTransform.ScaleYProperty,1,260,.94,spring);
        Animate(composer,UIElement.OpacityProperty,1,180,0);
    }
    void Disappear(){
        if(!composer.IsVisible)return;
        var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(130)){EasingFunction=Out};
        fade.Completed+=(s,e)=>{if(composer.Opacity==0){composer.Hide();composer.BeginAnimation(UIElement.OpacityProperty,null);composer.Opacity=1;}};
        composer.BeginAnimation(UIElement.OpacityProperty,fade);
    }
    void Toggle(){
        if(composer.IsVisible&&composer.IsActive&&!Running)Disappear();else Appear();
    }
    /// The user turns to the composer while a task runs: the task holds still until they are done.
    void Attend(){
        if(!attending)Write(new{op="hold"});
        attending=true;
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)&~NoActivate);
        composer.Activate();Draft.Focus();
    }
    void Resume(){
        if(!attending)return;
        attending=false;
        if(!Running)return;
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)|NoActivate);
        Write(new{op="free"});
    }
    /// What the engine gets for a text: the last exchanges first, so a follow-up keeps its meaning.
    string Compose(string text){
        string context=Context();
        return context.Length+text.Length>4000?text:context+text;
    }
    /// The waiting engine thinks the request through while it is being typed.
    void Think(){
        if(!sending&&child==null&&spare!=null)Send(spare,new{op="draft",text=Compose(Draft.Text.Trim()),model=Model,front=before.ToInt64(),pill=PillAt()});
    }

    readonly System.Collections.Generic.Queue<string> due=new System.Collections.Generic.Queue<string>();
    DispatcherTimer later;int waits;
    /// It starts as if the user had asked for it, when nothing else goes on.
    void Due(){
        later?.Stop();later=null;
        if(due.Count==0||quitting)return;
        string typed=composer.IsVisible?Draft.Text:"";
        if(child!=null||micHeld||typed.Trim()!=""&&++waits<15){ // somebody types: a minute's patience
            later=new DispatcherTimer{Interval=TimeSpan.FromSeconds(4)};
            later.Tick+=(s,e)=>Due();later.Start();
            return;
        }
        if(!composer.IsVisible)Appear();
        waits=0;
        Submit(due.Dequeue(),false,true);
        if(typed.Trim()!=""){sending=true;Draft.Text=typed;Draft.CaretIndex=typed.Length;sending=false;}
        if(due.Count>0)Due();
    }

    /// spoken: the words came from this engine's microphone; it runs them too.
    void Submit(string text=null,bool spoken=false,bool timed=false){
        bool change=Running; // said to the running task
        if(child!=null&&!spoken&&!change)return;
        text=(text??Draft.Text).Trim();
        if(text=="")return;
        Log.Write((change?"görev sırasında istek":"istek")+(spoken?" (sesli)":"")+", "+Model+": "+text);
        answered=false;
        HideNotice();
        if(change){
            Say("user",text);
            attending=false; // the request itself lets the task go on
            Draft.Clear();Sweep();
            Show("WorkTitle","“"+text+"”");
            Yield();
            Write(new{op="run",text,model=Model,spoken,pace,front=before.ToInt64(),pill=PillAt(),n=++serial});
            return;
        }
        lastTask=text;overlay.Clear();
        string whole=Compose(text);
        Say("user",text);
        var request=new{op="run",text=whole,model=Model,spoken,timed,pace,front=before.ToInt64(),pill=PillAt(),n=++serial};
        sending=true;Draft.Clear();sending=false; // no empty draft: this one is about to be sent
        Sweep();
        if(child!=null)op="run"; // the engine that heard it; before the working view: it reads Running
        SetRunning(true,spoken?"“"+text+"”":"Ekrana bakıyor…");
        overlay.Cursor.Appear(Dock());
        Yield();
        if(child!=null){started=false;Write(request);Limit(child);}
        else Start("run",request);
    }
    void Sweep(){
        var glow=Find<Border>("Glow");var shift=Find<TranslateTransform>("GlowShift");
        double half=Math.Max(80,(wide-28)/2);
        Animate(shift,TranslateTransform.XProperty,half,620,-half,new SineEase{EasingMode=EasingMode.EaseInOut});
        var flash=new DoubleAnimationUsingKeyFrames{Duration=TimeSpan.FromMilliseconds(620)};
        flash.KeyFrames.Add(new EasingDoubleKeyFrame(1,KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(160))));
        flash.KeyFrames.Add(new EasingDoubleKeyFrame(0,KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(620))));
        glow.BeginAnimation(UIElement.OpacityProperty,flash);
    }
    /// Where the agent cursor rests: just under the composer's left end.
    Point Dock()=>new Point(composer.Left+(composer.Width-wide)/2+18,composer.Top+54);
    /// The composer as it is seen, with its notice: captions keep clear of it.
    /// The pill in screen pixels, for the engine: no screenshot shows it.
    double[] PillAt(){var p=Pill();var d=VisualTreeHelper.GetDpi(composer);return new[]{p.X*d.DpiScaleX,p.Y*d.DpiScaleY,p.Width*d.DpiScaleX,p.Height*d.DpiScaleY};}
    Rect Pill()=>new Rect(composer.Left+(composer.Width-wide)/2,composer.Top+10,wide,Math.Max(36,composer.ActualHeight-28));
    /// The last exchanges of the mini chat, so a follow-up keeps its meaning.
    string Context(){
        if(history.Count==0)return "";
        var lines=history.Skip(Math.Max(0,history.Count-4)).Select(l=>l.Length>600?l.Substring(0,600)+"…":l);
        return "Önceki konuşma (bağlam):\n"+string.Join("\n",lines)+"\n\nYeni istek: ";
    }
    /// The task runs on the window the user was in: give focus back to it and stay unfocusable.
    void Yield(){
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)|NoActivate);
        Keyboard.ClearFocus();
        if(before!=IntPtr.Zero&&IsWindow(before)&&IsWindowVisible(before)&&!IsIconic(before)){SetForegroundWindow(before);return;}
        for(IntPtr h=GetWindow(handle,2);h!=IntPtr.Zero;h=GetWindow(h,2)){ // GW_HWNDNEXT
            if(!IsWindowVisible(h)||IsIconic(h)||(GetWindowLong(h,ExStyle)&ToolWindow)!=0)continue;
            GetWindowThreadProcessId(h,out int pid);
            if(pid==self||pid<=0)continue;
            SetForegroundWindow(h);break;
        }
    }
    void SetRunning(bool on,string title=""){
        least=0;
        if(on){Label("WorkTitle").Text=title;working.Begin(composer,true);}
        else{
            working.Stop(composer);
            // 0x20: an engine that ended while its click went through the pill (winapps.py, let_through).
            SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)&~(NoActivate|0x20));
        }
        Refresh();
    }
    Storyboard Loops(){
        var board=new Storyboard();
        var spin=new DoubleAnimation(0,360,TimeSpan.FromSeconds(1)){RepeatBehavior=RepeatBehavior.Forever};
        Storyboard.SetTargetName(spin,"Spin");Storyboard.SetTargetProperty(spin,new PropertyPath(RotateTransform.AngleProperty));
        // A bright band crosses the title in 2.4 s and rests for 1.2 s.
        var band=new DoubleAnimationUsingKeyFrames{Duration=TimeSpan.FromSeconds(3.6),RepeatBehavior=RepeatBehavior.Forever};
        band.KeyFrames.Add(new LinearDoubleKeyFrame(-1,KeyTime.FromTimeSpan(TimeSpan.Zero)));
        band.KeyFrames.Add(new EasingDoubleKeyFrame(1,KeyTime.FromTimeSpan(TimeSpan.FromSeconds(2.4)),new SineEase{EasingMode=EasingMode.EaseInOut}));
        band.KeyFrames.Add(new LinearDoubleKeyFrame(1,KeyTime.FromTimeSpan(TimeSpan.FromSeconds(3.6))));
        Storyboard.SetTargetName(band,"Shimmer");Storyboard.SetTargetProperty(band,new PropertyPath(TranslateTransform.XProperty));
        board.Children.Add(spin);board.Children.Add(band);
        return board;
    }
    Storyboard Waves(){
        var board=new Storyboard();
        double[] periods={.42,.31,.37,.47};
        for(int i=0;i<4;i++){
            var bar=new DoubleAnimation(.2,1,TimeSpan.FromSeconds(periods[i])){AutoReverse=true,RepeatBehavior=RepeatBehavior.Forever,
                EasingFunction=new SineEase{EasingMode=EasingMode.EaseInOut},BeginTime=TimeSpan.FromMilliseconds(70*i)};
            Storyboard.SetTargetName(bar,"Bar"+i);Storyboard.SetTargetProperty(bar,new PropertyPath(ScaleTransform.ScaleYProperty));
            board.Children.Add(bar);
        }
        return board;
    }
    void Listening(bool on){
        Visible("Wave",on);Visible("MicGlyph",!on);
        if(on)listening.Begin(composer,true);else listening.Stop(composer);
    }

    // Conversation memory (no chat panel: the agent's words appear only on the screen) ------

    void Say(string who,string text){
        if(string.IsNullOrWhiteSpace(text))return;
        history.Add((who=="user"?"Kullanıcı: ":"Kuzgun: ")+text.Trim());
        while(history.Count>8)history.RemoveAt(0);
    }
    void ClearChat(){history.Clear();overlay.Caption.Fade();}
    void Notice(string text,string icon="\uE946",bool retry=false,int ms=0,string button=null,Action act=null){
        Log.Write("bildirim: "+text);
        noticeTimer?.Stop();
        Label("NoticeText").Text=text;Label("NoticeIcon").Text=icon;
        if(act==null&&retry&&lastTask!=""){button="Tekrar dene";act=()=>Submit(lastTask);}
        noticeAct=act;Btn("NoticeAction").Content=button;
        Visible("NoticeAction",act!=null);
        var pill=Find<Border>("Notice");
        if(pill.Visibility!=Visibility.Visible){
            pill.Visibility=Visibility.Visible;
            Animate(Find<TranslateTransform>("NoticeShift"),TranslateTransform.YProperty,0,220,-6);
            Animate(pill,UIElement.OpacityProperty,1,180,0);
        }
        if(ms>0)noticeTimer=Data.Later(ms,HideNotice);
        if(!composer.IsVisible)Appear();
    }
    void HideNotice(){
        noticeTimer?.Stop();
        var pill=Find<Border>("Notice");
        if(pill.Visibility!=Visibility.Visible)return;
        var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(140));
        fade.Completed+=(s,e)=>{if(pill.Opacity==0)pill.Visibility=Visibility.Collapsed;};
        pill.BeginAnimation(UIElement.OpacityProperty,fade);
    }

    // Menu and preferences ------------------------------------------------

    const string Opens="ctrl+alt+f";
    string back="",ink="",opens=Opens; // the pill's colours ("" is how it came) and the shortcut that shows it

    /// The pill in the colours the user asked for; text no one chose is light or dark, whichever can be read.
    void Dress(){
        Color of(string text,Color otherwise){
            try{return text==""?otherwise:(Color)ColorConverter.ConvertFromString(text);}catch(Exception){return otherwise;}
        }
        var ground=of(back,Color.FromRgb(0x21,0x22,0x26));
        var words=of(ink,Light(ground)<140?Colors.White:Color.FromRgb(0x16,0x17,0x1A));
        Color at(Color c,byte alpha)=>Color.FromArgb(alpha,c.R,c.G,c.B);
        composer.Resources["Material"]=new SolidColorBrush(at(ground,0xF5));
        composer.Resources["Ink"]=new SolidColorBrush(at(words,0xF2));
        composer.Resources["Secondary"]=new SolidColorBrush(at(words,0x9E));
        composer.Resources["Stroke"]=new SolidColorBrush(at(words,0x3A));
        Find<GradientStop>("Dim0").Color=Find<GradientStop>("Dim1").Color=at(words,0x8C);
        Find<GradientStop>("Lit").Color=words;
    }
    static double Light(Color c)=>.299*c.R+.587*c.G+.114*c.B;

    /// What the user asked for in a sentence: {back, text, keys}, or all as it came.
    void Change(Map d){
        if(d.S("reset")!="")back=ink="";
        if(d.S("back")!=""){
            back=d.S("back");
            try{if(ink!=""&&Math.Abs(Light((Color)ColorConverter.ConvertFromString(ink))-Light((Color)ColorConverter.ConvertFromString(back)))<70)ink="";}
            catch(Exception){}
        }
        if(d.S("text")!="")ink=d.S("text");
        if(d.S("keys")!=""&&!OpenWith(d.S("keys"))){
            OpenWith(opens);
            Notice("Bu kısayol kullanılamıyor; eskisi geçerli.",Warn,ms:4000);
        }
        Dress();Save();
    }
    bool OpenWith(string keys){
        uint mods=0x4000,key=0; // no repeat
        foreach(var part in keys.ToLowerInvariant().Split('+')){
            if(part=="ctrl")mods|=2;else if(part=="alt")mods|=1;else if(part=="shift")mods|=4;else if(part=="win")mods|=8;
            else if(part=="space")key=0x20;
            else if(part.Length==1&&(part[0]>='a'&&part[0]<='z'||part[0]>='0'&&part[0]<='9'))key=char.ToUpperInvariant(part[0]);
            else if(part.Length>1&&part[0]=='f'&&int.TryParse(part.Substring(1),out int n)&&n>0&&n<=12)key=(uint)(0x6F+n);
            else return false;
        }
        if(key==0||mods==0x4000&&key<0x70)return false;
        UnregisterHotKey(handle,1);
        if(!RegisterHotKey(handle,1,mods,key))return false;
        opens=keys;
        return true;
    }

    ContextMenu Menu(){
        var menu=new ContextMenu();
        var models=new MenuItem{Header="Model"};
        var name=new TextBox{Width=170,Text=modelName,ToolTip="Hesabındaki Codex model kimliği"};
        for(int i=0;i<Models.Length;i++){
            int j=i;
            var item=new MenuItem{Header=ModelTitles[i],IsCheckable=true,StaysOpenOnClick=j==Custom};
            item.Click+=(s,e)=>{if(j==Custom&&modelName=="")return;modelChoice=j;Save();Switch();};
            models.Items.Add(item);
            if(j==Custom)models.Items.Add(new MenuItem{Header=name,StaysOpenOnClick=true});
        }
        name.TextChanged+=(s,e)=>{
            var text=name.Text.Trim();
            if(System.Text.RegularExpressions.Regex.IsMatch(text,@"^[a-zA-Z0-9._-]{0,80}$")){modelName=text;if(text!="")modelChoice=Custom;Save();DropSpare();if(child==null)CloseMic();}
        };
        models.SubmenuOpened+=(s,e)=>{
            name.Text=modelName;
            for(int i=0,k=0;i<models.Items.Count;i++)
                if(models.Items[i] is MenuItem m&&m.IsCheckable)m.IsChecked=k++==modelChoice;
        };
        var speed=new MenuItem{Header="Hareket hızı"};
        for(int i=0;i<Paces.Length;i++){
            int j=i;
            var item=new MenuItem{Header=Paces[i],IsCheckable=true};
            item.Click+=(s,e)=>{pace=j;Save();};
            speed.Items.Add(item);
        }
        speed.SubmenuOpened+=(s,e)=>{for(int i=0;i<Paces.Length;i++)((MenuItem)speed.Items[i]).IsChecked=i==pace;};
        var talk=new MenuItem{Header="Bas-konuş",IsCheckable=true};
        var local=new MenuItem{Header="Sesi bu bilgisayarda çöz (daha az doğru)",IsCheckable=true};
        menu.Opened+=(s,e)=>{talk.IsChecked=voice;local.IsChecked=offline;};
        local.Click+=(s,e)=>{offline=local.IsChecked;Save();};
        talk.Click+=(s,e)=>{voice=talk.IsChecked;Save();};
        void add(string header,Action a){var m=new MenuItem{Header=header};m.Click+=(s,e)=>a();menu.Items.Add(m);}
        menu.Items.Add(models);menu.Items.Add(speed);menu.Items.Add(talk);menu.Items.Add(local);
        add("Bağlantıyı denetle",()=>Start("account",new{op="account",model=Model}));
        add("Konuşmayı unut",ClearChat);
        add("Aklında tuttukları…",OpenMemory);
        add(LogTitle,HandLog);
        var hush=new MenuItem{Header="Canlı altyazıyı kapat"};
        hush.Click+=(s,e)=>{Send(child??spare,new{op="hush"});overlay.Subtitles.Say("");};
        menu.Opened+=(s,e)=>hush.Visibility=overlay.Subtitles.IsVisible?Visibility.Visible:Visibility.Collapsed;
        menu.Items.Add(hush);
        menu.Items.Add(new Separator());
        add("Gizle",Disappear);
        add("Kuzgun’dan çık",Quit);
        return menu;
    }
    /// What Kuzgun was asked to keep in mind (memory.py): the user can read and change it.
    void OpenMemory(){
        try{
            var file=Path.Combine(Path.GetDirectoryName(prefs),"memory.txt");
            if(!File.Exists(file)){Directory.CreateDirectory(Path.GetDirectoryName(file));File.WriteAllText(file,"");}
            Process.Start("notepad.exe","\""+file+"\"");
        }catch(Exception){}
    }
    const string LogTitle="Log dosyasını masaüstüne çıkar";
    /// A copy of the log to send to someone: on the desktop, and ready to be pasted into a chat.
    void HandLog(){
        try{
            var copy=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                "Kuzgun-log "+DateTime.Now.ToString("yyyy-MM-dd HH.mm.ss")+".txt");
            Log.Copy(copy);
            bool pasted=true;
            try{Clipboard.SetFileDropList(new System.Collections.Specialized.StringCollection{copy});}
            catch(System.Runtime.InteropServices.ExternalException){pasted=false;} // another program holds the clipboard
            Notice("Log masaüstünde."+(pasted?" Kopyalandı da: WhatsApp’ta sohbete yapıştırıp gönder.":""),Ok,ms:9000);
        }catch(Exception ex){Fail("Log çıkarılamadı. "+ex.Message);}
    }
    void Preferences(){
        UnregisterHotKey(handle,2);
        hotMic=false;
        if(voice){
            foreach(var candidate in new[]{
                new {mods=0x4003u,key=32,name="Ctrl + Alt + Boşluk"},
                new {mods=0x4006u,key=32,name="Ctrl + Shift + Boşluk"},
                new {mods=0x4003u,key=86,name="Ctrl + Alt + V"}}){
                if(!RegisterHotKey(handle,2,candidate.mods,(uint)candidate.key))continue;
                hotMic=true;micKey=candidate.key;micShortcut=candidate.name;break;
            }
        }
        Refresh();
    }
    const int Place=2; // a place saved for the wide pill of before does not count for this one
    void Save(){
        Preferences();
        try{
            Directory.CreateDirectory(Path.GetDirectoryName(prefs));
            File.WriteAllText(prefs,json.Serialize(new{voice,offline,pace,back,ink,opens,place=Place,planner=modelChoice,name=modelName,left=composer.Left,top=composer.Top}));
        }catch(Exception){}
    }
    void Load(){
        Map d=new Map();
        try{ d=json.Deserialize<Map>(File.ReadAllText(prefs))??new Map(); }catch(Exception){}
        voice=d.S("voice")!="False";offline=d.S("offline")=="True";
        modelName=d.S("name");
        if(!System.Text.RegularExpressions.Regex.IsMatch(modelName,@"^[a-zA-Z0-9._-]{0,80}$"))modelName="";
        // "planner" replaces the old "model" key; anything unknown starts on the fastest model.
        pace=int.TryParse(d.S("pace"),out int p)&&p>=0&&p<Paces.Length?p:0;
        modelChoice=int.TryParse(d.S("planner"),out int c)&&c>=0&&c<Models.Length&&(c!=Custom||modelName!="")?c:0;
        back=d.S("back");ink=d.S("ink");
        toggle=d.S("opens")!=""&&OpenWith(d.S("opens"))||OpenWith(Opens);
        Dress();
        var area=SystemParameters.WorkArea;
        double left=d.N("left",double.NaN),top=d.N("top",double.NaN);
        bool onScreen=d.N("place")==Place&&!double.IsNaN(left)&&!double.IsNaN(top)&&
            left>=SystemParameters.VirtualScreenLeft-140&&left<=SystemParameters.VirtualScreenLeft+SystemParameters.VirtualScreenWidth-170&&
            top>=SystemParameters.VirtualScreenTop-20&&top<=SystemParameters.VirtualScreenTop+SystemParameters.VirtualScreenHeight-60;
        composer.Left=onScreen?left:area.Left+(area.Width-composer.Width)/2;
        composer.Top=onScreen?top:area.Top+8; // the pill itself 18 below the edge, where Skydive has it
        Preferences();
    }

    // Shortcuts and voice ---------------------------------------------------

    IntPtr Keys(IntPtr h,int msg,IntPtr w,IntPtr l,ref bool handled){
        if(msg==0x312){
            if((int)w==1) Toggle();
            else if((int)w==2&&!micHeld&&(hands||child==null||Running)){
                StartMic();
                timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(16)};
                timer.Tick+=(s,e)=>{if((GetAsyncKeyState(micKey)&0x8000)==0 || !micHeld)ReleaseMic();};
                timer.Start();
            }
        }
        return IntPtr.Zero;
    }
    void StartMic(){
        if(hands){CloseMic();return;}
        if(micHeld||!voice||(child!=null&&!Running))return;
        micHeld=true;pressed=DateTime.UtcNow;
        var request=new{op="mic",front=before.ToInt64(),pill=PillAt(),before=Running?"":Compose(Draft.Text==""?"":Draft.Text.Trim()+" "),offline};
        if(Running){Write(request);return;} // said to the running task
        if(!composer.IsVisible)Appear();
        Start("mic",request);
    }
    const int TapMs=300;
    DateTime pressed;
    void ReleaseMic(){
        timer?.Stop();
        if(!micHeld)return;
        micHeld=false;
        if((DateTime.UtcNow-pressed).TotalMilliseconds>TapMs){Write(new{op="release"});return;}
        hands=true; // a tap: every sentence is a request, until the next tap
        Write(new{op="hands"});
        if(op=="mic"){started=true;Idle();}
        Listening(true);Heard("Dinleniyor…");Refresh();
    }
    void CloseMic(){
        if(!hands)return;
        hands=false;
        Send(child??spare,new{op="release"});
        Listening(false);Label("Hint").Text="Bilgisayarı kontrol et";Refresh();
    }

    void Quit(){
        quitting=true;DropSpare();Stop();
        if(child==null)Shutdown();
    }
    void Shutdown(){
        tray.Visible=false;tray.Dispose();UnregisterHotKey(handle,1);UnregisterHotKey(handle,2);
        Application.Current.Shutdown();
    }
    [STAThread] static void Main(string[] args){
        using(var mutex=new System.Threading.Mutex(true,@"Local\FreefallDesktopNative",out bool owner)){
            if(!owner){if(!args.Contains("--zamanli"))MessageBox.Show("Kuzgun zaten açık.");return;} // Windows opens it for a timed task
            var app=new Application{ShutdownMode=ShutdownMode.OnExplicitShutdown};
            app.DispatcherUnhandledException+=(s,e)=>{
                e.Handled=true;Log.Write("HATA "+e.Exception);
                MessageBox.Show(e.Exception.GetBaseException().Message,"Kuzgun • Hata");
                app.Shutdown(1);
            };
            try{new Desktop();app.Run();}
            catch(Exception ex){Log.Write("HATA "+ex);MessageBox.Show(ex.GetBaseException().Message,"Kuzgun");}
        }
    }
}
