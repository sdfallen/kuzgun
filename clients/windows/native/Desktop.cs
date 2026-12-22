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

    const int ExStyle=-20, NoActivate=0x08000000, ToolWindow=0x80;
    readonly Window composer;
    readonly string engine=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"engine");
    readonly Overlay overlay=new Overlay();
    readonly Forms.NotifyIcon tray=new Forms.NotifyIcon();
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    readonly string prefs=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"FreefallDesktop","prefs.json");
    readonly int self=Process.GetCurrentProcess().Id;
    readonly IntPtr handle;
    bool signedIn,quitting,hotMic,micHeld,started,failed,answered,toggle,voice=true;
    int micKey,modelChoice;
    string op,lastTask="",modelName="",micShortcut="";
    Process child;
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
    static readonly string[] Models={"claude-cli:claude-haiku-5-5","claude-cli:claude-sonnet-5-5","gpt-6.1-terra",null,"demo"};
    static readonly string[] ModelTitles={"Claude Haiku 5.5 (en hızlı)","Claude Sonnet 5.5","GPT-6.1 Terra (Codex)","Özel Codex modeli","Çevrimdışı örnek"};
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
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Composer.xaml"))
            composer=(Window)XamlReader.Load(stream);
        handle=new WindowInteropHelper(composer).EnsureHandle();
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)|ToolWindow);
        SetWindowDisplayAffinity(handle,0x11); // never part of the screen the model sees
        HwndSource.FromHwnd(handle).AddHook(Keys);
        toggle=RegisterHotKey(handle,1,0x4003,0x46); // Ctrl+Alt+F
        watch=(hook,ev,h,obj,kid,thread,time)=>{
            GetWindowThreadProcessId(h,out int pid);
            if(h!=IntPtr.Zero&&pid!=self&&pid>0)before=h;
        };
        SetWinEventHook(3,3,IntPtr.Zero,watch,0,0,0); // EVENT_SYSTEM_FOREGROUND, out of context
        before=GetForegroundWindow();
        working=Loops();listening=Waves();

        composer.Activated+=(s,e)=>Look();
        Draft.TextChanged+=(s,e)=>{if(Draft.Text.Length==1)Look();Refresh();};
        Draft.PreviewKeyDown+=Typing;
        Draft.GotKeyboardFocus+=(s,e)=>Animate(Find<Border>("Halo"),UIElement.OpacityProperty,1,160);
        Draft.LostKeyboardFocus+=(s,e)=>Animate(Find<Border>("Halo"),UIElement.OpacityProperty,0,220);
        Btn("Action").Click+=(s,e)=>{if(Running)Stop();else Submit();};
        Btn("NoticeAction").Click+=(s,e)=>{HideNotice();noticeAct?.Invoke();};
        Btn("Mic").PreviewMouseLeftButtonDown+=(s,e)=>{e.Handled=true;Btn("Mic").CaptureMouse();StartMic();};
        Btn("Mic").PreviewMouseLeftButtonUp+=(s,e)=>{ReleaseMic();Btn("Mic").ReleaseMouseCapture();};
        Btn("Mic").LostMouseCapture+=(s,e)=>ReleaseMic();
        foreach(var key in new[]{"Rim"})
            Find<Border>(key).MouseLeftButtonDown+=(s,e)=>{
                if(e.LeftButton!=MouseButtonState.Pressed||e.OriginalSource is TextBox)return;
                composer.DragMove();Save();
            };
        composer.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape&&!(e.OriginalSource is TextBox)){e.Handled=true;Escape();}};
        composer.Closing+=(s,e)=>{if(!quitting){e.Cancel=true;Disappear();}};
        composer.ContextMenu=Menu();

        tray.Icon=System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        tray.Text="Freefall";tray.Visible=true;
        tray.MouseClick+=(s,e)=>{if(e.Button==Forms.MouseButtons.Left)Toggle();};
        var menu=new Forms.ContextMenuStrip();
        menu.Items.Add("Freefall’ı aç",null,(s,e)=>Appear());
        menu.Items.Add("Görevi durdur",null,(s,e)=>Stop());
        menu.Items.Add("Çıkış",null,(s,e)=>Quit());
        tray.ContextMenuStrip=menu;

        Load();Refresh();Appear();
        Prewarm();
    }

    // Composer --------------------------------------------------------------

    void Refresh(){
        bool empty=Draft.Text.Length==0;
        Visible("Hint",empty&&!Running);
        Visible("Send",!Running);Visible("StopGlyph",Running);
        Btn("Action").ToolTip=Running?"Durdur":"Gönder";
        Btn("Action").IsEnabled=Running||!empty;
        Btn("Mic").IsEnabled=voice&&child==null;
        Btn("Mic").ToolTip=voice?"Basılı tut ve konuş"+(hotMic?"  ("+micShortcut+")":""):"Bağlam menüsünden bas-konuşu aç";
    }
    void Typing(object s,KeyEventArgs e){
        bool shift=(Keyboard.Modifiers&ModifierKeys.Shift)!=0;
        if(e.Key==Key.Enter&&shift){
            int at=Draft.CaretIndex;Draft.Text=Draft.Text.Insert(at,"\n");Draft.CaretIndex=at+1;e.Handled=true;
        }else if(e.Key==Key.Enter){e.Handled=true;Submit();}
        else if(e.Key==Key.Escape){e.Handled=true;Escape();}
    }
    void Escape(){
        if(Running){Stop();return;}
        if(Draft.Text!="")Draft.Clear();else Disappear();
    }
    void Appear(){
        bool shown=composer.IsVisible;
        SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)&~NoActivate);
        composer.Opacity=shown?composer.Opacity:0;
        composer.Show();composer.Activate();
        if(!Running)Draft.Focus();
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

    /// spoken: the words came from this engine's microphone; it runs them too.
    void Submit(string text=null,bool spoken=false){
        if(child!=null&&!spoken)return;
        text=(text??Draft.Text).Trim();
        if(text=="")return;
        lastTask=text;answered=false;
        HideNotice();overlay.Clear();
        string context=Context();
        if(context.Length+text.Length>4000)context="";
        Say("user",text);
        Draft.Clear();
        Sweep();
        if(spoken)op="run"; // before the working view: it reads Running
        SetRunning(true,spoken?"“"+text+"”":"Ekrana bakıyor…");
        overlay.Cursor.Appear(Dock());
        Yield();
        var request=new{op="run",text=context+text,model=Model,spoken};
        if(spoken){started=false;Write(request);Limit(child);}
        else Start("run",request);
    }
    void Sweep(){
        var glow=Find<Border>("Glow");var shift=Find<TranslateTransform>("GlowShift");
        double half=Math.Max(80,(composer.ActualWidth-60)/2);
        Animate(shift,TranslateTransform.XProperty,half,620,-half,new SineEase{EasingMode=EasingMode.EaseInOut});
        var flash=new DoubleAnimationUsingKeyFrames{Duration=TimeSpan.FromMilliseconds(620)};
        flash.KeyFrames.Add(new EasingDoubleKeyFrame(1,KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(160))));
        flash.KeyFrames.Add(new EasingDoubleKeyFrame(0,KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(620))));
        glow.BeginAnimation(UIElement.OpacityProperty,flash);
    }
    /// Where the agent cursor rests: just under the composer's left end.
    Point Dock()=>new Point(composer.Left+34,composer.Top+58);
    /// Where captions go before the cursor has moved: under the composer.
    Point Below()=>new Point(composer.Left+composer.ActualWidth/2,composer.Top+composer.ActualHeight-8);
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
        Visible("Task",!on);Visible("Working",on);
        if(on){Label("WorkTitle").Text=title;working.Begin(composer,true);}
        else{
            working.Stop(composer);
            SetWindowLong(handle,ExStyle,GetWindowLong(handle,ExStyle)&~NoActivate);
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
        history.Add((who=="user"?"Kullanıcı: ":"Freefall: ")+text.Trim());
        while(history.Count>8)history.RemoveAt(0);
    }
    void ClearChat(){history.Clear();overlay.Caption.Fade();}
    void Notice(string text,string icon="\uE946",bool retry=false,int ms=0,string button=null,Action act=null){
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

    ContextMenu Menu(){
        var menu=new ContextMenu();
        var models=new MenuItem{Header="Model"};
        var name=new TextBox{Width=170,Text=modelName,ToolTip="Hesabındaki Codex model kimliği"};
        for(int i=0;i<Models.Length;i++){
            int j=i;
            var item=new MenuItem{Header=ModelTitles[i],IsCheckable=true,StaysOpenOnClick=j==Custom};
            item.Click+=(s,e)=>{if(j==Custom&&modelName=="")return;modelChoice=j;Save();DropSpare();Prewarm();};
            models.Items.Add(item);
            if(j==Custom)models.Items.Add(new MenuItem{Header=name,StaysOpenOnClick=true});
        }
        name.TextChanged+=(s,e)=>{
            var text=name.Text.Trim();
            if(System.Text.RegularExpressions.Regex.IsMatch(text,@"^[a-zA-Z0-9._-]{0,80}$")){modelName=text;if(text!="")modelChoice=Custom;Save();DropSpare();}
        };
        models.SubmenuOpened+=(s,e)=>{
            name.Text=modelName;
            for(int i=0,k=0;i<models.Items.Count;i++)
                if(models.Items[i] is MenuItem m&&m.IsCheckable)m.IsChecked=k++==modelChoice;
        };
        var talk=new MenuItem{Header="Bas-konuş",IsCheckable=true};
        menu.Opened+=(s,e)=>talk.IsChecked=voice;
        talk.Click+=(s,e)=>{voice=talk.IsChecked;Save();};
        void add(string header,Action a){var m=new MenuItem{Header=header};m.Click+=(s,e)=>a();menu.Items.Add(m);}
        menu.Items.Add(models);menu.Items.Add(talk);
        add("Bağlantıyı denetle",()=>Start("account",new{op="account",model=Model}));
        add("Konuşmayı unut",ClearChat);
        menu.Items.Add(new Separator());
        add("Gizle",Disappear);
        add("Freefall’dan çık",Quit);
        return menu;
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
    void Save(){
        Preferences();
        try{
            Directory.CreateDirectory(Path.GetDirectoryName(prefs));
            File.WriteAllText(prefs,json.Serialize(new{voice,planner=modelChoice,name=modelName,left=composer.Left,top=composer.Top}));
        }catch(Exception){}
    }
    void Load(){
        Map d=new Map();
        try{ d=json.Deserialize<Map>(File.ReadAllText(prefs))??new Map(); }catch(Exception){}
        voice=d.S("voice")!="False";
        modelName=d.S("name");
        if(!System.Text.RegularExpressions.Regex.IsMatch(modelName,@"^[a-zA-Z0-9._-]{0,80}$"))modelName="";
        // "planner" replaces the old "model" key; anything unknown starts on the fastest model.
        modelChoice=int.TryParse(d.S("planner"),out int c)&&c>=0&&c<Models.Length&&(c!=Custom||modelName!="")?c:0;
        var area=SystemParameters.WorkArea;
        double left=d.N("left",double.NaN),top=d.N("top",double.NaN);
        bool onScreen=!double.IsNaN(left)&&!double.IsNaN(top)&&
            left>=SystemParameters.VirtualScreenLeft-100&&left<=SystemParameters.VirtualScreenLeft+SystemParameters.VirtualScreenWidth-120&&
            top>=SystemParameters.VirtualScreenTop-20&&top<=SystemParameters.VirtualScreenTop+SystemParameters.VirtualScreenHeight-60;
        composer.Left=onScreen?left:area.Left+(area.Width-composer.Width)/2;
        composer.Top=onScreen?top:area.Top+area.Height*.12;
        Preferences();
    }

    // Shortcuts and voice ---------------------------------------------------

    IntPtr Keys(IntPtr h,int msg,IntPtr w,IntPtr l,ref bool handled){
        if(msg==0x312){
            if((int)w==1) Toggle();
            else if((int)w==2&&child==null){
                StartMic();
                timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(16)};
                timer.Tick+=(s,e)=>{if((GetAsyncKeyState(micKey)&0x8000)==0 || !micHeld)ReleaseMic();};
                timer.Start();
            }
        }
        return IntPtr.Zero;
    }
    void StartMic(){
        if(child!=null||!voice)return;
        micHeld=true;
        if(!composer.IsVisible)Appear();
        Start("mic",new{op="mic",front=before.ToInt64()});
    }
    void ReleaseMic(){
        timer?.Stop();
        if(micHeld){micHeld=false;if(op=="mic")Write(new{op="release"});}
    }

    void Quit(){
        quitting=true;DropSpare();Stop();
        if(child==null)Shutdown();
    }
    void Shutdown(){
        tray.Visible=false;tray.Dispose();UnregisterHotKey(handle,1);UnregisterHotKey(handle,2);
        Application.Current.Shutdown();
    }
    [STAThread] static void Main(){
        using(var mutex=new System.Threading.Mutex(true,@"Local\FreefallDesktopNative",out bool owner)){
            if(!owner){MessageBox.Show("Freefall zaten açık. Ctrl + Alt + F ile aç.");return;}
            var app=new Application{ShutdownMode=ShutdownMode.OnExplicitShutdown};
            app.DispatcherUnhandledException+=(s,e)=>{
                e.Handled=true;
                MessageBox.Show(e.Exception.GetBaseException().Message,"Freefall • Hata");
                app.Shutdown(1);
            };
            try{new Desktop();app.Run();}
            catch(Exception ex){MessageBox.Show(ex.GetBaseException().Message,"Freefall");}
        }
    }
}
