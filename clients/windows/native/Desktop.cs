using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Threading;
using Forms=System.Windows.Forms;
using Map=System.Collections.Generic.Dictionary<string,object>;

partial class Desktop {
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint flags,uint key);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr hwnd,int cmd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd,StringBuilder title,int size);
    delegate bool EnumProc(IntPtr hwnd,IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc fn,IntPtr l);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();

    readonly Window panel;
    readonly string engine=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"engine");
    readonly Overlay overlay=new Overlay();
    readonly Forms.NotifyIcon tray=new Forms.NotifyIcon();
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    readonly string prefs=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"FreefallDesktop","prefs.json");
    readonly int self=Process.GetCurrentProcess().Id;
    readonly string[] choices={"Dry","Guide","BackgroundMode","Drive"};
    readonly string[] modes={"dry","guide","background","drive"};
    readonly string[] descriptions={
        "Dry-run yalnızca planı gösterir. Bilgisayarında işlem yapılmaz.",
        "Ekranda anlatır ve işaretler. Adımları sen uygularsın.",
        "Deneysel • Yalnızca standart Win32 düğmeleri ve Edit alanları. İmleç yerinde kalır.",
        "Seçtiğin pencerede onayladığın adımları uygular. Fare veya klavyeyi devralırsan durur."};
    class Target {
        public IntPtr H;
        public int Pid;
        public string Title {get;set;}
        public bool Valid(bool allowMinimized=false) {
            if(H==IntPtr.Zero) return true;
            GetWindowThreadProcessId(H,out int p);
            return Pid==p && IsWindowVisible(H)&&(allowMinimized||!IsIconic(H));
        }
    }
    Target selected;
    int mode,page;
    bool quitting,hotMic,micHeld,first=true,started,failed;
    IntPtr handle;
    string view, op, question,reply="",model;
    Process child;
    DispatcherTimer timer,timeout;
    T Find<T>(string key) where T:class => (T)panel.FindName(key);
    Button Btn(string key)=>Find<Button>(key);
    TextBox Field(string key)=>Find<TextBox>(key);
    TextBlock Label(string key)=>Find<TextBlock>(key);
    ComboBox Combo(string key)=>Find<ComboBox>(key);
    bool Enabled(string key)=>Find<CheckBox>(key).IsChecked==true;
    void Visible(string name,bool yes)=>Find<FrameworkElement>(name).Visibility=yes?Visibility.Visible:Visibility.Collapsed;
    void On(string key,Action a)=>Btn(key).Click+=(s,e)=>{if(Btn(key).IsVisible&&Btn(key).IsEnabled)a();};
    void Status(string text,string color="#1FA971"){
        Label("Status").Text=text;
        Find<System.Windows.Shapes.Ellipse>("Dot").Fill=Data.Ink(color);
        tray.Text="Freefall • "+text;
    }
    void Log(string line,bool reset=false){
        var box=Field("Log");
        var text=(reset||box.Text==""?"":box.Text+"\n")+line;
        box.Text=text.Length>16000?text.Substring(text.Length-16000):text;
        Find<ScrollViewer>("Flow").ScrollToBottom();
    }
    void Show(string next){
        view=next;
        foreach(string key in new[]{"Welcome","Home","Options","Consent"})Visible(key,key==view);
        Btn("Settings").IsEnabled=child==null&&view!="Consent"&&view!="Welcome";
        Btn("Hide").IsEnabled=view!="Consent";
        panel.Show();panel.Activate();
        if(view=="Home"&&child==null) Field("Task").Focus();
    }
    void Welcome(int step){
        if(step<0)return;
        page=step;
        if(step>=3){ first=false;Save();Show("Home");return;}
        Label("Page").Text="KURULUM     "+(step+1)+" / 3";
        Label("Headline").Text=new[]{"Freefall’a hoş geldin","Ekran senin kontrolünde","Yaz veya basılı tut"}[step];
        Label("Intro").Text=new[]{
            "Guide ile ekranda yol tarifi al veya Dry-run ile bir görevi dene. Çevrimdışı örneği seçerek hesap bağlamadan arayüzü keşfedebilirsin.",
            "ChatGPT, Codex CLI oturumunu ve plan limitlerini kullanır. Yalnızca onayladığın pencere ya da ana ekran paylaşılır. Hassas bilgileri kapat. Durdurmak için iki kez Esc’ye bas.",
            "Yanıtlar ekranda kalır. Türkçe komut vermek istersen ayarlardan yerel bas-konuşu aç. Her komutu göndermeden önce gözden geçir."}[step];
        Btn("Next").Content=step==2?"Başla":"Devam";
        Visible("Back",step>0);
        Show("Welcome");
    }
    void Preferences(){
        overlay.Character=Enabled("Buddy");overlay.Reduce=Enabled("Motion")||!SystemParameters.ClientAreaAnimation;
        overlay.Rest(Enabled("Follow")&&!overlay.Reduce);
        Btn("Mic").IsEnabled=Enabled("Voice");
        Btn("Mic").ToolTip=Enabled("Voice")?"Basılı tut ve konuş":"Ayarlardan bas-konuşu aç";
        UnregisterHotKey(handle,2);
        hotMic=false;
        if(Enabled("Voice")){
            foreach(var candidate in new[]{
                new {mods=0x4003u,key=32,name="Ctrl + Alt + Boşluk"},
                new {mods=0x4006u,key=32,name="Ctrl + Shift + Boşluk"},
                new {mods=0x4003u,key=86,name="Ctrl + Alt + V"}}){
                if(!RegisterHotKey(handle,2,candidate.mods,(uint)candidate.key))continue;
                hotMic=true;micKey=candidate.key;micShortcut=candidate.name;break;
            }
        }
        Label("Keys").Text=(toggle?"Ctrl + Alt + F   Aç / gizle":"Açma kısayolu kullanımda")+
            (hotMic?"     "+micShortcut+"   Konuş":Enabled("Voice")?"     Ses kısayolu kullanımda":"     Esc × 2   Durdur");
    }
    bool toggle;
    int micKey;
    string micShortcut;
    void Save(){
        Preferences();
        try{
            Directory.CreateDirectory(Path.GetDirectoryName(prefs));
            File.WriteAllText(prefs,json.Serialize(new{setup=!first,buddy=Enabled("Buddy"),follow=Enabled("Follow"),reduce=Enabled("Motion"),voice=Enabled("Voice"),
                model=Combo("Model").SelectedIndex,name=Field("ModelName").Text}));
        }catch(Exception){Status("Kaydedilemedi","#E3365A");}
    }
    void Load(){
        Map d=new Map();
        try{ d=json.Deserialize<Map>(File.ReadAllText(prefs))??new Map(); }catch(Exception){}
        first=d.S("setup")!="True";
        Find<CheckBox>("Buddy").IsChecked=d.S("buddy")!="False";
        Find<CheckBox>("Follow").IsChecked=d.S("follow")=="True";
        Find<CheckBox>("Motion").IsChecked=d.S("reduce")=="True";
        Find<CheckBox>("Voice").IsChecked=d.S("voice")=="True";
        Combo("Model").SelectedIndex=new[]{"0","1","2"}.Contains(d.S("model"))?int.Parse(d.S("model")):0;
        Field("ModelName").Text=d.S("name");
        Preferences();
    }
    void Windows(){
        var list=Combo("Target");
        var previous=list.SelectedItem as Target;
        list.Items.Clear();
        list.Items.Add(new Target{Title=mode<2?"Ana ekranın tamamı":"Bir pencere seç…"});
        list.SelectedIndex=0;
        EnumWindows((h,l)=>{
            if(!IsWindowVisible(h))return true;
            bool minimized=IsIconic(h);
            if(minimized&&mode!=3)return true;
            GetWindowThreadProcessId(h,out int pid);
            if(pid==self||pid<=0)return true;
            var title=new StringBuilder(300);
            if(GetWindowText(h,title,300)==0)return true;
            try{
                using(var p=Process.GetProcessById(pid)){
                    var row=new Target{Title=p.ProcessName+"  ·  "+(minimized?"[Küçültülmüş] ":"")+title,H=h,Pid=pid};
                    list.Items.Add(row);
                    if(previous!=null&&previous.H==h&&previous.Pid==pid)list.SelectedItem=row;
                }
            }catch(Exception){}
            return true;
        },IntPtr.Zero);
    }
    void Mode(int i){
        mode=i;
        for(int j=0;j<4;j++){
            Btn(choices[j]).Background=Data.Ink(j==i?"White":"Transparent");
            Btn(choices[j]).Foreground=Data.Ink(j==i?"#15171C":"#5A606C");
        }
        Label("ModeInfo").Text=descriptions[i];
        Label("ShareLabel").Text=i>=2?"İşlem yapılacak pencere":"Paylaşılacak alan";
        Btn("Send").Content=new[]{"Önizle","Ekranda göster","Background ile çalıştır…","Drive ile çalıştır…"}[i];
        Visible("GoDrive",i<2);
        Windows();
    }
    void ChooseTarget(){
        Windows();
        var list=Combo("Target");
        Status("Hedef seç","#BD6516");
        Log("İşlem başlamadı. Önce uygulama penceresini seç. Listede yoksa pencereyi açıp yenile.");
        list.BringIntoView();
        list.Focus();
        list.IsDropDownOpen=true;
    }
    void PrepareDrive(){
        if(child!=null||view!="Home")return;
        overlay.Clear();
        Mode(3);
        if(Combo("Model").SelectedIndex==2){
            Status("Model seç","#BD6516");
            Log("Örnek gösterim işlem yapamaz. Drive için ChatGPT modelini seç.");
            Combo("Model").IsDropDownOpen=true;
            return;
        }
        if(((Target)Combo("Target").SelectedItem).H==IntPtr.Zero)ChooseTarget();
        else Review();
    }
    void Toggle(){
        if(view=="Consent"){Show(view);return;}
        if(panel.IsVisible&&panel.IsActive)panel.Hide();else Show(view);
    }
    IntPtr Keys(IntPtr h,int msg,IntPtr w,IntPtr l,ref bool handled){
        if(msg==0x312){
            if((int)w==1) Toggle();
            else if((int)w==2&&child==null&&view=="Home"){
                StartMic();
                timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(40)};
                timer.Tick+=(s,e)=>{if((GetAsyncKeyState(micKey)&0x8000)==0 || !micHeld)ReleaseMic();};
                timer.Start();
            }
        }
        return IntPtr.Zero;
    }
    void StartMic(){
        if(child!=null||!Enabled("Voice"))return;
        micHeld=true;
        Start("mic",new{op="mic"});
    }
    void ReleaseMic(){
        timer?.Stop();
        if(micHeld){micHeld=false;if(op=="mic")Write(new{op="release"});}
    }
    public Desktop(string testPrefs=null){
        if(testPrefs!=null){
            prefs=testPrefs;
            engine=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"stage","engine");
        }
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("Panel.xaml"))
            panel=(Window)XamlReader.Load(stream);
        panel.MaxHeight=SystemParameters.WorkArea.Height-8;
        panel.SizeChanged+=(s,e)=>{
            var area=SystemParameters.WorkArea;
            if(!double.IsNaN(panel.Top))panel.Top=Math.Max(area.Top,Math.Min(panel.Top,area.Bottom-e.NewSize.Height));
        };
        handle=new WindowInteropHelper(panel).EnsureHandle();
        HwndSource.FromHwnd(handle).AddHook(Keys);
        toggle=RegisterHotKey(handle,1,0x4003,0x46);
        Find<DockPanel>("Header").MouseLeftButtonDown+=(s,e)=>{if(e.LeftButton==MouseButtonState.Pressed)panel.DragMove();};
        On("Hide",()=>panel.Hide());On("Settings",()=>Show(view=="Options"?"Home":"Options"));
        On("Back",()=>Welcome(page-1));On("Next",()=>Welcome(page+1));
        On("Setup",()=>Welcome(0));On("Save",()=>{Save();Show("Home");});
        On("Refresh",Windows);On("Check",()=>Start("account",new{op="account"}));
        On("Clear",()=>{Log("",true);overlay.Clear();Status("Hazır");});
        On("GoDrive",PrepareDrive);On("Send",Review);On("Stop",Stop);On("Deny",Deny);On("Allow",Approve);
        for(int i=0;i<4;i++){int j=i;On(choices[i],()=>Mode(j));}
        Combo("Target").DropDownClosed+=(s,e)=>{
            if(mode>=2&&Combo("Target").SelectedItem is Target t&&t.H!=IntPtr.Zero){
                Status("Onay gerekli","#BD6516");
                Log(IsIconic(t.H)?"Küçültülmüş pencere izninden sonra geri açılacak.":"Hedef seçildi. İzinleri incelemek için “"+Btn("Send").Content+"” düğmesine bas.");
            }
        };
        Combo("Model").SelectionChanged+=(s,e)=>Visible("ModelName",Combo("Model").SelectedIndex==1);
        Field("Task").TextChanged+=(s,e)=>Visible("Hint",Field("Task").Text=="");
        Field("Task").PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Enter){e.Handled=true;Review();}};
        Field("Live").TextChanged+=(s,e)=>Btn("Allow").IsEnabled=Field("Live").Text=="live";
        Btn("Mic").PreviewMouseLeftButtonDown+=(s,e)=>{
            e.Handled=true; Btn("Mic").CaptureMouse();StartMic();
        };
        Btn("Mic").PreviewMouseLeftButtonUp+=(s,e)=>{ReleaseMic();Btn("Mic").ReleaseMouseCapture();};
        Btn("Mic").LostMouseCapture+=(s,e)=>ReleaseMic();
        panel.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape&&view=="Consent"){e.Handled=true;Deny();}};
        panel.Closing+=(s,e)=>{if(!quitting){e.Cancel=true;if(view=="Consent")Deny();else panel.Hide();}};
        tray.Icon=System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        tray.Visible=true;tray.MouseClick+=(s,e)=>{if(e.Button==Forms.MouseButtons.Left)Toggle();};
        var menu=new Forms.ContextMenuStrip();
        menu.Items.Add("Freefall’ı aç",null,(s,e)=>Show(view));
        menu.Items.Add("İşaretleri temizle",null,(s,e)=>overlay.Clear());
        menu.Items.Add("Damlayı göster / gizle",null,(s,e)=>{
            if(child!=null||view=="Consent")return;
            var box=Find<CheckBox>("Follow");
            box.IsChecked=box.IsChecked!=true;
            if(Enabled("Follow")){Find<CheckBox>("Buddy").IsChecked=true;Find<CheckBox>("Motion").IsChecked=false;}
            Save();
        });
        menu.Items.Add("Görevi durdur",null,(s,e)=>Stop());
        menu.Items.Add("Çıkış",null,(s,e)=>Quit());
        tray.ContextMenuStrip=menu;
        overlay.IsVisibleChanged+=(s,e)=>{
            if(!overlay.IsVisible&&!quitting)Data.Later(350,()=>{if(child==null&&!quitting&&view!="Consent")overlay.Rest(Enabled("Follow"));});
        };
        Mode(0);Load();Status("Hazır");
        if(first) Welcome(0);else Show("Home");
    }
    void Quit(){
        quitting=true;Stop();
        if(child==null)Shutdown();
    }
    void Shutdown(){
        tray.Visible=false;tray.Dispose();UnregisterHotKey(handle,1);UnregisterHotKey(handle,2);
        Application.Current.Shutdown();
    }
    [STAThread] static void Main(){
        using(var mutex=new System.Threading.Mutex(true,@"Local\FreefallDesktopNative",out bool owner)){
            if(!owner){MessageBox.Show("Freefall zaten açık. Sistem tepsisindeki damlaya tıkla.");return;}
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
