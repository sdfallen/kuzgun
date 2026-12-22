using System;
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
    /// Click-through, never focused, never part of a screen capture.
    internal static void Glass(Window w){
        w.AllowsTransparency=true; w.WindowStyle=WindowStyle.None; w.Background=Brushes.Transparent;
        w.ResizeMode=ResizeMode.NoResize; w.ShowInTaskbar=false; w.Topmost=true; w.ShowActivated=false;
        w.IsHitTestVisible=false; w.Focusable=false;
        w.SourceInitialized+=(s,e)=>{
            var h=new WindowInteropHelper(w).Handle;
            Desktop.SetWindowLong(h,-20,Desktop.GetWindowLong(h,-20)|0x080000a0); // NOACTIVATE|TOOLWINDOW|TRANSPARENT
            Desktop.SetWindowDisplayAffinity(h,0x11);
        };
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
        moving=false; Place(p);
        if(!IsVisible) Show();
        var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.5};
        press.BeginAnimation(ScaleTransform.ScaleXProperty,new DoubleAnimation(.2,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
        press.BeginAnimation(ScaleTransform.ScaleYProperty,new DoubleAnimation(.2,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
        BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(160)));
    }
    /// Glide to p (DIP). Quick for short hops, never longer than 0.36 s.
    public void Glide(Point p,Action done=null){
        if(!IsVisible){Appear(p);done?.Invoke();return;}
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
    public void Leave(Point dock){
        if(!IsVisible)return;
        Glide(dock,()=>{
            var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(180));
            fade.Completed+=(s,e)=>{if(Opacity==0)Hide();};
            BeginAnimation(OpacityProperty,fade);
        });
    }
}

/// What the agent says, on the screen: a black pill with white text that types itself out.
/// With no agent cursor in view a small black dot rides at its right, as Skydive draws it.
class Caption : Window {
    readonly TextBlock words=new TextBlock{Foreground=Brushes.White,FontSize=15,FontWeight=FontWeights.SemiBold,
        FontFamily=new FontFamily("Segoe UI Variable Text, Segoe UI"),TextWrapping=TextWrapping.Wrap,MaxWidth=420};
    readonly Border pill=new Border{Background=Data.Ink("#F2111113"),CornerRadius=new CornerRadius(17),
        Padding=new Thickness(14,6,14,7),MinHeight=34,VerticalAlignment=VerticalAlignment.Center,
        Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=12,ShadowDepth=2,Direction=270,Opacity=.35}};
    readonly Ellipse dot=new Ellipse{Width=12,Height=12,Fill=Data.Ink("#111113"),Margin=new Thickness(9,0,0,0),VerticalAlignment=VerticalAlignment.Center};
    readonly ScaleTransform pop=new ScaleTransform();
    readonly System.Diagnostics.Stopwatch clock=new System.Diagnostics.Stopwatch();
    DispatcherTimer expiry;
    string full="";
    int shown;
    Point anchor;
    bool leftOf, typing;
    public Caption(){
        Data.Glass(this); SizeToContent=SizeToContent.WidthAndHeight;
        pill.Child=words;
        var row=new StackPanel{Orientation=Orientation.Horizontal,Margin=new Thickness(14)};
        row.Children.Add(pill); row.Children.Add(dot);
        pill.RenderTransformOrigin=new Point(1,.5); pill.RenderTransform=pop;
        Content=row;
        SizeChanged+=(s,e)=>Position();
    }
    /// near: the agent cursor (the pill sits to its left), or a point under the composer (centred, with the dot).
    public void Say(string text,Point near,bool besideCursor){
        expiry?.Stop();
        full=text.Trim(); shown=0; anchor=near; leftOf=besideCursor;
        dot.Visibility=besideCursor?Visibility.Collapsed:Visibility.Visible;
        words.Text="";
        BeginAnimation(OpacityProperty,null); Opacity=1;
        if(!IsVisible) Show();
        var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.4};
        pop.BeginAnimation(ScaleTransform.ScaleXProperty,new DoubleAnimation(.86,1,TimeSpan.FromMilliseconds(260)){EasingFunction=spring});
        pop.BeginAnimation(ScaleTransform.ScaleYProperty,new DoubleAnimation(.86,1,TimeSpan.FromMilliseconds(260)){EasingFunction=spring});
        pill.BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(140)));
        clock.Restart();
        if(!typing){typing=true;CompositionTarget.Rendering+=Type;}
    }
    /// How long a finished message stays: time to read it at about 12 characters a second.
    /// The clock starts only once the last character is on screen.
    public static int ReadMs(string text)=>(int)Math.Min(90000,4000+80.0*text.Length);
    public bool Typing=>typing;
    // About 70 characters a second, one step per display frame.
    void Type(object s,EventArgs e){
        int target=Math.Min(full.Length,(int)(clock.Elapsed.TotalSeconds*70)+1);
        if(target!=shown){shown=target;words.Text=full.Substring(0,shown);}
        if(shown<full.Length)return;
        CompositionTarget.Rendering-=Type; typing=false;
        expiry?.Stop();
        expiry=Data.Later(ReadMs(full),Fade);
    }
    void Position(){
        var area=SystemParameters.WorkArea;
        double w=ActualWidth,h=ActualHeight;
        double x=leftOf?anchor.X-w+6:anchor.X-w/2, y=leftOf?anchor.Y-h/2+8:anchor.Y;
        Left=Math.Max(area.Left,Math.Min(x,area.Right-w));
        Top=Math.Max(area.Top,Math.Min(y,area.Bottom-h));
    }
    public void Fade(){
        expiry?.Stop();
        if(!IsVisible)return;
        var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(260));
        fade.Completed+=(s,e)=>{if(Opacity==0)Hide();};
        BeginAnimation(OpacityProperty,fade);
    }
}

/// Live subtitles, at the foot of the screen: they stay until the words stop.
class Subtitles : Window {
    readonly TextBlock words=new TextBlock{Foreground=Brushes.White,FontSize=21,FontWeight=FontWeights.SemiBold,LineHeight=29,
        FontFamily=new FontFamily("Segoe UI Variable Display, Segoe UI"),TextAlignment=TextAlignment.Center,TextWrapping=TextWrapping.Wrap,MaxWidth=860};
    DispatcherTimer expiry;
    public Subtitles(){
        Data.Glass(this); SizeToContent=SizeToContent.WidthAndHeight;
        Content=new Border{Background=Data.Ink("#E0111113"),CornerRadius=new CornerRadius(14),Padding=new Thickness(20,8,20,10),Child=words};
        SizeChanged+=(s,e)=>{
            var area=SystemParameters.WorkArea;
            Left=area.Left+(area.Width-ActualWidth)/2; Top=area.Bottom-ActualHeight-64;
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

/// Marks the model draws on the screen (point, box, arrow, step, ink, text).
class Overlay : Window {
    readonly Canvas marks=new Canvas();
    readonly Ripple ripple=new Ripple();
    public readonly AgentCursor Cursor=new AgentCursor();
    public readonly Caption Caption=new Caption();
    public readonly Subtitles Subtitles=new Subtitles();
    double sx=1,sy=1;
    public Overlay() {
        Data.Glass(this);
        Left=SystemParameters.VirtualScreenLeft; Top=SystemParameters.VirtualScreenTop;
        Width=SystemParameters.VirtualScreenWidth; Height=SystemParameters.VirtualScreenHeight;
        Content=marks;
        var dpi=VisualTreeHelper.GetDpi(this);
        sx=1/dpi.DpiScaleX;sy=1/dpi.DpiScaleY;
    }
    public void Clear(){ marks.Children.Clear(); Hide(); Caption.Fade(); }
    /// x and y are physical screen pixels, as the engine posts them.
    public void Aim(double x,double y,bool click){
        var p=new Point(x*sx,y*sy);
        Cursor.Glide(p,()=>{ if(click){Cursor.Tap();ripple.Play(p.X,p.Y,true);} });
    }
    /// Where the agent's words go: beside its cursor, or centred below the composer.
    public void Say(string text,Point below){
        if(Cursor.IsVisible&&Cursor.Opacity>0) Caption.Say(text,Cursor.At,true);
        else Caption.Say(text,below,false);
    }
    public void Draw(Map msg) {
        if(!IsVisible) Show();
        var args=(Map)msg["args"];
        string verb=msg.S("verb"), id=args.S("id"), label=args.S("label",args.S("text"));
        double fx=sx*msg.N("w")/msg.N("width"),fy=sy*msg.N("h")/msg.N("height");
        double ox=msg.N("x")*sx-Left, oy=msg.N("y")*sy-Top;
        double x=ox+fx*args.N("x",args.N("x1")),y=oy+fy*args.N("y",args.N("y1"));
        double w=args.N("w")*fx,h=args.N("h")*fy;
        if(verb=="clear"){marks.Children.Clear();return;}
        if(id!="") foreach(var old in marks.Children.OfType<Canvas>().Where(m=>(string)m.Tag==id).ToList()) marks.Children.Remove(old);
        if(verb=="erase"){
            if(id=="") foreach(var old in marks.Children.OfType<Canvas>().ToList())
                if(VisualTreeHelper.GetDescendantBounds(old).IntersectsWith(new Rect(x,y,w,h))) marks.Children.Remove(old);
            return;
        }
        if(verb=="answer") return;
        var group=new Canvas{Tag=id};
        marks.Children.Add(group);
        string hex=args.S("color","#62B7FF");
        if(hex.StartsWith("#")&&hex.Length==9)hex="#"+hex.Substring(7)+hex.Substring(1,6);
        var ink=Data.Ink(hex);
        double pen=Math.Min(18,Math.Max(2,args.N("width",3)));
        void add(FrameworkElement item,double left,double top) {
            Canvas.SetLeft(item,left);Canvas.SetTop(item,top);group.Children.Add(item);
        }
        if(verb=="text"){
            // Plain words anywhere on the screen, in the same halo as the agent's captions.
            add(new TextBlock{Text=label,Foreground=Brushes.White,FontSize=16,FontWeight=FontWeights.SemiBold,
                TextWrapping=TextWrapping.Wrap,MaxWidth=480,
                Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=9,ShadowDepth=0,Color=Colors.Black,Opacity=.9}},x,y);
            label="";
        } else if(verb=="box"||verb=="highlight"||verb=="circle"||verb=="ellipse") {
            if(verb=="circle"){w=2*fx*args.N("r");h=2*fy*args.N("r");x-=w/2;y-=h/2;}
            Shape box=verb=="circle"||verb=="ellipse"?(Shape)new Ellipse():new Rectangle{RadiusX=9,RadiusY=9};
            box.Width=w;box.Height=h;box.Stroke=ink;box.StrokeThickness=pen;
            if(verb=="highlight") box.Fill=new SolidColorBrush(ink.Color){Opacity=.22};
            add(box,x,y);
        } else if(verb=="line"||verb=="arrow"){
            double tx=ox+args.N("x2")*fx,ty=oy+args.N("y2")*fy,b=Math.Atan2(ty-y,tx-x);
            add(new Line{X1=x,Y1=y,X2=tx,Y2=ty,Stroke=ink,StrokeThickness=pen,StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round},0,0);
            if(verb=="arrow") foreach(double da in new[]{-.52,.52})
                add(new Line{X1=tx,Y1=ty,X2=tx-15*Math.Cos(b+da),Y2=ty-15*Math.Sin(b+da),Stroke=ink,StrokeThickness=pen,StrokeEndLineCap=PenLineCap.Round},0,0);
        } else if(verb=="stroke"||verb=="marker"||verb=="pen"){
            var path=new Polyline{Stroke=ink,StrokeThickness=verb=="marker"?16:pen,Opacity=verb=="marker"?.45:1,StrokeLineJoin=PenLineJoin.Round};
            bool absolute=verb=="stroke";
            if(!absolute) path.Points.Add(new Point(x,y));
            foreach(var pair in (IEnumerable)args[absolute?"pts":"moves"]){
                var p=(IList)pair; x=(absolute?ox:x)+fx*Convert.ToDouble(p[0]);y=(absolute?oy:y)+fy*Convert.ToDouble(p[1]);
                path.Points.Add(new Point(x,y));
            }
            add(path,0,0);
        } else {
            var dot=new Ellipse{Width=16,Height=16,Fill=ink,Stroke=Brushes.White,StrokeThickness=2,RenderTransformOrigin=new Point(.5,.5)};
            var pop=new ScaleTransform();dot.RenderTransform=pop;
            add(dot,x-8,y-8);
            var spring=new BackEase{EasingMode=EasingMode.EaseOut,Amplitude=.6};
            pop.BeginAnimation(ScaleTransform.ScaleXProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
            pop.BeginAnimation(ScaleTransform.ScaleYProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(320)){EasingFunction=spring});
            ripple.Play(x+Left,y+Top,false);
        }
        if(verb=="step") label=args.S("n")+"  "+label;
        if(label!=""){
            var card=new Border{Background=verb=="step"?ink:Data.Ink("#F5212226"),CornerRadius=new CornerRadius(10),
                BorderBrush=Data.Ink("#3AFFFFFF"),BorderThickness=new Thickness(1),
                Padding=new Thickness(10,6,10,6),MaxWidth=325,Child=new TextBlock{Text=label,FontSize=13,Foreground=Brushes.White,TextWrapping=TextWrapping.Wrap}};
            card.Measure(new Size(325,Height));
            add(card,Math.Max(3,Math.Min(x+12,Width-card.DesiredSize.Width-3)),Math.Max(3,y-card.DesiredSize.Height-10));
        }
        var rise=new TranslateTransform(0,6);group.RenderTransform=rise;
        group.BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(200)));
        rise.BeginAnimation(TranslateTransform.YProperty,new DoubleAnimation(0,TimeSpan.FromMilliseconds(260)){EasingFunction=new CubicEase{EasingMode=EasingMode.EaseOut}});
        if(!args.ContainsKey("keep")) Data.Later(8500,()=>{
            var fade=new DoubleAnimation(0,TimeSpan.FromMilliseconds(220));
            fade.Completed+=(s,e)=>marks.Children.Remove(group);
            group.BeginAnimation(OpacityProperty,fade);
        });
    }
}
