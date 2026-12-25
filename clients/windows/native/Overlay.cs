using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using System.Windows.Threading;
using System.Linq;
using System.Collections;
using Map = System.Collections.Generic.Dictionary<string,object>;

static class Data {
    internal static string S(this Map d,string k,string fallback="") =>
        d.TryGetValue(k,out object v) ? Convert.ToString(v) : fallback;
    internal static double N(this Map d,string k,double fallback=0) =>
        d.TryGetValue(k,out object v) ? Convert.ToDouble(v) : fallback;
    internal static SolidColorBrush Ink(string color) {
        try {return new SolidColorBrush((Color)ColorConverter.ConvertFromString(color));}
        catch {return new SolidColorBrush(Color.FromRgb(98,183,255));}
    }
    internal static DispatcherTimer Later(int ms, Action action) {
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(ms)};
        timer.Tick+=(s,e)=>{timer.Stop(); action();}; timer.Start(); return timer;
    }
    struct Blur{public uint Flags;public bool On;public IntPtr Region;public bool Maximized;}
    [DllImport("dwmapi.dll")] static extern int DwmEnableBlurBehindWindow(IntPtr h,ref Blur blur);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h,int name,ref int value,int size);
    [DllImport("gdi32.dll")] static extern IntPtr CreateRectRgn(int left,int top,int right,int bottom);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
    [DllImport("user32.dll")] static extern bool SetLayeredWindowAttributes(IntPtr h,uint key,byte alpha,uint flags);
    /// A window that shows what is behind it and is never part of a screen capture. Windows 10 keeps no
    /// window with AllowsTransparency out of a capture (error 8), so the see-through comes from the desktop's own compositor.
    internal static IntPtr Unseen(Window w,int style){
        var h=new WindowInteropHelper(w).EnsureHandle();
        var source=HwndSource.FromHwnd(h);
        source.CompositionTarget.BackgroundColor=Colors.Transparent;
        var blur=new Blur{Flags=3,On=true,Region=CreateRectRgn(0,0,-1,-1)};
        DwmEnableBlurBehindWindow(h,ref blur); DeleteObject(blur.Region);
        int still=1; DwmSetWindowAttribute(h,3,ref still,4); // no animation of Windows' own when it comes and goes
        // Presses go through a window only when it is layered (0x80000); WPF takes that bit away again.
        source.AddHook((IntPtr window,int message,IntPtr which,IntPtr styles,ref bool handled)=>{
            if(message==0x7C&&(int)which==-20){
                Marshal.WriteInt32(styles,4,Marshal.ReadInt32(styles,4)|0x80000);
                handled=true;
            }
            return IntPtr.Zero;
        });
        Desktop.SetWindowLong(h,-20,Desktop.GetWindowLong(h,-20)|style);
        SetLayeredWindowAttributes(h,0,255,2);
        Desktop.SetWindowDisplayAffinity(h,0x11);
        return h;
    }
    /// Click-through, never focused, never part of a screen capture.
    internal static void Glass(Window w){
        w.WindowStyle=WindowStyle.None; w.Background=Brushes.Transparent;
        w.ResizeMode=ResizeMode.NoResize; w.ShowInTaskbar=false; w.Topmost=true; w.ShowActivated=false;
        w.IsHitTestVisible=false; w.Focusable=false;
        w.SourceInitialized+=(s,e)=>Unseen(w,0x080000a0); // NOACTIVATE|TOOLWINDOW|TRANSPARENT
    }
}

/// Where the agent just clicked: a ring that blooms and fades, in a window of its own.
class Ripple : Window {
    const double Size=72;
    readonly Ellipse ring=new Ellipse{Width=Size,Height=Size,Stroke=Data.Ink("#62B7FF"),StrokeThickness=2.5,RenderTransformOrigin=new Point(.5,.5)};
    readonly Ellipse dot=new Ellipse{Width=12,Height=12,Fill=Data.Ink("#E6A9D4FF"),RenderTransformOrigin=new Point(.5,.5),
        HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Center};
    readonly ScaleTransform grow=new ScaleTransform(), press=new ScaleTransform();
    public Ripple(){
        Data.Glass(this); Width=Height=Size;
        ring.RenderTransform=grow; dot.RenderTransform=press;
        var g=new Grid(); g.Children.Add(ring); g.Children.Add(dot); Content=g;
    }
    public void Play(double x,double y,bool click){
        Left=x-Size/2; Top=y-Size/2;
        if(!IsVisible) Show();
        var ease=new CubicEase{EasingMode=EasingMode.EaseOut};
        var bloom=new DoubleAnimation(.25,click?1:.6,TimeSpan.FromMilliseconds(460)){EasingFunction=ease};
        grow.BeginAnimation(ScaleTransform.ScaleXProperty,bloom);
        grow.BeginAnimation(ScaleTransform.ScaleYProperty,bloom);
        ring.BeginAnimation(OpacityProperty,new DoubleAnimation(.95,0,TimeSpan.FromMilliseconds(520)){EasingFunction=ease});
        var tap=new DoubleAnimation(1,.55,TimeSpan.FromMilliseconds(110)){AutoReverse=true};
        press.BeginAnimation(ScaleTransform.ScaleXProperty,tap);
        press.BeginAnimation(ScaleTransform.ScaleYProperty,tap);
        dot.BeginAnimation(OpacityProperty,new DoubleAnimation(1,0,TimeSpan.FromMilliseconds(600)){BeginTime=TimeSpan.FromMilliseconds(120)});
    }
}

/// The agent's own pointer: a small black dart that glides to each action at the display's frame rate.
class AgentCursor : Window {
    const double Size=40, HotX=4, HotY=3;
    readonly RotateTransform tilt=new RotateTransform(0,HotX,HotY);
    readonly ScaleTransform press=new ScaleTransform(1,1,HotX,HotY);
    readonly System.Diagnostics.Stopwatch clock=new System.Diagnostics.Stopwatch();
    Point from,to,at;
    double duration;
    bool moving;
    Action arrived;
    public Point At=>at;
    /// It waits under the composer: no target yet, or on its way home.
    public bool Resting{get;private set;}
    public AgentCursor(){
        Data.Glass(this); Width=Height=Size;
        var dart=new Path{
            Data=Geometry.Parse("M4,3 L24,12.6 C25.4,13.3 25.2,14.6 23.8,15 L15.4,17.2 L11.3,25.3 C10.6,26.7 9.3,26.5 9,25 Z"),
            Fill=Data.Ink("#141416"),Stroke=Data.Ink("#F2FFFFFF"),StrokeThickness=1.3,StrokeLineJoin=PenLineJoin.Round,
            Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=7,ShadowDepth=1.5,Direction=300,Opacity=.45}};
        var group=new TransformGroup();group.Children.Add(press);group.Children.Add(tilt);
        dart.RenderTransform=group;
        var canvas=new Canvas();canvas.Children.Add(dart);Content=canvas;
    }
    void Place(Point p){ at=p; Left=p.X-HotX; Top=p.Y-HotY; }
    public void Appear(Point p){
        moving=false; Resting=true; Place(p);
        if(!IsVisible) Show();
        var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.5};
        press.BeginAnimation(ScaleTransform.ScaleXProperty,new DoubleAnimation(.2,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
        press.BeginAnimation(ScaleTransform.ScaleYProperty,new DoubleAnimation(.2,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
        BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(160)));
    }
    /// Glide to p (DIP). Quick for short hops, never longer than 0.36 s.
    public void Glide(Point p,Action done=null){
        if(!IsVisible){Appear(p);Resting=false;done?.Invoke();return;}
        if(Resting)BeginAnimation(OpacityProperty,new DoubleAnimation(1,TimeSpan.FromMilliseconds(120)));
        Resting=false;
        from=at; to=p; arrived=done;
        double d=(to-from).Length;
        duration=Math.Max(.11,Math.Min(.36,d/2400));
        clock.Restart();
        if(!moving){moving=true;CompositionTarget.Rendering+=Frame;}
    }
    void Frame(object s,EventArgs e){
        double t=Math.Min(1,clock.Elapsed.TotalSeconds/duration);
        double k=1-Math.Pow(1-t,3); // ease out
        Place(new Point(from.X+(to.X-from.X)*k,from.Y+(to.Y-from.Y)*k));
        tilt.Angle=Math.Max(-14,Math.Min(14,(to.X-from.X)*.03))*Math.Sin(Math.PI*t);
        if(t<1)return;
        CompositionTarget.Rendering-=Frame; moving=false; tilt.Angle=0;
        var done=arrived; arrived=null; done?.Invoke();
    }
    public void Tap(){
        var dip=new DoubleAnimation(1,.8,TimeSpan.FromMilliseconds(70)){AutoReverse=true,EasingFunction=new QuadraticEase()};
        press.BeginAnimation(ScaleTransform.ScaleXProperty,dip);
        press.BeginAnimation(ScaleTransform.ScaleYProperty,dip);
    }
    /// The white ball that writes takes over from a resting cursor.
    public void Fold()=>BeginAnimation(OpacityProperty,new DoubleAnimation(0,TimeSpan.FromMilliseconds(120)));
    public void Leave(Point dock){
        if(!IsVisible)return;
        Action away=()=>{
            var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(180));
            fade.Completed+=(s,e)=>{if(Opacity==0)Hide();};
            BeginAnimation(OpacityProperty,fade);
        };
        if(Resting)away();else Glide(dock,away);
        Resting=true;
    }
}

/// What everything written on the screen shares: the typeface and the black plate behind the words.
static class Paper {
    // Beside the program; the tests run one folder above it.
    static readonly string folder=new[]{"fonts",@"stage\fonts"}
        .Select(f=>System.IO.Path.Combine(AppDomain.CurrentDomain.BaseDirectory,f)).FirstOrDefault(System.IO.Directory.Exists);
    internal static readonly FontFamily Face=folder==null?new FontFamily("Segoe UI"):new FontFamily(new Uri(folder+"\\"),"./#Inter, Segoe UI");
    internal static TextBlock Text(string text,double size)=>new TextBlock{Text=text,FontSize=size,Foreground=Data.Ink("#F5F5F7"),FontFamily=Face};
    internal static Border Plate(double round,UIElement child=null)=>new Border{Child=child,CornerRadius=new CornerRadius(round),
        Background=new LinearGradientBrush(Color.FromArgb(0xFA,0x1E,0x1E,0x22),Color.FromArgb(0xFA,0x10,0x10,0x12),90),
        BorderBrush=Data.Ink("#24FFFFFF"),BorderThickness=new Thickness(1),
        Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=18,ShadowDepth=4,Direction=270,Opacity=.4}};
}

/// Words that flow out of a white ball, as Skydive writes: the plate widens with them, the letters come up
/// softly behind the ball, and the ball goes when all is said. The lines are set once and never move.
class Written : Canvas {
    const double Size_=16,Row=23, Side=17, Over=9, Ball=13, Gap=6, Soft=30, Rest=.7, Leave=.2;
    public const double Edge=26; // room for the shadow around the plate
    const double High=Row+2*Over, After=(High-Ball)/2; // the ball sits in the round end of the plate
    readonly System.Diagnostics.Stopwatch clock=new System.Diagnostics.Stopwatch();
    readonly LinearGradientBrush soft=new LinearGradientBrush(Colors.White,Colors.Transparent,0){MappingMode=BrushMappingMode.Absolute};
    readonly Ellipse ball=new Ellipse{Width=Ball,Height=Ball,Fill=Data.Ink("#F5F5F7"),RenderTransformOrigin=new Point(.5,.5)};
    readonly ScaleTransform size=new ScaleTransform();
    readonly TranslateTransform spot=new TranslateTransform();
    Border plate;
    TextBlock[] rows=new TextBlock[0];
    double[] ends=new double[0]; // how far each line goes
    double total,lasts,high,last;
    double gone,ahead; // how far the ball has come, and the seconds that were spared because the first words stood there already
    bool moving;
    Action done;
    public bool Writing{get;private set;}
    /// The finished plate, without the shadow; the ball needs a little more while it is there.
    public Size Plate{get;private set;}
    public const double Extra=Gap+Ball+After-Side;
    readonly Brush bare; // the ink of words that stand on the screen itself, without a plate
    public Written(Brush bare=null){this.bare=bare;ball.RenderTransform=new TransformGroup{Children={size,spot}};if(bare!=null)ball.Fill=bare;}
    /// Where the words begin in it, and how high their lines are.
    public const double Before=Edge+Side,Above=Edge+Over;
    public double Tall=>rows.Length*Row;

    TextBlock Line(string text){
        var line=Paper.Text(text,Size_);if(bare!=null)line.Foreground=bare;
        TextOptions.SetTextRenderingMode(line,TextRenderingMode.Grayscale);
        return line;
    }
    static readonly Typeface type=new Typeface(Paper.Face,FontStyles.Normal,FontWeights.Normal,FontStretches.Normal);
    static double Wide(string text)=>new FormattedText(text,System.Globalization.CultureInfo.CurrentCulture,FlowDirection.LeftToRight,type,Size_,Brushes.White,1).WidthIncludingTrailingWhitespace;
    /// The words of each of its own lines, measured once; a word too long for a line comes in parts.
    static System.Collections.Generic.List<(string,double)>[] Words(string text,double most)=>text.Replace("\r","").Split('\n').Select(line=>{
        var words=new System.Collections.Generic.List<(string,double)>();
        foreach(var word in line.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries)){
            string rest=word;double wide=Wide(rest);
            while(wide>most&&rest.Length>1){
                int n=Math.Max(1,(int)(rest.Length*most/wide)-1);
                words.Add((rest.Substring(0,n),Wide(rest.Substring(0,n))));rest=rest.Substring(n);wide=Wide(rest);
            }
            words.Add((rest,wide));
        }
        return words;
    }).ToArray();
    /// The lines as they fit into this width.
    static string[] Break(System.Collections.Generic.List<(string,double)>[] words,double width,double space){
        var lines=new System.Collections.Generic.List<string>();
        foreach(var line in words){
            var now=new System.Text.StringBuilder();double x=0;
            foreach(var (word,wide) in line){
                if(x>0&&x+space+wide>width){lines.Add(now.ToString());now.Clear();x=0;}
                if(x>0){now.Append(' ');x+=space;}
                now.Append(word);x+=wide;
            }
            lines.Add(now.ToString());
        }
        return lines.ToArray();
    }
    /// `before`: the text begins with these words, which are there already; it goes on after them.
    public void Say(string text,double width,Action finished=null,string before=null){
        text=text.Trim();done=finished;
        var words=Words(text,width);double space=Wide("a a")-2*Wide("a");
        var lines=Break(words,width,space);
        if(bare==null&&lines.Length>14)lines=Break(words,width*1.5,space);
        else if(bare==null&&lines.Length>1&&lines.Length<5)
            // The same number of lines, all about as long: no single word is left over.
            for(double narrow=width/2;width-narrow>12;){
                double half=(width+narrow)/2;var tried=Break(words,half,space);
                if(tried.Length>lines.Length)narrow=half;else{width=half;lines=tried;}
            }
        Children.Clear();
        plate=Paper.Plate(High/2);SetLeft(plate,Edge);SetTop(plate,Edge);if(bare==null)Children.Add(plate);
        rows=lines.Select(Line).ToArray();ends=new double[rows.Length];
        for(int i=0;i<rows.Length;i++){
            rows[i].Measure(new Size(double.PositiveInfinity,double.PositiveInfinity));
            ends[i]=Math.Ceiling(rows[i].DesiredSize.Width);
            SetLeft(rows[i],Edge+Side);SetTop(rows[i],Math.Round(Edge+Over+i*Row+(Row-rows[i].DesiredSize.Height)/2));
            rows[i].Visibility=Visibility.Hidden;Children.Add(rows[i]);
        }
        Children.Add(ball);
        Plate=new Size(ends.Max()+2*Side,rows.Length*Row+2*Over);
        Width=Plate.Width+Extra+2*Edge;Height=Plate.Height+2*Edge;
        total=ends.Sum();
        // About as fast as Skydive writes; a long answer is there after two seconds and a bit.
        lasts=Math.Max(.2,text.Length/Math.Max(62.0,text.Length/2.2));
        double had=before==null||bare!=null?0:Math.Min(gone,ends.Take(Break(Words(before,width),width,space).Length).Sum());
        ahead=had<=0||total<=0?0:lasts*(1-Math.Pow(1-Math.Min(1,had/total),1/1.4));
        if(had<=0)high=High;
        last=ahead;Writing=true;
        clock.Restart();Frame(null,null);
        if(!moving){moving=true;CompositionTarget.Rendering+=Frame;}
    }
    /// Everything at once, as when the words are taken off the screen.
    public void Stop(){if(moving){moving=false;CompositionTarget.Rendering-=Frame;}Writing=false;}

    void Frame(object s,EventArgs e){
        double now=ahead+clock.Elapsed.TotalSeconds,k=Math.Min(1,now/lasts);
        double way=gone=total*(1-Math.Pow(1-k,1.4)),reach=0; // the ball slows down a little toward the end
        int row=0;
        while(row<rows.Length-1&&way>=ends[row]){way-=ends[row];reach=Math.Max(reach,ends[row]);row++;}
        double x=k<1?Math.Min(way,ends[row]):ends[row];
        for(int i=0;i<rows.Length;i++){
            var seen=i<=row?Visibility.Visible:Visibility.Hidden;
            if(rows[i].Visibility!=seen)rows[i].Visibility=seen;
            if(i!=row&&rows[i].OpacityMask!=null)rows[i].OpacityMask=null;
        }
        double rest=Math.Max(0,now-lasts); // the last letters come up while the ball rests
        soft.StartPoint=new Point(x-Soft+rest*220,0);soft.EndPoint=new Point(x+1+rest*220,0);
        rows[row].OpacityMask=rest*220>Soft?null:soft;
        double there=1-Math.Min(1,Math.Max(0,(rest-Rest)/Leave));there=there*there*(3-2*there);
        // The plate opens for the next line just before the ball gets there.
        double target=(row+1+(row<rows.Length-1&&ends[row]-x<90?1:0))*Row+2*Over;
        high+=(target-high)*(1-Math.Exp(-(now-last)*22));last=now;
        if(there==0||Math.Abs(target-high)<.3)high=target;
        if(bare==null)plate.Height=high;
        if(bare==null)plate.Width=Math.Max(High,Math.Max(reach+2*Side,Side+x+Side+there*Extra));
        size.ScaleX=size.ScaleY=there*Math.Min(1,.5+now*5);
        spot.X=Edge+Side+x+Gap;spot.Y=Edge+Over+row*Row+(Row-Ball)/2; // moved, not laid out again
        if(k>=1&&Writing){Writing=false;done?.Invoke();}
        if(there==0)Stop();
    }
}

/// What the agent says, on the screen, beside its cursor or under the composer.
class Caption : Window {
    readonly Written words=new Written();
    DispatcherTimer expiry;
    DateTime read; // when what stands there will have been read
    public string Shown{get;private set;}="";
    public Caption(){Data.Glass(this);Content=words;}
    /// Beside the agent cursor (the words end at its left), or centred under the composer.
    public void Say(string text,Rect pill,Point? cursor){
        expiry?.Stop();
        text=text.Trim();
        // Several sentences right after each other: what nobody had the time to read stays, above the new one.
        string before=IsVisible&&Shown!=""&&Shown!=text&&DateTime.UtcNow<read&&Shown.Length+text.Length<900?Shown:null;
        read=(before==null?DateTime.UtcNow.AddMilliseconds(1200):read).AddMilliseconds(50*text.Length);
        if(before!=null)text=before+"\n"+text;
        Shown=text;
        words.Say(text,420,()=>expiry=Data.Later(ReadMs(text),Fade),before);
        var area=SystemParameters.WorkArea;var plate=words.Plate;
        double wide=plate.Width+Written.Extra,x=pill.X+(pill.Width-plate.Width)/2;
        double under=pill.Bottom+10,y=under;
        if(under+plate.Height>area.Bottom)y=under=pill.Top-10-plate.Height; // the composer sits at the bottom
        if(cursor is Point near){
            x=near.X-6-wide;
            if(x<area.Left&&near.X+34+wide<=area.Right)x=near.X+34; // no room on its left
            y=Math.Max(area.Top,near.Y+8-plate.Height/2);
            // The cursor works close to the composer: the words do not lie on it.
            if(new Rect(x,y-6,wide,plate.Height+12).IntersectsWith(pill))y=under;
        }
        Width=words.Width;Height=words.Height;
        Left=Math.Round(Math.Max(area.Left,Math.Min(x,area.Right-wide))-Written.Edge);
        Top=Math.Round(Math.Max(area.Top,Math.Min(y,area.Bottom-plate.Height))-Written.Edge);
        BeginAnimation(OpacityProperty,null);Opacity=1;
        if(!IsVisible)Show();
    }
    /// How long a finished message stays: time to read it at about 12 characters a second.
    /// The clock starts only once the last character is on screen.
    public static int ReadMs(string text)=>(int)Math.Min(90000,4000+80.0*text.Length);
    public bool Typing=>words.Writing;
    public Rect Plate=>new Rect(new Point(Left+Written.Edge,Top+Written.Edge),words.Plate);
    public void Fade(){
        expiry?.Stop();Shown="";
        if(!IsVisible)return;
        var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(180));
        fade.Completed+=(s,e)=>{if(Opacity==0){words.Stop();Hide();}};
        BeginAnimation(OpacityProperty,fade);
    }
}

/// Live subtitles, at the foot of the screen: they stay until the words stop.
class Subtitles : Window {
    readonly TextBlock words=Paper.Text("",20);
    DispatcherTimer expiry;
    public Subtitles(){
        Data.Glass(this); SizeToContent=SizeToContent.WidthAndHeight;
        words.LineHeight=29;words.TextAlignment=TextAlignment.Center;words.TextWrapping=TextWrapping.Wrap;words.MaxWidth=860;
        var plate=Paper.Plate(20,words);plate.Padding=new Thickness(22,8,22,10);plate.Margin=new Thickness(Written.Edge);
        Content=plate;
        SizeChanged+=(s,e)=>{
            var area=SystemParameters.WorkArea;
            Left=area.Left+(area.Width-ActualWidth)/2; Top=area.Bottom-ActualHeight-64+Written.Edge;
        };
    }
    public void Say(string text){
        expiry?.Stop();
        if(text==""){Fade(0);return;}
        words.Text=text;
        if(!IsVisible){Opacity=0;Show();}
        Fade(1);
        expiry=Data.Later(6000,()=>Fade(0));
    }
    void Fade(double to){
        if(!IsVisible)return;
        var fade=new DoubleAnimation(to,TimeSpan.FromMilliseconds(180));
        fade.Completed+=(s,e)=>{if(Opacity==0)Hide();};
        BeginAnimation(OpacityProperty,fade);
    }
}

/// Marks the model draws on the screen (point, box, arrow, step, ink, text), and the lessons it gives there.
class Overlay : Window {
    /// How long a mark stays when the task is over, unless the user goes on before.
    const int Stays=60000,Lesson_=600000;
    readonly Canvas marks=new Canvas();
    readonly Ripple ripple=new Ripple();
    readonly Lesson lesson=new Lesson();
    Hands hands;
    Sheet sheet;
    Cross cross;
    DispatcherTimer rest;
    Action after; // what is said when the lesson is over
    public readonly AgentCursor Cursor=new AgentCursor();
    public readonly Caption Caption=new Caption();
    public readonly Subtitles Subtitles=new Subtitles();
    double sx=1,sy=1;
    public Overlay() {
        Data.Glass(this);
        Left=SystemParameters.VirtualScreenLeft; Top=SystemParameters.VirtualScreenTop;
        Width=SystemParameters.VirtualScreenWidth; Height=SystemParameters.VirtualScreenHeight;
        var all=new Canvas();all.Children.Add(marks);all.Children.Add(lesson.Speck);Content=all;
        var dpi=VisualTreeHelper.GetDpi(this);
        sx=1/dpi.DpiScaleX;sy=1/dpi.DpiScaleY;
        lesson.Shown+=()=>{var last=after;after=null;last?.Invoke();};
        // A window takes a moment to make: not in the middle of a drawing.
        Dispatcher.BeginInvoke(new Action(()=>Close_()),DispatcherPriority.ApplicationIdle);
    }
    Cross Close_()=>cross??(cross=new Cross());
    /// Is a lesson still being written and drawn?
    public bool Teaching=>sheet!=null&&lesson.Busy;
    public int Marks=>marks.Children.Count;
    public void Clear(){Wipe();Hide();Caption.Fade();}
    void Wipe(){
        rest?.Stop();lesson.Clear();after=null;hands?.Watch(false);
        sheet?.Close();sheet=null;marks.Children.Clear();
    }
    /// x and y are physical screen pixels, as the engine posts them.
    public void Aim(double x,double y,bool click){
        var p=new Point(x*sx,y*sy);
        Cursor.Glide(p,()=>{ if(click){Cursor.Tap();ripple.Play(p.X,p.Y,true);} });
    }
    /// Where the agent's words go: beside its cursor, or centred below the composer.
    public void Say(string text,Rect pill){
        if(Teaching){after=()=>Say(text,pill);return;} // the result comes after the way to it
        bool working=Cursor.IsVisible&&!Cursor.Resting;
        if(!working)Cursor.Fold();
        Caption.Say(text,pill,working?Cursor.At:(Point?)null);
    }
    /// The task is over: what it drew stays to be looked at, until the user goes on.
    public void Rest(){
        if(marks.Children.Count==0&&!lesson.Busy)return;
        rest?.Stop();rest=Data.Later(sheet!=null?Lesson_:Stays,()=>{Fade(marks.Children.OfType<Canvas>().ToList());sheet?.Close();sheet=null;});
        if(hands==null){
            hands=new Hands(this);
            hands.Used+=()=>{
                // What was marked has moved or changed; a lesson stays, on paper of its own from now on.
                Fade(marks.Children.OfType<Canvas>().Where(m=>m!=sheet&&(string)m.Tag!="keep").ToList());
                sheet?.Solid();
            };
        }
        hands.Watch(true);
    }
    void Fade(System.Collections.Generic.List<Canvas> gone){
        foreach(var group in gone){
            var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(220));
            fade.Completed+=(s,e)=>marks.Children.Remove(group);
            group.BeginAnimation(OpacityProperty,fade);
        }
    }
    static void Come(UIElement e,double from=0){
        e.BeginAnimation(OpacityProperty,new DoubleAnimation(from,1,TimeSpan.FromMilliseconds(200)));
    }
    public void Draw(Map msg) {
        if(!IsVisible) Show();
        var args=(Map)msg["args"];
        string verb=msg.S("verb"), id=args.S("id"), label=args.S("label",args.S("text"));
        double fx=sx*msg.N("w")/msg.N("width"),fy=sy*msg.N("h")/msg.N("height");
        double ox=msg.N("x")*sx-Left, oy=msg.N("y")*sy-Top;
        double x=ox+fx*args.N("x",args.N("x1")),y=oy+fy*args.N("y",args.N("y1"));
        double w=args.N("w")*fx,h=args.N("h")*fy;
        Point at(double px,double py)=>new Point(ox+px*fx,oy+py*fy);
        if(verb=="clear"){Wipe();return;}
        if(verb=="sheet"){
            var words=(Map)args["words"];
            sheet=new Sheet(new Rect(x,y,w,h),new Rect(at(words.N("x"),words.N("y")),new Size(words.N("w")*fx,words.N("h")*fy)),
                args.S("calm")=="True",Data.Ink(args.S("ground")).Color,new Point(Left,Top),Close_(),Clear);
            marks.Children.Add(sheet);return;
        }
        if(verb=="explain"){var on=sheet;on?.Write(lesson,args.S("text"),args.S("color","ink"));return;}
        if(verb=="figure"){sheet?.Figure(lesson,args,at);return;}
        if(id!="") foreach(var old in marks.Children.OfType<Canvas>().Where(m=>m.Uid==id).ToList()) marks.Children.Remove(old);
        if(verb=="erase"){
            if(id=="") foreach(var old in marks.Children.OfType<Canvas>().ToList())
                if(VisualTreeHelper.GetDescendantBounds(old).IntersectsWith(new Rect(x,y,w,h))) marks.Children.Remove(old);
            return;
        }
        if(verb=="answer") return;
        bool keep=args.ContainsKey("keep"),around=verb=="box"||verb=="highlight"||verb=="circle"||verb=="ellipse";
        var group=new Canvas{Tag=keep?"keep":"",Uid=id};
        marks.Children.Add(group);
        if(verb=="circle"){w=2*fx*args.N("r");h=2*fy*args.N("r");x-=w/2;y-=h/2;}
        double tx=ox+args.N("x2")*fx,ty=oy+args.N("y2")*fy;
        double pen=Math.Min(18,Math.Max(2,args.N("width",verb=="line"||verb=="pen"||verb=="stroke"?3.5:4.5)));
        var spot=around?new Rect(x,y,w,h):verb=="line"||verb=="arrow"?new Rect(new Point(x,y),new Point(tx,ty)):new Rect(x-20,y-20,40,40);
        spot.Inflate(14,14);
        var ground=Shade.Under(new Int32Rect((int)((spot.X+Left)/sx),(int)((spot.Y+Top)/sy),(int)(spot.Width/sx),(int)(spot.Height/sy)));
        SolidColorBrush ink=null;
        Brush Pick(){
            if(ink==null)ink=new SolidColorBrush(Shade.On(Shade.Of(args.S("color")),ground.Result.Colour));
            return ink;
        }
        void Ends(double seconds){
            // Marks of a task that goes on: they are gone once they could be seen and read.
            if(!keep)Data.Later((int)(seconds*1000)+Math.Max(8500,Caption.ReadMs(label)),()=>{
                if(hands==null||!hands.Watching)Fade(new System.Collections.Generic.List<Canvas>{group});
            });
        }
        void Trace(System.Collections.Generic.List<Point> path,double width,bool even,double alpha=1){
            Ink line=null;double lasts=Ink.Time(path);
            lesson.Draw(lasts,()=>{
                var brush=new SolidColorBrush(((SolidColorBrush)Pick()).Color){Opacity=alpha};
                group.Children.Add(line=new Ink(path,width,brush,even));Ends(lasts);
            },k=>line.Drawn=k,ground);
        }
        if(around){
            // Loosely around it: the line itself hides nothing of what it shows.
            double room=verb=="box"?Math.Min(9,4+Math.Min(w,h)*.05):Math.Min(16,6+Math.Min(w,h)*.08);
            var r=new Rect(x-room,y-room,w+2*room,h+2*room);
            if(verb=="highlight"){
                var tint=new Border{Width=w,Height=h,CornerRadius=new CornerRadius(5)};Canvas.SetLeft(tint,x);Canvas.SetTop(tint,y);
                lesson.Draw(.2,()=>{var c=Pick().Clone();c.Opacity=.28;tint.Background=c;group.Children.Add(tint);Come(tint);Ends(.2);},k=>{},ground);
            }
            else Trace(verb=="box"?Ink.Box(r):Ink.Loop(r),pen,false);
        } else if(verb=="line"||verb=="arrow"){
            var from=new Point(x,y);var to=new Point(tx,ty);
            var way=Ink.Way(from,to,verb=="arrow"&&!args.ContainsKey("straight")?.14:.012);
            Trace(way,pen,false);
            if(verb=="arrow")Trace(Ink.Tip(way[way.Count-4],to,Math.Min(18,8+(to-from).Length*.06)),pen*.8,true);
        } else if(verb=="stroke"||verb=="marker"||verb=="pen"){
            var points=new System.Collections.Generic.List<Point>();
            bool absolute=verb=="stroke";double px=x,py=y;
            if(!absolute)points.Add(new Point(x,y));
            foreach(var pair in (IEnumerable)args[absolute?"pts":"moves"]){
                var p=(IList)pair;px=(absolute?ox:px)+fx*Convert.ToDouble(p[0]);py=(absolute?oy:py)+fy*Convert.ToDouble(p[1]);
                points.Add(new Point(px,py));
            }
            x=points[0].X;y=points[0].Y;
            if(points.Count>1)Trace(Ink.Smooth(points),verb=="marker"?16:pen,verb=="marker",verb=="marker"?.45:1);
        } else if(verb!="text"&&verb!="label"&&verb!="card"&&verb!="step") {
            var dot=new Ellipse{Width=16,Height=16,Stroke=Brushes.White,StrokeThickness=2,RenderTransformOrigin=new Point(.5,.5)};
            var pop=new ScaleTransform(0,0);dot.RenderTransform=pop;Canvas.SetLeft(dot,x-8);Canvas.SetTop(dot,y-8);
            var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.6};
            lesson.Draw(.32,()=>{
                dot.Fill=Pick();group.Children.Add(dot);ripple.Play(x+Left,y+Top,false);Ends(.3);
                foreach(var side in new[]{ScaleTransform.ScaleXProperty,ScaleTransform.ScaleYProperty})
                    pop.BeginAnimation(side,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
            },k=>{},ground);
        }
        if(verb=="step") label=args.S("n")+(label==""?"":"  "+label);
        if(label=="")return;
        // Words of the mark's own colour where the screen is calm, on a plate where they could not be read.
        var note=Paper.Text(label,15);note.TextWrapping=TextWrapping.Wrap;note.MaxWidth=300;
        note.Measure(new Size(300,Height));
        double nw=note.DesiredSize.Width,nh=note.DesiredSize.Height;
        bool line_=verb=="arrow"||verb=="line";
        // Above the mark, or under it when there is no room; at a line's beginning, away from where it goes.
        double nx=around?x+w/2-nw/2:line_?x-nw/2:x+4,ny=around?y-nh-18:line_?(ty>y?y-nh-8:y+8):y-nh/2;
        if(ny<6)ny=around?y+h+18:6;
        nx=Math.Max(14,Math.Min(nx,Width-nw-14));ny=Math.Min(ny,Height-nh-10);
        var card=Paper.Plate(Math.Min(15,(nh+11)/2),note);card.Padding=new Thickness(12,5,12,6);
        Canvas.SetLeft(card,nx-12);Canvas.SetTop(card,ny-5);
        var under=Shade.Under(new Int32Rect((int)((nx+Left)/sx),(int)((ny+Top)/sy),(int)(nw/sx),(int)(nh/sy)));
        lesson.Draw(.2,()=>{
            string named=args.S("color");
            if(verb=="step"){card.Background=Pick();card.Effect=null;note.Foreground=Shade.Light(((SolidColorBrush)Pick()).Color)?Data.Ink("#141416"):Brushes.White;}
            else if(under.Result.Calm){
                var below=under.Result.Colour;
                card.Background=Brushes.Transparent;card.BorderThickness=new Thickness(0);card.Effect=null;
                note.Foreground=new SolidColorBrush(verb=="text"&&named==""?Shade.Of(Shade.Light(below)?"black":"white"):Shade.On(Shade.Of(named),below));
            }
            group.Children.Add(card);Come(card);
            if(!around&&!line_)Ends(.2);
        },k=>{},System.Threading.Tasks.Task.WhenAll(ground,under));
    }
}
