using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows;
using System.Windows.Threading;
using Map=System.Collections.Generic.Dictionary<string,object>;

partial class Desktop {
    const string Warn="\uE7BA", Info="\uE946", Ok="\uE73E", Halt="\uE71A";

    void Fail(string why){
        failed=true;overlay.Clear();
        Notice(why,Warn,retry:op=="run");
    }
    void Write(object request)=>Send(child,request);
    void Send(Process p,object request){
        try{
            if(p==null||p.HasExited)return;
            byte[] bytes=Encoding.UTF8.GetBytes(json.Serialize(request)+"\n");
            p.StandardInput.BaseStream.Write(bytes,0,bytes.Length);
            p.StandardInput.BaseStream.Flush();
        }catch(IOException){if(p==child)StopPipe();}
    }
    void StopPipe(){
        try{child?.StandardInput.Close();}catch(Exception){}
    }
    void Stop(){
        overlay.Clear();
        if(child==null)return;
        if(op=="run")Show("WorkTitle","Duruyor…");
        Write(new{op="stop"});
        if(quitting||op!="run"&&op!="mic")StopPipe(); // the engine stays for the next task
        var pending=child;int asked=serial;
        Data.Later(8000,()=>{
            if(child==pending&&serial==asked&&!pending.HasExited){
                try{pending.Kill();}catch(InvalidOperationException){}
            }
        });
    }
    /// One engine process. Events reach Event() only while it is the running child.
    Process Spawn(){
        var info=new ProcessStartInfo(Path.Combine(engine,"python.exe"),"-I -B -u bridge.py"){
            WorkingDirectory=engine, UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true, RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8
        };
        foreach(string k in info.EnvironmentVariables.Keys.Cast<string>().ToArray())
            if(k.EndsWith("_API_KEY",StringComparison.OrdinalIgnoreCase)||
               k.StartsWith("FREEFALL_",StringComparison.OrdinalIgnoreCase)&&k!="FREEFALL_CODEX_BIN")
                info.EnvironmentVariables.Remove(k);
        info.EnvironmentVariables["FREEFALL_TRACE"]="1"; // what it does goes to the log
        var p=new Process{StartInfo=info};
        p.OutputDataReceived+=(s,e)=>{
            if(e.Data==null)return;
            composer.Dispatcher.BeginInvoke(new Action(()=>{
                try{
                    var d=json.Deserialize<Map>(e.Data);
                    if(child==p)Event(d);
                    else if(d.S("event")=="caption"||d.S("event")=="news"||d.S("event")=="due")Event(d); // they outlast the task
                    else if(p==spare&&hands&&d.S("event")!="checked")Event(d);
                    else if(child==null&&(p==spare||spare==null))Checked(d); // a waiting spare is silent, but for this
                }
                catch(Exception ex){Stop();Fail("Motor yanıtı okunamadı. "+ex.Message);}
            }));
        };
        int id=0;
        p.ErrorDataReceived+=(s,e)=>{if(!string.IsNullOrEmpty(e.Data))Log.Engine(id,e.Data);};
        p.Start();id=p.Id;
        try{p.PriorityClass=ProcessPriorityClass.BelowNormal;}catch(Exception){} // the composer keeps its frames
        p.BeginOutputReadLine();p.BeginErrorReadLine();
        System.Threading.Tasks.Task.Run(()=>{
            p.WaitForExit();
            Log.Write("motor "+id+" kapandı, kod "+p.ExitCode);
            composer.Dispatcher.BeginInvoke(new Action(()=>{
                if(spare==p){spare=null;p.Dispose();if(child==null)CloseMic();} // the microphone was there
                else Finish(p);
            }),DispatcherPriority.Background);
        });
        return p;
    }
    /// Keep the next task's engine ready: Python loaded, Codex started and signed in.
    void Prewarm(){
        if(quitting||spare!=null)return;
        try{spare=Spawn();spareModel=Model;Send(spare,new{op="warm",model=Model,check=!signedIn});if(composer.IsVisible)Look();}
        catch(Exception){spare=null;}
    }
    /// The composer opened or typing began: the waiting engine gets its model
    /// and the user's window ready, so Enter costs only the reply itself.
    void Look(){if(spare!=null)Send(spare,new{op="look",front=before.ToInt64(),voice=voice&&!offline});}
    /// Another model was picked: its engine takes over, also the listening.
    void Switch(){DropSpare();Prewarm();if(child==null)Relisten();}
    void Relisten(){
        if(!hands||spare==null)return;
        Send(spare,new{op="mic",front=before.ToInt64(),pill=PillAt(),before=Compose(""),offline});
        Send(spare,new{op="hands"});
    }
    void DropSpare(){
        var old=spare;spare=null;
        try{if(old!=null&&!old.HasExited)old.Kill();}catch(Exception){}
    }
    void Start(string operation,object request){
        if(child!=null)return;
        op=operation;failed=false;started=false;
        Process p=null;
        try{
            if((op=="run"||op=="mic")&&spare!=null&&!spare.HasExited&&spareModel==Model){p=spare;spare=null;}
            else{
                p=Spawn();
                if(op=="run"||op=="mic"){DropSpare();spareModel=Model;Send(p,new{op="warm",model=Model});}
            }
            child=p;Refresh();
            if(op=="account")Notice("Oturum denetleniyor…",Info);
            Write(request);
            Limit(p);
        }catch(Exception ex){StopPipe();child=null;Fail(ex.Message);p?.Dispose();if(op=="run")SetRunning(false);}
    }
    void Limit(Process p){
        timeout?.Stop();
        timeout=Data.Later(op=="run"?90000000:op=="setup"?1900000:45000,()=>{
            if(child==p){Stop();Fail("Zaman sınırı doldu.");}
        });
    }
    /// The task is over; its engine waits for the next one.
    void Idle(){
        var p=child;
        if(p==null)return;
        bool run=Over(),other=spare!=null||spareModel!=Model; // another model was picked
        if(quitting||other){try{p.Kill();}catch(InvalidOperationException){}}
        else spare=p;
        if(quitting){Shutdown();return;}
        Back(run);
        if(other)Relisten();
    }
    /// The engine's process ended: the setup and account checks do, a task's only when it failed.
    void Finish(Process p){
        if(child!=p)return;
        hands=false; // its microphone ended with it
        bool run=Over();
        if(!started&&!failed&&!quitting)Fail("Motor yanıt vermeden kapandı. Kurulum dosyalarını kontrol et.");
        p.Dispose();
        if(quitting){Shutdown();return;}
        Back(run);
    }
    bool Over(){
        timeout?.Stop();timer?.Stop();micHeld=attending=false;
        bool run=op=="run";
        child=null;
        if(run){SetRunning(false);overlay.Cursor.Leave(Dock());}
        if(!hands){Listening(false);Label("Hint").Text="Bilgisayarı kontrol et";}
        Refresh();
        op=null;
        return run;
    }
    void Back(bool run){
        if(run&&composer.IsVisible){composer.Activate();Draft.Focus();}
        Prewarm();
        if(hands&&spare!=null)Send(spare,new{op="context",before=Compose(""),front=before.ToInt64()});
        if(Draft.Text!="")Think(); // typed while the task was ending
    }
    // Claude Code on a PC without it ------------------------------------------

    /// The waiting engine found out whether Claude Code is installed and signed in.
    void Checked(Map d){
        if(!Model.StartsWith("claude-cli:"))return;
        if(d.S("need")=="ok")signedIn=true;
        else if(d.S("need")!="")Need(d.S("need"));
    }
    /// One button for what is missing. "Kur" goes on to the sign-in by itself.
    void Need(string what,string why=""){
        failed=true;signedIn=false;overlay.Clear();
        bool install=what=="missing";
        Notice(why!=""?why:install?"Kuzgun, Claude Code ile çalışır. Bu bilgisayarda kurulu değil.":
            "Claude hesabına giriş yapılmamış.",Info,button:install?"Kur":"Giriş yap",act:SetUp);
    }
    void SetUp(){
        if(child!=null)return;
        DropSpare(); // it holds the signed-out state
        Start("setup",new{op="setup"});
    }

    /// A short present-tense title for the pill, from the command the engine sent.
    static string Doing(string line){
        string verb=line.Split(' ')[0].ToLowerInvariant();
        string rest=line.Length>verb.Length?line.Substring(verb.Length).Trim():"";
        switch(verb){
        case "click": case "double_click": case "right_click": case "triple_click":
            return rest.StartsWith("\"")?"Tıklıyor  "+rest.Trim('"'):"Tıklıyor…"; // click "Kaydet": a control by name
        case "type": return "Yazıyor  "+rest.Trim('"');
        case "press": return "Tuşa basıyor  "+rest;
        case "scroll": return "Kaydırıyor…";
        case "move": case "hover": return "İmleci taşıyor…";
        case "drag": return "Sürüklüyor…";
        case "wait": return rest=="user"?"Sıra sende":rest.StartsWith("until ")?"Bekliyor  "+rest.Substring(6):"Bekliyor";
        case "2048": return "2048 oynuyor  "+rest;
        case "play": return "Açıyor  "+rest;
        case "set": return rest;
        case "late": return "Yanıt gecikiyor, internet yavaş olabilir…";
        case "make": return rest=="0"?"Hazırlıyor…":rest=="-1"?"Deneyip düzeltiyor…":"Yazıyor  "+rest+" satır";
        case "Tetris": return "Tetris oynuyor  "+rest+" satır";
        case "sudoku": return "Sudoku çözüyor  "+rest;
        case "chess": return "Satranç oynuyor  "+rest;
        case "read": return "Okuyor  "+rest;
        case "paint": return "Çiziyor…";
        case "music": return "Notaları yazıyor…";
        case "desk": return rest.StartsWith("save")?"Düzeni kaydediyor…":rest.StartsWith("open")?"Düzeni kuruyor…":"Düzenlere bakıyor…";
        case "paper": return rest==""?"Belgeyi hazırlıyor…":"Yazıyor  "+rest;
        case "captions": return rest=="off"?"Altyazıyı kapatıyor":"Altyazıyı açıyor";
        case "find": return "Araştırıyor  "+rest;
        case "open": return "Açıyor  "+rest.Trim('"');
        case "hold": case "release": return "Basılı tutuyor…";
        default: return line;
        }
    }
    /// What the microphone has understood so far, where the status is.
    void Heard(string words)=>Show(Running?"WorkTitle":"Hint",words);
    void Event(Map d){
        var text=d.S("text");
        if(d.S("need")!=""){started=true;Need(d.S("need"),d.S("event")=="setup"?text:"");return;}
        switch(d.S("event")){
        case "setup":
            started=true;
            var step=d.S("step");
            if(step=="installing")Notice("Claude Code kuruluyor… Birkaç dakika sürebilir.",Info,button:"İptal",act:Stop);
            else if(step=="signing-in")Notice("Tarayıcıda açılan sayfada Claude hesabınla giriş yap.",Info,button:"İptal",act:Stop);
            else if(step=="ready"){signedIn=true;Notice("Claude hazır.",Ok,retry:lastTask!="",ms:lastTask!=""?0:4000);}
            else Notice("İptal edildi.",Halt,ms:3000);
            break;
        case "account":
            started=true;
            var state=d.S("status");
            if(state.StartsWith("claude-")){
                if(state=="claude-ok"){signedIn=true;Notice("Claude oturumu doğrulandı.",Ok,ms:4000);}
                else Need(state.Substring(7));
                break;
            }
            Notice(state=="chatgpt"?"ChatGPT oturumu doğrulandı. Codex CLI hazır.":
                state=="api-key"?"API anahtarı oturumu kullanılamaz. Codex’te ChatGPT ile oturum aç.":
                state=="missing"?"Codex CLI bulunamadı. Kurulumu kontrol et.":
                "ChatGPT oturumu doğrulanamadı. Codex CLI oturumunu kontrol et.",state=="chatgpt"?Ok:Warn,ms:state=="chatgpt"?4000:0);
            break;
        case "listening":
            Listening(true);Heard("Dinleniyor…");break;
        case "deaf": // it goes on by itself when the microphone is back
            Heard("Mikrofon bağlı değil…");break;
        case "caption":
            overlay.Subtitles.Say(text);break;
        case "due": // a task whose time has come
            Log.Write("zamanı geldi: "+text);
            if(!due.Contains(text))due.Enqueue(text); // one that comes often does not pile up behind a long task
            Due();break;
        case "news": // of a chess game that goes on beside the tasks
            Say("assistant",text);overlay.Say(text,Pill());break;
        case "partial":
            Heard("“"+text+"”");break;
        case "decoding":
            Listening(false);break;
        case "transcript":
            started=true;
            if(!hands)Listening(false);
            Label("Hint").Text=hands?"Dinleniyor…":"Bilgisayarı kontrol et";
            Submit(((Running?"":Draft.Text)+" "+text).Trim(),spoken:true);break; // letting go of the key sends it
        case "unheard":
            started=true;hands=false;Listening(false);Refresh();
            if(text!="")Notice(text,Warn,ms:3500);
            if(op=="mic")Idle();
            break;
        case "idle":
            if((int)d.N("n")==serial)Idle(); // else another request is already on its way
            break;
        case "ready":
            started=true;Show("WorkTitle","Düşünüyor…");break;
        case "step":
            Show("WorkTitle",Doing(text));
            if(d.TryGetValue("at",out object at)&&at is Map spot)
                overlay.Aim(spot.N("x"),spot.N("y"),spot.S("click")=="True");
            break;
        case "look":Change(d);break;
        case "aside": // a board is being read from the screen: nothing of ours may lie on it
            overlay.Clear();overlay.Cursor.Leave(Dock());break;
        case "answer":
            answered=true;Say("assistant",text);overlay.Say(text,Pill());break;
        case "private": // for the user's eyes: neither the next request's talk nor the log has it
            answered=true;overlay.Say(text,Pill());break;
        case "draw":
            if(d.S("verb")=="answer"||d.S("verb")=="el_answer"){
                var words=((Map)d["args"]).S("text");
                answered=true;Say("assistant",words);overlay.Say(words,Pill());break;
            }
            overlay.Draw(d);break;
        case "end":
            started=true;overlay.Rest();
            string status=d.S("status");
            Log.Write("görev bitti: "+status+" "+text);
            if(status=="done"||status=="unverified"){
                if(!answered){Say("assistant",text!=""?text:"Tamamlandı.");overlay.Say(text!=""?text:"Tamamlandı.",Pill());}
                HideNotice();
            }
            else if(status=="stopped")Notice(text!=""?text:"Durduruldu.",Halt,ms:3000);
            else{
                string title=status=="asked"?"Yanıtını bekliyor":status=="max_turns"?"Adım sınırına ulaşıldı":
                    status=="timeout"?"Süre doldu":status=="stuck"?"İlerleyemedi":"Bir sorun oluştu";
                if(status=="asked"&&text!=""){Say("assistant",text);break;}
                Notice(text!=""?title+" — "+text:title,Warn,retry:true);
            }
            break;
        case "error":Fail(text);break;
        }
    }
}
