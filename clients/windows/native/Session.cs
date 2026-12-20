using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows;
using System.Windows.Threading;
using Map=System.Collections.Generic.Dictionary<string,object>;

partial class Desktop {
    void Fail(string why){
        failed=true;Status("Hata","#E3365A");Log(why);overlay.Clear();
        if(op=="account")Label("Account").Text=why;
        else Show("Home");
    }
    void Review(){
        if(child!=null||view!="Home")return;
        selected=Combo("Target").SelectedItem as Target;
        if(string.IsNullOrWhiteSpace(Field("Task").Text)){Fail("Önce bir görev yaz.");return;}
        if(selected==null||!selected.Valid()||mode>=2&&selected.H==IntPtr.Zero){
            Fail("Pencereleri yenile ve açık bir hedef seç.");return;
        }
        int index=Combo("Model").SelectedIndex;
        model=index==0?"":index==2?"demo":Field("ModelName").Text.Trim();
        if(index==1&&(!System.Text.RegularExpressions.Regex.IsMatch(model,@"^[a-zA-Z0-9._-]{1,80}$")||model=="demo")){
            Fail("Codex modelinin tam adını gir.");return;
        }
        if(mode>=2&&model=="demo"){Fail("Örnek gösterim yalnız Dry-run ve Guide ile çalışır.");return;}
        overlay.Clear();Save();question=null;Status("İzin bekliyor","#F2A600");
        Label("AskTitle").Text="Bu görev için paylaşım";
        Label("Disclosure").Text=(model=="demo"?"Yerel örnek. Görüntü ağ üzerinden gönderilmez. Görevin yerine sabit örnek gösterilir.":
            "Görev metni ve görüntüler OpenAI’ye gider. Codex plan sınırların geçerli. Hassas bilgileri kapat.")+
            "\n\n"+Btn(choices[mode]).Content+"  •  "+selected.Title;
        Field("Review").Text=Field("Task").Text;
        Label("Warning").Text=mode>=2?"Gerçek girdi üretir. Her işlem ayrıca sorulur. İki kez Esc durdurur. Devam etmek için live yaz.":descriptions[mode];
        Field("Live").Clear();Visible("Live",mode>=2);
        Btn("Allow").IsEnabled=mode<2;Btn("Allow").Content="Bir kez izin ver";
        Show("Consent"); Btn("Deny").Focus();
    }
    void Deny(){
        if(question!=null){Write(new{op="decision",id=question,allow=false});question=null;Stop();}
        if(child==null)Status("İptal edildi","#5A606C");
        Show("Home");
    }
    void Approve(){
        if(view!="Consent"||!Btn("Allow").IsEnabled)return;
        Btn("Allow").IsEnabled=false;
        panel.Hide();view="Home";
        bool valid=selected.Valid();
        if(mode==3&&valid){
            if(GetForegroundWindow()!=selected.H)SetForegroundWindow(selected.H);
            valid=GetForegroundWindow()==selected.H;
        }
        if(!valid){Stop();Fail("Hedef doğrulanamadı. Pencereyi yenile.");return;}
        if(question!=null){
            string id=question;question=null;
            Status("Çalışıyor","#FF6233");
            Write(new{op="decision",id,allow=true});return;
        }
        if(mode>=2&&Field("Live").Text!="live"){Fail("Onay eksik.");return;}
        reply="";
        Log(modes[mode]+"   •   "+Field("Task").Text,true);
        Start("run",new{op="run",text=Field("Task").Text.Trim(),mode=modes[mode],model,
            share=true,live=Field("Live").Text,hwnd=selected.H.ToInt64(),pid=selected.Pid,ui=self});
    }
    void Write(object request){
        try{
            if(child==null||child.HasExited)return;
            byte[] bytes=Encoding.UTF8.GetBytes(json.Serialize(request)+"\n");
            child.StandardInput.BaseStream.Write(bytes,0,bytes.Length);
            child.StandardInput.BaseStream.Flush();
        }catch(IOException){StopPipe();}
    }
    void StopPipe(){
        try{child?.StandardInput.Close();}catch(Exception){}
    }
    void Stop(){
        overlay.Clear();
        if(child==null)return;
        question=null;Status("Duruyor","#C48000");Write(new{op="stop"});StopPipe();
        var pending=child;
        Data.Later(8000,()=>{
            if(child==pending&&!pending.HasExited){
                try{pending.Kill();}catch(InvalidOperationException){}
            }
        });
    }
    void Busy(bool value){
        Btn("Settings").IsEnabled=!value;
        Btn("Check").IsEnabled=Btn("Save").IsEnabled=Btn("Setup").IsEnabled=!value;
        Visible("Stop",value);Visible("Clear",!value);
        Visible("Compose",!value||op=="mic");
        Btn("Send").IsEnabled=!value;
    }
    void Start(string operation,object request){
        if(child!=null)return;
        op=operation;failed=false;started=false;
        var dir=engine;
        var info=new ProcessStartInfo(Path.Combine(dir,"python.exe"),"-I -B -u bridge.py"){
            WorkingDirectory=dir, UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true, RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=Encoding.UTF8
        };
        foreach(string k in info.EnvironmentVariables.Keys.Cast<string>().ToArray())
            if(k.EndsWith("_API_KEY",StringComparison.OrdinalIgnoreCase)||
               k.StartsWith("FREEFALL_",StringComparison.OrdinalIgnoreCase)&&k!="FREEFALL_CODEX_BIN")
                info.EnvironmentVariables.Remove(k);
        var p=new Process{StartInfo=info};
        child=p;Busy(true);Status("Hazırlanıyor","#FF6233");
        if(op=="account")Label("Account").Text="Oturum ve dosya izinleri denetleniyor…";
        try{
            p.OutputDataReceived+=(s,e)=>{
                if(e.Data==null)return;
                panel.Dispatcher.BeginInvoke(new Action(()=>{
                    if(child!=p)return;
                    try{Event(json.Deserialize<Map>(e.Data));}
                    catch(Exception ex){Stop();Fail("Motor yanıtı okunamadı. "+ex.Message);}
                }));
            };
            p.ErrorDataReceived+=(s,e)=>{}; // never persist model or diagnostic output
            p.Start();p.BeginOutputReadLine();p.BeginErrorReadLine();Write(request);
            timeout=Data.Later(op=="run"?155000:45000,()=>{
                if(child==p){Stop();Fail("Zaman sınırı doldu.");}
            });
            System.Threading.Tasks.Task.Run(()=>{
                p.WaitForExit();
                panel.Dispatcher.BeginInvoke(new Action(()=>Finish(p)),DispatcherPriority.Background);
            });
        }catch(Exception ex){StopPipe();child=null;Busy(false);Fail(ex.Message);p.Dispose();}
    }
    void Finish(Process p){
        if(child!=p)return;
        timeout?.Stop();timer?.Stop();micHeld=false;
        child=null;question=null;Busy(false);
        if(!quitting&&!overlay.IsVisible)overlay.Rest(Enabled("Follow"));
        if(!started&&!failed&&!quitting)Fail("Motor yanıt vermeden kapandı. Kurulum dosyalarını kontrol et.");
        p.Dispose();
        if(quitting){Shutdown();return;}
        if(view=="Consent"||op=="mic")Show("Home");
        op=null;
    }
    void Event(Map d){
        var text=d.S("text");
        switch(d.S("event")){
        case "account":
            started=true;
            var state=d.S("status");
            Label("Account").Text=state=="chatgpt"?"ChatGPT oturumu doğrulandı. Codex CLI hazır.":
                state=="api-key"?"API anahtarı oturumu kullanılamaz. Codex’te ChatGPT ile oturum aç.":
                state=="missing"?"Güvenilir Codex CLI bulunamadı. Kurulumu ve Windows izinlerini kontrol et.":
                "ChatGPT oturumu doğrulanamadı. Codex CLI oturumunu kontrol et.";
            Status(state=="chatgpt"?"Bağlı":"Bağlı değil",state=="chatgpt"?"#1FA971":"#BF2144");break;
        case "listening":
            Status("Dinleniyor","#FF6233");overlay.Message("Dinleniyor…","listen");break;
        case "decoding":
            Status("Çözümleniyor","#FF6233");overlay.Message("Metne dönüştürülüyor…");break;
        case "transcript":
            started=true;overlay.Clear();
            if(string.IsNullOrWhiteSpace(text)){Fail("Konuşma anlaşılamadı. Tekrar dene.");return;}
            Field("Task").Text=(Field("Task").Text+" "+text).Trim();
            Field("Task").CaretIndex=Field("Task").Text.Length;Status("Metin hazır");break;
        case "ready":
            Status("Düşünüyor","#FF6233");
            overlay.Message("Düşünüyor   •   Esc × 2");Log("Görüntü alındı   "+d.S("width")+" × "+d.S("height"));break;
        case "step":
            Status("Çalışıyor","#FF6233");Log((mode==0?"Önizleme   ":"İşlem   ")+text);break;
        case "answer":reply=text;Log(text);overlay.Message(text);break;
        case "draw":
            if(d.S("verb")=="answer"){reply=((Map)d["args"]).S("text");Log(reply);}
            overlay.Draw(d);break;
        case "confirm":
            question=d.S("id");Status("Onay bekliyor","#F2A600");
            overlay.Clear();
            Label("AskTitle").Text="Bu işleme izin verilsin mi?";
            Label("Disclosure").Text=selected.Title+"\n"+d.S("reason");
            Field("Review").Text=text;Visible("Live",false);
            Label("Warning").Text="Yalnızca bu komut için geçerli. 60 saniye içinde onaylamazsan görev durur.";
            Btn("Allow").Content="İşlemi onayla";Btn("Allow").IsEnabled=true;
            Show("Consent");Btn("Deny").Focus();break;
        case "end":
            started=true;question=null;
            string status=d.S("status");
            bool ok=status=="done";
            string title=ok?(mode==0?"Önizleme bitti":"Tamamlandı"):status=="stopped"?"Durduruldu":
                status=="reported"?"Sonucu kontrol et":status=="asked"?"Yanıt bekliyor":status=="max_turns"?"Tur sınırı":status=="unverified"?"Doğrulanamadı":"Hata";
            Status(title,ok?"#1FA971":"#BC5322");Log(title+"   "+text);
            if(ok)overlay.Message(reply!=""?reply:text,"done",12000);
            else if(status=="reported"){overlay.Message("Modelin bildirimi • "+text+"\nSonucu kontrol et.","pause",10000);Show("Home");}
            else {overlay.Clear();Show("Home");}
            if(!panel.IsVisible)Data.Later(12500,()=>{if(child==null&&view=="Home"&&!panel.IsVisible){panel.ShowActivated=false;panel.Show();panel.ShowActivated=true;}});
            break;
        case "error":Fail(text);break;
        }
    }
}
