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
using System.Runtime.InteropServices;
using Map = System.Collections.Generic.Dictionary<string,object>;

static class Data {
    internal static string S(this Map d,string k,string fallback="") =>
        d.TryGetValue(k,out object v) ? Convert.ToString(v) : fallback;
    internal static double N(this Map d,string k,double fallback=0) =>
        d.TryGetValue(k,out object v) ? Convert.ToDouble(v) : fallback;
    internal static SolidColorBrush Ink(string color) {
        try {return new SolidColorBrush((Color)ColorConverter.ConvertFromString(color));}
        catch {return new SolidColorBrush(Color.FromRgb(255,98,51));}
    }
    internal static DispatcherTimer Later(int ms, Action action) {
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(ms)};
        timer.Tick+=(s,e)=>{timer.Stop(); action();}; timer.Start(); return timer;
    }
}

class Overlay : Window {
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h,int n);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h,int n,int value);
    [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr h,uint flags);
    readonly Canvas layer=new Canvas(), marks=new Canvas();
    readonly Grid drop=new Grid{Width=40,Height=40};
    readonly Border bubble=new Border{Background=Data.Ink("#F31D1F26"),CornerRadius=new CornerRadius(13),
        Padding=new Thickness(13,8,13,8),MaxWidth=380,MaxHeight=182};
    readonly TextBlock words=new TextBlock{Foreground=Brushes.White,FontSize=14,FontWeight=FontWeights.SemiBold,
        TextWrapping=TextWrapping.Wrap,TextTrimming=TextTrimming.CharacterEllipsis};
    readonly Path body=new Path{Data=Geometry.Parse("M5,5 L28,11 A13,13 0 1 1 11,28 Z"),
        Stroke=Brushes.White, StrokeThickness=2.4};
    readonly TextBlock symbol=new TextBlock{Margin=new Thickness(14,10,0,0),Foreground=Brushes.White,FontSize=17,FontWeight=FontWeights.Bold};
    readonly Ellipse pulse=new Ellipse{Stroke=Data.Ink("#FF895B"),StrokeThickness=3,RenderTransformOrigin=new Point(.5,.5)};
    readonly ScaleTransform scale=new ScaleTransform();
    DispatcherTimer expiry,flight;
    readonly DispatcherTimer idle=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(90)};
    bool resting;
    public void Rest(bool enabled){
        if(!enabled||!Character){
            idle.Stop();
            if(resting){resting=false;Hide();}
            return;
        }
        if(IsVisible||Reduce)return;
        resting=true;
        Message("");
        resting=true;
        idle.Start();
    }
    public bool Reduce, Character=true;
    double dx=160,dy=160,sx=1,sy=1;
    public Overlay() {
        AllowsTransparency=true; WindowStyle=WindowStyle.None; Background=Brushes.Transparent;
        ResizeMode=ResizeMode.NoResize; ShowInTaskbar=false; Topmost=true; ShowActivated=false;
        Left=SystemParameters.VirtualScreenLeft; Top=SystemParameters.VirtualScreenTop;
        Width=SystemParameters.VirtualScreenWidth; Height=SystemParameters.VirtualScreenHeight;
        IsHitTestVisible=false; Focusable=false;
        SourceInitialized+=(s,e)=>{
            var h=new WindowInteropHelper(this).Handle;
            SetWindowLong(h,-20,GetWindowLong(h,-20)|0x080000a0);
            SetWindowDisplayAffinity(h,0x11);
            var matrix=PresentationSource.FromVisual(this).CompositionTarget.TransformFromDevice;
            sx=matrix.M11;sy=matrix.M22;
        };
        idle.Tick+=(s,e)=>{
            var p=System.Windows.Forms.Cursor.Position;
            double x=p.X*sx-Left+24,y=p.Y*sy-Top+20;
            if(x>Width-45)x-=85;
            if(y>Height-45)y-=85;
            if(Math.Abs(dx-x)+Math.Abs(dy-y)>1)Position(x,y);
        };
        Content=layer; layer.Children.Add(marks); layer.Children.Add(drop);
        layer.Children.Add(bubble); bubble.Child=words; pulse.RenderTransform=scale;
        drop.Children.Add(pulse); drop.Children.Add(body);
        var shine=new Ellipse{Fill=Data.Ink("#70FFFFFF"),Width=11,Height=7,
            Margin=new Thickness(0,0,5,4),RenderTransform=new RotateTransform(-45,5,3)};
        drop.Children.Add(shine); drop.Children.Add(symbol);
        dx=SystemParameters.PrimaryScreenWidth-135-Left;dy=70-Top;
    }
    public void Clear(){
        resting=false;idle.Stop();
        flight?.Stop();expiry?.Stop();marks.Children.Clear();Hide();
        scale.BeginAnimation(ScaleTransform.ScaleXProperty,null);
        scale.BeginAnimation(ScaleTransform.ScaleYProperty,null);
    }
    public void Message(string text,string state="",int duration=0){
        resting=false;idle.Stop();expiry?.Stop();
        if(!IsVisible) Show();
        var color=state=="error"?"#E3365A":state=="pause"?"#F2A600":"#FF6233";
        var brush=new LinearGradientBrush(Data.Ink(state==""||state=="listen"?"#FF9C73":color).Color,Data.Ink(color).Color,50);
        body.Fill=brush;
        symbol.Text=state=="done"?"✓":state=="error"?"!":state=="pause"?"Ⅱ":"";
        drop.Visibility=Character?Visibility.Visible:Visibility.Hidden;
        pulse.Visibility=state=="listen"?Visibility.Visible:Visibility.Hidden;
        var anim=new DoubleAnimation(.9,1.34,TimeSpan.FromSeconds(.75)){AutoReverse=true,RepeatBehavior=RepeatBehavior.Forever};
        scale.BeginAnimation(ScaleTransform.ScaleXProperty,state=="listen"&&!Reduce?anim:null);
        scale.BeginAnimation(ScaleTransform.ScaleYProperty,state=="listen"&&!Reduce?anim:null);
        words.Text=text;
        bubble.Visibility=text.Length>0?Visibility.Visible:Visibility.Hidden;
        bubble.Measure(new Size(380,182));
        Position(dx,dy);
        if(duration>0) expiry=Data.Later(duration,Clear);
    }
    void Position(double x,double y) {
        dx=x; dy=y;
        Canvas.SetLeft(drop,x-5);Canvas.SetTop(drop,y-5);
        var size=bubble.DesiredSize;
        Canvas.SetLeft(bubble,Math.Max(4,Math.Min(Width-size.Width-5,x+14-size.Width/2)));
        Canvas.SetTop(bubble,Math.Max(4,y+90+size.Height<Height?y+(marks.Children.Count>0?90:44):y-size.Height-15));
    }
    void Fly(double x,double y) {
        flight?.Stop();
        if(Reduce||!Character){Position(x,y);return;}
        double u=dx,v=dy,d=Math.Sqrt((x-u)*(x-u)+(y-v)*(y-v)),duration=Math.Max(.55,Math.Min(d/900,1.2));
        var watch=System.Diagnostics.Stopwatch.StartNew();
        flight=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(33)};
        flight.Tick+=(s,e)=>{
            double t=Math.Min(1,watch.Elapsed.TotalSeconds/duration);
            double a=t*t*(3-2*t);
            Position(u+(x-u)*a,Math.Max(6,v+(y-v)*a-4*a*(1-a)*Math.Min(.22*d,110)));
            if(t>=1) flight.Stop();
        };
        flight.Start();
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
        if(verb=="answer"&&!args.ContainsKey("x")){Message(label);return;}
        var group=new Canvas{Tag=id};
        marks.Children.Add(group);
        string hex=args.S("color","#FF6233");
        if(hex.StartsWith("#")&&hex.Length==9)hex="#"+hex.Substring(7)+hex.Substring(1,6);
        var ink=Data.Ink(hex);
        double pen=Math.Min(18,Math.Max(2,args.N("width",3)));
        void add(FrameworkElement item,double left,double top) {
            Canvas.SetLeft(item,left);Canvas.SetTop(item,top);group.Children.Add(item);
        }
        if(verb=="box"||verb=="highlight"||verb=="circle"||verb=="ellipse") {
            if(verb=="circle"){w=2*fx*args.N("r");h=2*fy*args.N("r");x-=w/2;y-=h/2;}
            Shape box=verb=="circle"||verb=="ellipse"?(Shape)new Ellipse():new Rectangle{RadiusX=9,RadiusY=9};
            box.Width=w;box.Height=h;box.Stroke=ink;box.StrokeThickness=pen;
            if(verb=="highlight") box.Fill=new SolidColorBrush(ink.Color){Opacity=.22};
            add(box,x,y);
        } else if(verb=="line"||verb=="arrow"){
            double tx=ox+args.N("x2")*fx,ty=oy+args.N("y2")*fy,b=Math.Atan2(ty-y,tx-x);
            add(new Line{X1=x,Y1=y,X2=tx,Y2=ty,Stroke=ink,StrokeThickness=pen},0,0);
            if(verb=="arrow") foreach(double da in new[]{-.52,.52})
                add(new Line{X1=tx,Y1=ty,X2=tx-15*Math.Cos(b+da),Y2=ty-15*Math.Sin(b+da),Stroke=ink,StrokeThickness=pen},0,0);
            Fly(tx,ty);
        } else if(verb=="stroke"||verb=="marker"||verb=="pen"){
            var path=new Polyline{Stroke=ink,StrokeThickness=verb=="marker"?16:pen,Opacity=verb=="marker"?.45:1,StrokeLineJoin=PenLineJoin.Round};
            bool absolute=verb=="stroke";
            if(!absolute) path.Points.Add(new Point(x,y));
            foreach(var pair in (IEnumerable)args[absolute?"pts":"moves"]){
                var p=(IList)pair; x=(absolute?ox:x)+fx*Convert.ToDouble(p[0]);y=(absolute?oy:y)+fy*Convert.ToDouble(p[1]);
                path.Points.Add(new Point(x,y));
            }
            add(path,0,0);
        } else Fly(x,y);
        if(verb=="step") label=args.S("n")+"  "+label;
        if(label!=""){
            var card=new Border{Background=verb=="step"?ink:Data.Ink("#F51D1F26"),CornerRadius=new CornerRadius(9),
                Padding=new Thickness(10,6,10,6),MaxWidth=325,Child=new TextBlock{Text=label,FontSize=14,Foreground=Brushes.White,TextWrapping=TextWrapping.Wrap}};
            card.Measure(new Size(325,Height));
            add(card,Math.Max(3,Math.Min(x,Width-card.DesiredSize.Width-3)),Math.Max(3,y-card.DesiredSize.Height-5));
        }
        if(!Reduce) group.BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(180)));
        if(!args.ContainsKey("keep")) Data.Later(8500,()=>marks.Children.Remove(group));
    }
}
