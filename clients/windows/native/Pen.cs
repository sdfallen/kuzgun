using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using Drawing = System.Drawing;

/// A line drawn by hand: thick where the pen lands, thinner on its way, never quite straight.
class Ink : FrameworkElement {
    const double Dense=5; // pixels between two points of it
    readonly Point[] path; readonly double[] at;
    readonly double width; readonly bool even; readonly Brush brush;
    readonly DrawingGroup seen=new DrawingGroup(); // changed in place: the window is not laid out again for every frame
    double drawn=-1;
    public double Length=>at[at.Length-1];
    /// Seconds it takes: a small mark is there at once, a large one is seen being drawn.
    public static double Time(IList<Point> path)=>Math.Max(.16,Math.Min(.75,.12+path.Skip(1).Zip(path,(b,a)=>(b-a).Length).Sum()/1900));
    public double Drawn{set{if(value==drawn)return;drawn=value;using(var dc=seen.Open())Trace(dc);}}
    protected override void OnRender(DrawingContext dc)=>dc.DrawDrawing(seen);
    /// even: the same width all along, for a highlighter and for lines that are measured.
    public Ink(IList<Point> through,double width,Brush brush,bool even=false){
        this.width=width;this.even=even;this.brush=brush;
        var dense=new List<Point>{through[0]};
        for(int i=1;i<through.Count;i++){
            var way=through[i]-through[i-1];int n=Math.Max(1,(int)(way.Length/Dense));
            for(int k=1;k<=n;k++)dense.Add(through[i-1]+way*k/n);
        }
        path=dense.ToArray();at=new double[path.Length];
        for(int i=1;i<path.Length;i++)at[i]=at[i-1]+(path[i]-path[i-1]).Length;
    }
    double Half(double way){
        if(even)return width/2;
        double k=way/Math.Max(60,Length);
        return width/2*(.5+.5*Math.Exp(-4.5*k))*(1+.07*Math.Sin(way/23)+.05*Math.Sin(way/9.1+1));
    }
    void Trace(DrawingContext dc){
        if(drawn<=0)return;
        double end=Length*Math.Min(1,drawn);
        int n=Array.BinarySearch(at,end);if(n<0)n=~n;
        n=Math.Min(n,path.Length-1);
        var line=new List<Point>(n+1);
        for(int i=0;i<n;i++)line.Add(path[i]);
        double part=n==0?0:(end-at[n-1])/Math.Max(.001,at[n]-at[n-1]);
        line.Add(n==0?path[0]:path[n-1]+(path[n]-path[n-1])*part);
        var left=new Point[line.Count];var right=new Point[line.Count];
        for(int i=0;i<line.Count;i++){
            var along=line[Math.Min(i+1,line.Count-1)]-line[Math.Max(i-1,0)];
            if(along.Length<.01)along=new Vector(1,0);
            along.Normalize();
            var side=new Vector(-along.Y,along.X)*Half(i<n?at[i]:end);
            left[i]=line[i]+side;right[line.Count-1-i]=line[i]-side;
        }
        var shape=new StreamGeometry{FillRule=FillRule.Nonzero};
        using(var g=shape.Open()){g.BeginFigure(left[0],true,true);g.PolyLineTo(left,false,false);g.PolyLineTo(right,false,false);}
        shape.Freeze();
        dc.DrawGeometry(brush,null,shape);
        if(brush.Opacity<1)return; // round ends would show where they overlap
        double r=Half(0);dc.DrawEllipse(brush,null,line[0],r,r);
        r=Half(end);dc.DrawEllipse(brush,null,line[line.Count-1],r,r);
    }

    // The ways a hand goes ----------------------------------------------------
    static readonly Random chance=new Random();
    static double Some(double most)=>(chance.NextDouble()*2-1)*most;
    /// Around something, a little past where it began.
    public static List<Point> Loop(Rect r){
        var p=new List<Point>();double from=-2.6+Some(.2),turn=2*Math.PI+.34+Some(.1),lean=Some(.02),drift=Math.Min(7,2+Math.Min(r.Width,r.Height)*.05);
        double cx=r.X+r.Width/2,cy=r.Y+r.Height/2,phase=chance.NextDouble()*6;
        // Around a line of text it is no oval but keeps close to it, with round ends.
        double flat=2/(2.2+Math.Min(2,(Math.Max(r.Width,r.Height)/Math.Max(1,Math.Min(r.Width,r.Height))-1)*.7));
        double Round(double v)=>Math.Sign(v)*Math.Pow(Math.Abs(v),flat);
        for(int i=0;i<=72;i++){
            double k=i/72.0,a=from+turn*k,more=drift*k+.01*Math.Min(r.Width,r.Height)*Math.Sin(2*a+phase);
            double x=(r.Width/2+more)*Round(Math.Cos(a)),y=(r.Height/2+more)*Round(Math.Sin(a));
            p.Add(new Point(cx+x+y*lean,cy+y-x*lean));
        }
        return p;
    }
    /// A box with round corners, begun and ended at its upper left one.
    public static List<Point> Box(Rect r){
        double c=Math.Min(14,Math.Min(r.Width,r.Height)*.28);var p=new List<Point>();
        double w=Math.Min(2.5,Math.Min(r.Width,r.Height)*.02);
        Point near(double x,double y)=>new Point(x+Some(w),y+Some(w));
        void corner(double x,double y,double from){for(int i=0;i<=6;i++){double a=from+Math.PI/2*i/6;p.Add(new Point(x+c*Math.Cos(a),y+c*Math.Sin(a)));}}
        p.Add(near(r.Left,r.Top+c+Math.Min(16,r.Height*.2)));
        corner(r.Left+c,r.Top+c,Math.PI);p.Add(near(r.Left+r.Width/2,r.Top));
        corner(r.Right-c,r.Top+c,-Math.PI/2);p.Add(near(r.Right,r.Top+r.Height/2));
        corner(r.Right-c,r.Bottom-c,0);p.Add(near(r.Left+r.Width/2,r.Bottom));
        corner(r.Left+c,r.Bottom-c,Math.PI/2);p.Add(near(r.Left-1,r.Top+r.Height*.6));
        p.Add(near(r.Left-1,r.Top+c));
        return p;
    }
    /// From one place to another, with a slight bow; bend: how far it swings out, as a part of its length.
    public static List<Point> Way(Point a,Point b,double bend){
        var p=new List<Point>();var way=b-a;var out_=new Vector(-way.Y,way.X)*bend;var mid=a+way/2+out_;
        for(int i=0;i<=24;i++){double t=i/24.0,u=1-t;p.Add(new Point(u*u*a.X+2*u*t*mid.X+t*t*b.X,u*u*a.Y+2*u*t*mid.Y+t*t*b.Y));}
        return p;
    }
    public static IEnumerable<List<Point>> Dashes(IList<Point> path){
        const double on=7,off=6;double way=0;var dash=new List<Point>{path[0]};
        for(int i=1;i<path.Count;i++){
            Point a=path[i-1];double left=(path[i]-a).Length;
            while(left>0){
                double within=way%(on+off),step=Math.Min(left,(within<on?on:on+off)-within+.001);
                var b=a+(path[i]-a)*(step/left);
                if(within<on)dash.Add(b);
                way+=step;left-=step;a=b;
                if(way%(on+off)>=on){if(dash.Count>1)yield return dash;dash=new List<Point>();}
                else if(dash.Count==0)dash.Add(b);
            }
        }
        if(dash.Count>1)yield return dash;
    }
    public static List<Point> Tip(Point from,Point to,double size){
        var back=from-to;if(back.Length<.01)back=new Vector(-1,0);
        back.Normalize();back*=size;
        Point turned(double a)=>to+new Vector(back.X*Math.Cos(a)-back.Y*Math.Sin(a),back.X*Math.Sin(a)+back.Y*Math.Cos(a));
        return new List<Point>{turned(.5),to,turned(-.46)};
    }
    /// A smooth line through all the points (Catmull-Rom).
    public static List<Point> Smooth(IList<Point> p){
        if(p.Count<3)return Way(p[0],p[p.Count-1],.012*(chance.Next(2)*2-1));
        var o=new List<Point>{p[0]};
        for(int i=0;i+1<p.Count;i++){
            Point a=p[Math.Max(0,i-1)],b=p[i],c=p[i+1],d=p[Math.Min(p.Count-1,i+2)];
            int n=Math.Max(1,(int)((c-b).Length/6));
            for(int k=1;k<=n;k++){
                double t=k/(double)n,t2=t*t,t3=t2*t;
                double on(double u,double v,double w,double z)=>.5*(2*v+(w-u)*t+(2*u-5*v+4*w-z)*t2+(3*v-u-3*w+z)*t3);
                o.Add(new Point(on(a.X,b.X,c.X,d.X),on(a.Y,b.Y,c.Y,d.Y)));
            }
        }
        return o;
    }
}

/// The colours a mark can have, and what lies behind it on the screen.
static class Shade {
    static readonly Dictionary<string,string> names=new Dictionary<string,string>{{"red","#FF3B30"},{"orange","#FF9500"},{"yellow","#FFD60A"},
        {"green","#2FBF5B"},{"mint","#00C7BE"},{"teal","#30B0C7"},{"cyan","#32ADE6"},{"blue","#1E8FFF"},{"indigo","#5E5CE6"},{"purple","#BF4FDB"},
        {"pink","#FF2D78"},{"brown","#A2845E"},{"gray","#8E8E93"},{"white","#F5F5F7"},{"black","#141416"}};
    public static Color Of(string name){
        if(names.TryGetValue(name,out string hex))name=hex;
        if(name.StartsWith("#")&&name.Length==9)name="#"+name.Substring(7)+name.Substring(1,6);
        return Data.Ink(name==""?names["red"]:name).Color;
    }
    public static bool Light(Color c)=>c.R*.3+c.G*.59+c.B*.11>140;
    static double Far(Color a,Color b)=>Math.Sqrt(Math.Pow(a.R-b.R,2)*.6+Math.Pow(a.G-b.G,2)*1.2+Math.Pow(a.B-b.B,2)*.5);
    /// The colour asked for, or one that can be seen there.
    public static Color On(Color wanted,Color ground)=>Far(wanted,ground)>=75?wanted:
        new[]{"red","yellow","blue","green"}.Select(Of).OrderByDescending(c=>Far(c,ground)).First();
    public class Ground{public Color Colour;public bool Calm;}
    /// place: physical pixels. Kuzgun's own windows are in no picture of the screen, so this is what is under them.
    public static Task<Ground> Under(Int32Rect place)=>Task.Run(()=>{
        try{
            int w=Math.Max(4,place.Width),h=Math.Max(4,place.Height);
            using(var shot=new Drawing.Bitmap(w,h,Drawing.Imaging.PixelFormat.Format32bppRgb)){
                using(var g=Drawing.Graphics.FromImage(shot))g.CopyFromScreen(place.X,place.Y,0,0,new Drawing.Size(w,h));
                var bits=shot.LockBits(new Drawing.Rectangle(0,0,w,h),Drawing.Imaging.ImageLockMode.ReadOnly,Drawing.Imaging.PixelFormat.Format32bppRgb);
                var raw=new byte[bits.Stride*h];Marshal.Copy(bits.Scan0,raw,0,raw.Length);shot.UnlockBits(bits);
                double r=0,g2=0,b=0,light=0,square=0;int n=0,step=Math.Max(1,(int)Math.Sqrt(w*(double)h/6000));
                for(int y=0;y<h;y+=step)for(int x=0;x<w;x+=step){
                    int i=y*bits.Stride+x*4;double l=raw[i+2]*.3+raw[i+1]*.59+raw[i]*.11;
                    b+=raw[i];g2+=raw[i+1];r+=raw[i+2];light+=l;square+=l*l;n++;
                }
                return new Ground{Colour=Color.FromRgb((byte)(r/n),(byte)(g2/n),(byte)(b/n)),Calm=Math.Sqrt(Math.Max(0,square/n-light/n*(light/n)))<11};
            }
        }catch(Exception){return new Ground{Colour=Colors.Gray};} // the screen is locked, or the place is off it
    });
}

/// What is said and what is drawn, one after the other as a teacher does it: a sentence, the lines that go with it,
/// and the next sentence only when the last one could be read.
class Lesson {
    class Piece{
        public Action Start;public Func<double,bool> Done;public bool Word;public Task Needs;
        public double Began=-1,Lasts;public bool Over;
    }
    readonly List<Piece> pieces=new List<Piece>();
    readonly System.Diagnostics.Stopwatch clock=System.Diagnostics.Stopwatch.StartNew();
    int next;bool moving;
    public bool Busy=>next<pieces.Count||pieces.Any(p=>!p.Over);
    /// All of it has been shown.
    public event Action Shown;
    /// WPF falls back to every other frame when nothing moves, and takes a while to come up again: this speck keeps
    /// moving, also between two sentences.
    public readonly System.Windows.Shapes.Rectangle Speck=new System.Windows.Shapes.Rectangle{Width=2,Height=2,Fill=Data.Ink("#01808080"),RenderTransform=new TranslateTransform()};
    /// draw: gets how much of it is there, 0 to 1. needs: what has to be known before it can begin.
    public void Draw(double seconds,Action start,Action<double> draw,Task needs=null)=>
        Add(new Piece{Start=start,Lasts=seconds,Needs=needs,Done=t=>{draw(Math.Min(1,t/seconds));return t>=seconds;}});
    /// Something that waits for all before it. done: is it read?
    public void Say(Action start,Func<double,bool> done)=>Add(new Piece{Start=start,Done=done,Word=true});
    void Add(Piece p){
        pieces.Add(p);
        if(!moving){moving=true;CompositionTarget.Rendering+=Frame;}
    }
    public void Clear(){pieces.Clear();next=0;if(moving){moving=false;CompositionTarget.Rendering-=Frame;}}
    bool Ready(double now){
        if(pieces[next].Needs is Task t&&!t.IsCompleted)return false;
        if(next==0)return true;
        if(pieces[next].Word)return pieces.Take(next).All(p=>p.Over);
        var last=pieces[next-1];
        // The hand sets off for the next line when the one before is nearly done; after words, once they have begun.
        return last.Over||now-last.Began>=(last.Word?.45:last.Lasts*.7);
    }
    void Frame(object s,EventArgs e){
        double now=clock.Elapsed.TotalSeconds;
        ((TranslateTransform)Speck.RenderTransform).X=now*40%2;
        for(int i=0;i<next&&i<pieces.Count;i++)if(!pieces[i].Over)pieces[i].Over=pieces[i].Done(now-pieces[i].Began);
        while(next<pieces.Count&&Ready(now)){var p=pieces[next++];p.Began=now;p.Start?.Invoke();}
        if(Busy)return;
        Clear();Shown?.Invoke();
    }
}

/// Tells once when the user turns the wheel or presses a mouse button: a mark no longer lies on what it showed.
class Hands {
    struct Device{public ushort Page,Usage;public uint Flags;public IntPtr Target;}
    [DllImport("user32.dll")] static extern bool RegisterRawInputDevices(Device[] devices,uint count,uint size);
    [DllImport("user32.dll")] static extern uint GetRawInputData(IntPtr input,uint command,byte[] data,ref uint size,uint header);
    readonly IntPtr window;bool on;
    public bool Watching=>on;
    public event Action Used;
    public Hands(Window w){
        window=new WindowInteropHelper(w).EnsureHandle();
        HwndSource.FromHwnd(window).AddHook((IntPtr h,int message,IntPtr a,IntPtr input,ref bool handled)=>{
            if(message!=0xFF||!on)return IntPtr.Zero;
            uint size=64,head=(uint)(IntPtr.Size==8?24:16);var raw=new byte[size];
            if(GetRawInputData(input,0x10000003,raw,ref size,head)==uint.MaxValue)return IntPtr.Zero;
            // Buttons and wheel are flags two words into the mouse part. Also of device 0: a touchpad's driver scrolls that way.
            if((BitConverter.ToUInt16(raw,(int)head+4)&0x0D55)!=0)Used?.Invoke();
            return IntPtr.Zero;
        });
    }
    public void Watch(bool yes){
        if(on==yes)return;
        on=yes;
        RegisterRawInputDevices(new[]{new Device{Page=1,Usage=2,Flags=yes?0x100u:1u,Target=yes?window:IntPtr.Zero}},1,(uint)Marshal.SizeOf(typeof(Device)));
    }
}

/// The place of a lesson: sentences one under the other and the figure beside them, straight on the screen where
/// nothing is, on a plate where something is.
class Sheet : Canvas {
    const double Pause=.4,Between=12,Round=20;
    readonly Rect words;readonly Border plate=new Border{CornerRadius=new CornerRadius(Round),Opacity=0,Visibility=Visibility.Collapsed,
        CacheMode=new BitmapCache()}; // a picture of itself: its shadow is not worked out again for every letter above it

    readonly Canvas figure=new Canvas(),text=new Canvas();
    readonly bool light;
    readonly Cross cross;
    double next;
    public Sheet(Rect place,Rect words,bool calm,Color ground,Point corner,Cross cross,Action close){
        this.words=words;light=calm&&Shade.Light(ground);
        place.Inflate(14,14);
        plate.Width=place.Width;plate.Height=place.Height;SetLeft(plate,place.X);SetTop(plate,place.Y);
        plate.Background=Data.Ink(light?"#FAFCFCFD":"#FA17171A");plate.BorderBrush=Data.Ink(light?"#1A000000":"#24FFFFFF");plate.BorderThickness=new Thickness(1);
        plate.Effect=new System.Windows.Media.Effects.DropShadowEffect{BlurRadius=26,ShadowDepth=6,Direction=270,Opacity=.32};
        Children.Add(plate);Children.Add(figure);Children.Add(text);
        if(!calm)Solid();
        this.cross=cross;cross.Put(corner.X+place.Right-34,corner.Y+place.Y+6,light,close);
    }
    /// What is under it no longer is what it was put on.
    public void Solid(){
        if(plate.Tag!=null)return;
        plate.Tag="";plate.Visibility=Visibility.Visible;plate.BeginAnimation(OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(1,TimeSpan.FromMilliseconds(220)));
    }
    public void Close()=>cross.Hide();
    Color Tone(string name){
        if(name=="ink"||name=="")return light?Shade.Of("#1C1C1E"):Shade.Of("white");
        if(name=="gray")return Shade.Of(light?"#6E6E73":"#98989D");
        return Shade.On(Shade.Of(light&&name=="yellow"?"#C99700":name),light?Colors.White:Shade.Of("#17171A"));
    }
    Brush Paint(string name){var b=new SolidColorBrush(Tone(name));b.Freeze();return b;}
    public void Write(Lesson lesson,string said,string colour){
        var line=new Written(Paint(colour));
        lesson.Say(()=>{
            line.Say(said,words.Width);
            if(next>0&&next+line.Tall>words.Height){ // the board is full: it is wiped and written on from the top
                foreach(UIElement old in text.Children)old.BeginAnimation(OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(0,TimeSpan.FromMilliseconds(180)));
                next=0;
            }
            SetLeft(line,words.X-Written.Before);SetTop(line,words.Y+next-Written.Above);
            next+=line.Tall+Between;text.Children.Add(line);
        },t=>!line.Writing&&t>said.Length/62.0+Pause);
    }
    static IEnumerable<IDictionary<string,object>> All(IDictionary<string,object> of,string key)=>
        of.TryGetValue(key,out object v)&&v is System.Collections.IEnumerable list?list.Cast<IDictionary<string,object>>():new IDictionary<string,object>[0];
    static double N(IDictionary<string,object> d,string key)=>Convert.ToDouble(d[key]);
    /// One more part of the figure; its lines are drawn together.
    public void Figure(Lesson lesson,IDictionary<string,object> args,Func<double,double,Point> at){
        if(args.ContainsKey("wipe")){lesson.Draw(.18,()=>{foreach(UIElement old in figure.Children)old.BeginAnimation(OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(0,TimeSpan.FromMilliseconds(180)));},k=>{});return;}
        var lines=new List<Ink>();double lasts=.16;
        foreach(var l in All(args,"lines")){
            var path=((System.Collections.IEnumerable)l["pts"]).Cast<System.Collections.IList>().Select(p=>at(Convert.ToDouble(p[0]),Convert.ToDouble(p[1]))).ToList();
            var ink=Paint((string)l["color"]);double width=N(l,"width");
            lasts=Math.Max(lasts,Ink.Time(path));
            if((bool)l["dashed"])lines.AddRange(Ink.Dashes(path).Select(d=>new Ink(d,width,ink,true)));
            else lines.Add(new Ink(path,width,ink,true));
            if((bool)l["tip"])lines.Add(new Ink(Ink.Tip(path[path.Count-2],path[path.Count-1],9),width,ink,true));
        }
        var marks=new List<UIElement>();
        foreach(var d in All(args,"dots")){
            var p=at(N(d,"x"),N(d,"y"));var dot=new System.Windows.Shapes.Ellipse{Width=9,Height=9,Fill=Paint((string)d["color"])};
            SetLeft(dot,p.X-4.5);SetTop(dot,p.Y-4.5);marks.Add(dot);
        }
        foreach(var n in All(args,"notes")){
            var p=at(N(n,"x"),N(n,"y"));var note=Paper.Text((string)n["text"],N(n,"size"));note.Foreground=Paint((string)n["color"]);
            note.Uid=(string)n["of"];note.Measure(new Size(double.PositiveInfinity,double.PositiveInfinity));
            SetLeft(note,p.X-note.DesiredSize.Width/2);SetTop(note,p.Y-note.DesiredSize.Height/2);marks.Add(note);
        }
        foreach(var m in marks)m.Opacity=0;
        bool named=false;
        lesson.Draw(lasts,()=>{
            foreach(var old in figure.Children.OfType<TextBlock>().Where(o=>marks.Any(m=>m.Uid==o.Uid)&&o.Uid!="").ToList())figure.Children.Remove(old); // named anew
            foreach(var l in lines)figure.Children.Add(l);foreach(var m in marks)figure.Children.Add(m);},k=>{
            // The hand starts and stops softly.
            double soft=k*k*(3-2*k);foreach(var l in lines)l.Drawn=soft;
            if(k<.6||named)return;
            named=true;foreach(var m in marks)m.BeginAnimation(OpacityProperty,new System.Windows.Media.Animation.DoubleAnimation(1,TimeSpan.FromMilliseconds(180)));
        });
    }
}

/// Takes a lesson off the screen: the only part of it that can be pressed.
class Cross : Window {
    readonly Border face=new Border{CornerRadius=new CornerRadius(14),Cursor=System.Windows.Input.Cursors.Hand};
    readonly System.Windows.Shapes.Path sign=new System.Windows.Shapes.Path{Data=Geometry.Parse("M0,0 L9,9 M9,0 L0,9"),StrokeThickness=1.8,
        StrokeStartLineCap=PenLineCap.Round,StrokeEndLineCap=PenLineCap.Round,HorizontalAlignment=HorizontalAlignment.Center,VerticalAlignment=VerticalAlignment.Center};
    Action close;
    public Cross(){
        WindowStyle=WindowStyle.None;Background=Brushes.Transparent;ResizeMode=ResizeMode.NoResize;ShowInTaskbar=false;Topmost=true;ShowActivated=false;Focusable=false;
        Width=Height=28;Title="Kuzgun";
        face.Child=sign;Content=face;
        SourceInitialized+=(s,e)=>Data.Unseen(this,0x08000080); // NOACTIVATE|TOOLWINDOW
        MouseLeftButtonUp+=(s,e)=>close?.Invoke();
        new WindowInteropHelper(this).EnsureHandle();
    }
    public void Put(double x,double y,bool light,Action pressed){
        close=pressed;sign.Stroke=Data.Ink(light?"#8C3C3C43":"#99EBEBF5");face.Background=Data.Ink(light?"#14000000":"#1FFFFFFF");
        Left=x;Top=y;Show();
    }
}
