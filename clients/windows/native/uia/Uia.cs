// freefall-uia.exe: reads the clickable controls of one window through UI
// Automation for the engine (uia.py). One request per stdin line, one JSON
// line back, until stdin closes. Rects are physical screen pixels.
//   list <id> <hwnd>   -> {"id":..,"ms":..,"els":[{"role","name","aid","x","y","w","h"}]}
//   page <id> <hwnd>   -> {"id":..,"url","title","text","links":[[name, address]]} of the web page in it
//   at <id> <x> <y>    -> {"id":..,"names":[name of the element there and its ancestors]}
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows.Automation;

static class Uia
{
    const int MaxElements = 300;

    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);

    static readonly ControlType[] Clickable = {
        ControlType.Button, ControlType.SplitButton, ControlType.MenuItem, ControlType.TabItem,
        ControlType.CheckBox, ControlType.RadioButton, ControlType.Hyperlink, ControlType.ListItem,
        ControlType.TreeItem, ControlType.ComboBox, ControlType.Edit, ControlType.Document, ControlType.DataItem,
    };

    [STAThread]
    static void Main()
    {
        SetProcessDpiAwarenessContext(new IntPtr(-4)); // per-monitor v2: physical pixels
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        Console.InputEncoding = new System.Text.UTF8Encoding(false);
        var json = new JavaScriptSerializer { MaxJsonLength = 1 << 24 };
        var types = new List<Condition>();
        foreach (var t in Clickable) types.Add(new PropertyCondition(AutomationElement.ControlTypeProperty, t));
        var want = new AndCondition(new OrCondition(types.ToArray()),
            new PropertyCondition(AutomationElement.IsOffscreenProperty, false),
            new PropertyCondition(AutomationElement.IsEnabledProperty, true));
        var cache = new CacheRequest { TreeScope = TreeScope.Element, AutomationElementMode = AutomationElementMode.None };
        cache.Add(AutomationElement.NameProperty);
        cache.Add(AutomationElement.AutomationIdProperty);
        cache.Add(AutomationElement.ControlTypeProperty);
        cache.Add(AutomationElement.BoundingRectangleProperty);
        cache.Add(AutomationElement.IsKeyboardFocusableProperty);
        string line;
        while ((line = Console.ReadLine()) != null)
        {
            var parts = line.Split(' ');
            var reply = new Dictionary<string, object>();
            try
            {
                reply["id"] = long.Parse(parts[1]);
                if (parts[0] == "list") reply["els"] = List(new IntPtr(long.Parse(parts[2])), want, cache, reply);
                else if (parts[0] == "page") Page(new IntPtr(long.Parse(parts[2])), reply);
                else if (parts[0] == "at") reply["names"] = At(double.Parse(parts[2]), double.Parse(parts[3]));
            }
            catch (Exception e) { reply["error"] = e.GetType().Name + ": " + e.Message; }
            Console.Out.WriteLine(json.Serialize(reply));
            Console.Out.Flush();
        }
    }

    static List<object> List(IntPtr hwnd, Condition want, CacheRequest cache, Dictionary<string, object> reply)
    {
        var watch = Stopwatch.StartNew();
        var root = AutomationElement.FromHandle(hwnd);
        AutomationElementCollection found;
        using (cache.Activate()) found = root.FindAll(TreeScope.Descendants, want);
        var els = new List<object>();
        foreach (AutomationElement e in found)
        {
            var c = e.Cached;
            var r = c.BoundingRectangle;
            if (r.IsEmpty || r.Width < 1 || r.Height < 1) continue;
            // A text box nobody can type in (status bar panes) is not a field.
            if ((c.ControlType == ControlType.Edit || c.ControlType == ControlType.Document) && !c.IsKeyboardFocusable) continue;
            els.Add(new Dictionary<string, object> {
                {"role", c.ControlType.ProgrammaticName.Replace("ControlType.", "")},
                {"name", c.Name ?? ""}, {"aid", c.AutomationId ?? ""},
                {"x", (int)r.X}, {"y", (int)r.Y}, {"w", (int)r.Width}, {"h", (int)r.Height},
            });
            if (els.Count >= MaxElements) break;
        }
        reply["ms"] = watch.ElapsedMilliseconds;
        return els;
    }

    /// The visible web page's document: all of its text, not only the part on the screen.
    static void Page(IntPtr hwnd, Dictionary<string, object> reply)
    {
        var root = AutomationElement.FromHandle(hwnd);
        var doc = root.FindFirst(TreeScope.Descendants, new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Document),
            new PropertyCondition(AutomationElement.IsOffscreenProperty, false)));
        if (doc == null) return;
        object pattern;
        reply["title"] = doc.Current.Name ?? "";
        reply["url"] = doc.TryGetCurrentPattern(ValuePattern.Pattern, out pattern) ? ((ValuePattern)pattern).Current.Value ?? "" : "";
        reply["text"] = doc.TryGetCurrentPattern(TextPattern.Pattern, out pattern)
            ? ((TextPattern)pattern).DocumentRange.GetText(200000) ?? "" : "";
        var links = new List<string[]>();
        var cache = new CacheRequest { TreeScope = TreeScope.Element, AutomationElementMode = AutomationElementMode.None };
        cache.Add(AutomationElement.NameProperty);
        cache.Add(ValuePattern.ValueProperty);
        using (cache.Activate())
            foreach (AutomationElement e in doc.FindAll(TreeScope.Descendants,
                     new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Hyperlink)))
            {
                var to = e.GetCachedPropertyValue(ValuePattern.ValueProperty) as string;
                if (!string.IsNullOrEmpty(to) && !string.IsNullOrEmpty(e.Cached.Name)) links.Add(new[] { e.Cached.Name, to });
                if (links.Count >= 600) break;
            }
        reply["links"] = links;
    }

    static List<string> At(double x, double y)
    {
        var names = new List<string>();
        var e = AutomationElement.FromPoint(new System.Windows.Point(x, y));
        var walker = TreeWalker.ControlViewWalker;
        for (int i = 0; e != null && i < 4; i++, e = walker.GetParent(e))
            names.Add(e.Current.Name ?? "");
        return names;
    }
}
