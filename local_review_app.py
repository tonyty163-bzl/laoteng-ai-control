#!/usr/bin/env python3
"""Local-only MEM-001 review demo. Synthetic data; deterministic keyword extraction."""
import json, os, sqlite3
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get("MEMBER_REVIEW_DB",ROOT/"member_review_demo.sqlite3"))
HOST=os.environ.get("MEMBER_REVIEW_HOST","127.0.0.1")
PORT=int(os.environ.get("MEMBER_REVIEW_PORT","3000"))

PAGE=r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>老Teng会员需求审核测试</title>
<style>
body{margin:0;background:#f3f5f7;color:#202a34;font:15px system-ui,"Microsoft YaHei",sans-serif}.head{background:#192b3b;color:white;padding:22px max(20px,calc((100% - 1000px)/2))}.wrap{max-width:1000px;margin:22px auto;padding:0 16px}.warn,.panel{background:white;border:1px solid #dfe5ea;border-radius:12px;padding:18px;margin:14px 0}.warn{background:#fff6df;border-color:#f0d58c}textarea,input{font:inherit;border:1px solid #cbd4dc;border-radius:8px;padding:10px;width:100%;box-sizing:border-box}textarea{height:125px}label{display:block;margin:12px 0 6px;font-weight:600}.consent{display:flex;gap:8px;font-weight:400}.consent input{width:auto}button{border:0;border-radius:8px;padding:10px 13px;margin:7px 5px 0 0;background:#1f5b88;color:white;cursor:pointer}button.alt{background:#e8edf2;color:#263747}button.red{background:#a53b3b}.card{border:1px solid #e1e6eb;border-radius:9px;padding:13px;margin:10px 0}.muted{color:#667684;font-size:13px}.tag{background:#edf2f6;border-radius:20px;padding:3px 8px;font-size:12px}.empty{color:#778592;padding:14px;text-align:center}.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:700px){.cols{grid-template-columns:1fr}}
</style><body><header class="head"><b>老Teng智能体总控</b>　会员需求采集 · 本地审核测试<br><small>MEM-001-TEST / 仅本机 / 合成数据</small></header><main class="wrap">
<div class="warn"><b>安全提醒：</b>本版只使用模拟数据和关键词规则，不调用真实大模型、不做医学诊断。请勿输入真实会员姓名、联系方式或健康隐私。</div>
<div class="cols"><section class="panel"><h3>① 会员口述采集</h3><label>测试会员编号</label><input id="member" value="DEMO-001"><label>会员自然表达</label><textarea id="utterance" placeholder="例如：最近工作久坐，腰背有点僵硬，睡眠不规律。我想先调整身体状态，再建立每周三次训练习惯。"></textarea><label class="consent"><input id="consent" type="checkbox"> 我确认这是模拟数据，并同意本地程序处理。</label><button onclick="submitIntake()">生成需求草稿</button><p class="muted" id="msg">会员确认前，所有内容均为草稿。</p></section>
<section class="panel"><h3>② 审核要点</h3><ol><li>身体、生活、训练诉求分类是否准确</li><li>每条需求是否保留原话证据</li><li>澄清问题是否合理</li><li>未经确认是否保持草稿状态</li><li>确认、拒绝、撤回是否留痕</li></ol><button class="alt" onclick="loadData()">刷新记录</button><button class="red" onclick="revoke()">撤回本测试会员授权</button><p class="muted" id="consentState">授权状态：未授权</p></section></div>
<section class="panel"><h3>③ 需求草稿审核台</h3><div id="drafts" class="empty">暂无记录</div></section>
<section class="panel"><h3>④ 已确认需求与周期回顾</h3><div id="needs" class="empty">暂无正式需求</div></section>
<section class="panel"><h3>⑤ 审计记录</h3><div id="audit" class="empty">暂无记录</div></section></main>
<script>
const esc=function(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})};
async function api(p,b){let r=await fetch(p,{method:b?"POST":"GET",headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):undefined});let d=await r.json();if(!r.ok)throw Error(d.error||"请求失败");return d}
async function submitIntake(){try{let t=document.getElementById("utterance").value.trim(),m=document.getElementById("member").value.trim();if(!document.getElementById("consent").checked)throw Error("请先勾选模拟数据授权");if(!t)throw Error("请输入口述内容");let d=await api("/api/intake",{member_id:m,raw_text:t,consent:true});document.getElementById("msg").textContent="已生成 "+d.draft_count+" 条草稿。注意：这是规则抽取，不是真实AI语义理解。";document.getElementById("consent").checked=false;await loadData()}catch(e){document.getElementById("msg").textContent=e.message}}
async function action(id,i,a){try{await api("/api/action",{record_id:id,index:i,action:a});await loadData()}catch(e){alert(e.message)}}
async function cycle(id){try{await api("/api/cycle",{need_id:id});await loadData()}catch(e){alert(e.message)}}
async function review(id){let v=prompt("填写本次周期回顾（模拟数据）：");if(v===null)return;try{await api("/api/review",{cycle_id:id,observation:v});await loadData()}catch(e){alert(e.message)}}
async function revoke(){try{await api("/api/revoke",{member_id:document.getElementById("member").value.trim()});await loadData();alert("已撤回授权")}catch(e){alert(e.message)}}
async function loadData(){try{let d=await api("/api/data");document.getElementById("consentState").textContent="授权状态："+(d.consent_active?"有效":"未授权/已撤回");
let box=document.getElementById("drafts");box.innerHTML=d.records.length?d.records.map(function(r){return '<div class="card"><b>'+esc(r.member_id)+' · 口述记录</b> <span class="tag">'+esc(r.created_at)+'</span><p>'+esc(r.raw_text)+'</p>'+r.drafts.map(function(x,i){return '<div class="card"><b>'+esc(x.category_label)+'：'+esc(x.summary)+'</b> <span class="tag">'+esc(x.status)+'</span><p class="muted">原话证据：'+esc(x.evidence)+'</p><p>待澄清：'+esc(x.question)+'</p>'+(x.status==="draft"?'<button data-id="'+r.id+'" data-i="'+i+'" data-action="confirm" onclick="action(this.dataset.id,Number(this.dataset.i),this.dataset.action)">会员确认</button><button class="red" data-id="'+r.id+'" data-i="'+i+'" data-action="reject" onclick="action(this.dataset.id,Number(this.dataset.i),this.dataset.action)">拒绝</button>':'')+'</div>'}).join("")+'</div>'}).join(""):'<div class="empty">暂无记录。请先提交一段模拟口述。</div>';
document.getElementById("needs").innerHTML=d.needs.length?d.needs.map(function(n){return '<div class="card"><b>'+esc(n.category_label)+'：'+esc(n.summary)+'</b><p class="muted">需求 '+esc(n.id)+' · '+esc(n.status)+'</p><p>期望结果：待会员补充</p>'+(n.cycle?'<p>周期 '+esc(n.cycle.starts_on)+' 至 '+esc(n.cycle.ends_on)+' · 下次回顾 '+esc(n.cycle.next_review_on)+' · 已回顾 '+n.cycle.review_count+' 次</p><button class="alt" onclick="review(\\''+n.cycle.id+'\\')">记录周期回顾</button>':'<button onclick="cycle(\\''+n.id+'\\')">创建30天周期</button>')+'</div>'}).join(""):'<div class="empty">会员确认后，正式需求显示在这里。</div>';
document.getElementById("audit").innerHTML=d.audit.length?d.audit.map(function(a){return '<p class="muted">'+esc(a.created_at)+'　<b>'+esc(a.action)+'</b>　'+esc(a.detail)+'</p>'}).join(""):'<div class="empty">暂无操作记录</div>';
}catch(e){console.error(e)}}loadData();
</script></body></html>'''

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS consents(member TEXT PRIMARY KEY,active INTEGER,updated TEXT);
        CREATE TABLE IF NOT EXISTS intakes(id TEXT PRIMARY KEY,member TEXT,raw TEXT,created TEXT,drafts TEXT);
        CREATE TABLE IF NOT EXISTS needs(id TEXT PRIMARY KEY,member TEXT,category TEXT,summary TEXT,evidence TEXT,status TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS cycles(id TEXT PRIMARY KEY,need TEXT,starts TEXT,ends TEXT,next TEXT,reviews INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,created TEXT,action TEXT,detail TEXT);""")
def log(action,detail):
    with db() as c:c.execute("INSERT INTO audit(created,action,detail) VALUES(?,?,?)",(datetime.now().astimezone().isoformat(timespec="seconds"),action,detail))
def classify(t):
    rules=[("body","身体",("腰","背","肩","身体","疼","僵硬","体力"),"身体状态与舒适度"),("lifestyle","生活",("睡眠","作息","工作","压力","久坐","饮食"),"生活状态调整"),("training","训练",("训练","锻炼","健身","运动","跑步"),"建立或调整训练习惯")]
    out=[]
    for cat,label,words,summary in rules:
        if any(w in t for w in words):out.append({"category":cat,"category_label":label,"summary":summary,"evidence":t,"question":"希望优先改善的具体结果是什么？","status":"draft"})
    return out or [{"category":"general","category_label":"综合","summary":"需要进一步理解的会员诉求","evidence":t,"question":"这件事对你最重要的改变是什么？","status":"draft"}]
class H(BaseHTTPRequestHandler):
    def sendj(self,x,status=200):
        b=json.dumps(x,ensure_ascii=False).encode();self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def readj(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
    def do_GET(self):
        if urlparse(self.path).path=="/":
            b=PAGE.encode();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
        if self.path=="/api/data":
            with db() as c:
                rs=[{"id":r["id"],"member_id":r["member"],"raw_text":r["raw"],"created_at":r["created"],"drafts":json.loads(r["drafts"])} for r in c.execute("SELECT * FROM intakes ORDER BY created DESC")]
                ns=[]
                for n in c.execute("SELECT * FROM needs ORDER BY created DESC").fetchall():
                    y=c.execute("SELECT * FROM cycles WHERE need=?",(n["id"],)).fetchone()
                    ns.append({"id":n["id"],"category_label":{"body":"身体","lifestyle":"生活","training":"训练","general":"综合"}.get(n["category"],n["category"]),"summary":n["summary"],"status":n["status"],"cycle":({"id":y["id"],"starts_on":y["starts"],"ends_on":y["ends"],"next_review_on":y["next"],"review_count":y["reviews"]} if y else None)})
                a=[dict(x) for x in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 60")]
                co=c.execute("SELECT active FROM consents ORDER BY updated DESC LIMIT 1").fetchone()
            self.sendj({"records":rs,"needs":ns,"audit":a,"consent_active":bool(co and co["active"])});return
        self.sendj({"error":"not found"},404)
    def do_POST(self):
        try:d=self.readj()
        except Exception:self.sendj({"error":"invalid JSON"},400);return
        p=urlparse(self.path).path;now=datetime.now().astimezone().isoformat(timespec="seconds")
        if p=="/api/intake":
            m=(d.get("member_id") or "").strip();t=(d.get("raw_text") or "").strip()
            if not m or not t:self.sendj({"error":"会员编号和口述内容不能为空"},400);return
            if d.get("consent") is not True:self.sendj({"error":"缺少模拟采集处理授权"},403);return
            import secrets
            rid=secrets.token_hex(12); drafts=classify(t)
            with db() as c:c.execute("INSERT OR REPLACE INTO consents VALUES(?,?,?)",(m,1,now));c.execute("INSERT INTO intakes VALUES(?,?,?,?,?)",(rid,m,t,now,json.dumps(drafts,ensure_ascii=False)))
            log("intake.created",m+" 提交模拟口述并授权；生成 "+str(len(drafts))+" 条草稿");self.sendj({"draft_count":len(drafts)});return
        if p=="/api/action":
            rid=d.get("record_id");i=d.get("index");act=d.get("action")
            if act not in ("confirm","reject"):self.sendj({"error":"无效审核动作"},400);return
            with db() as c:
                r=c.execute("SELECT * FROM intakes WHERE id=?",(rid,)).fetchone()
                if not r:self.sendj({"error":"记录不存在"},404);return
                arr=json.loads(r["drafts"])
                if not isinstance(i,int) or i<0 or i>=len(arr) or arr[i]["status"]!="draft":self.sendj({"error":"草稿不存在或已审核"},409);return
                if act=="confirm":
                    consent=c.execute("SELECT active FROM consents WHERE member=?",(r["member"],)).fetchone()
                    if not consent or not consent["active"]:self.sendj({"error":"授权已撤回或不存在，不能确认并创建正式需求"},403);return
                arr[i]["status"]="confirmed" if act=="confirm" else "rejected";c.execute("UPDATE intakes SET drafts=? WHERE id=?",(json.dumps(arr,ensure_ascii=False),rid))
                if act=="confirm":
                    import secrets
                    x=arr[i];c.execute("INSERT INTO needs VALUES(?,?,?,?,?,?,?)",(secrets.token_hex(12),r["member"],x["category"],x["summary"],x["evidence"],"active",now))
            log("need."+act,"会员对需求草稿执行"+("确认" if act=="confirm" else "拒绝"));self.sendj({"ok":True});return
        if p=="/api/revoke":
            m=(d.get("member_id") or "").strip()
            with db() as c:c.execute("INSERT OR REPLACE INTO consents VALUES(?,?,?)",(m,0,now))
            log("consent.revoked",m+" 撤回本地测试授权");self.sendj({"ok":True});return
        if p=="/api/cycle":
            nid=d.get("need_id");start=date.today();end=start+timedelta(days=30)
            import secrets
            with db() as c:
                if not c.execute("SELECT 1 FROM needs WHERE id=?",(nid,)).fetchone():self.sendj({"error":"正式需求不存在"},404);return
                if c.execute("SELECT 1 FROM cycles WHERE need=?",(nid,)).fetchone():self.sendj({"error":"周期已存在"},409);return
                c.execute("INSERT INTO cycles(id,need,starts,ends,next) VALUES(?,?,?,?,?)",(secrets.token_hex(12),nid,start.isoformat(),end.isoformat(),(start+timedelta(days=7)).isoformat()))
            log("cycle.created","创建30天需求周期");self.sendj({"ok":True});return
        if p=="/api/review":
            cid=d.get("cycle_id");obs=(d.get("observation") or "").strip()
            if not obs:self.sendj({"error":"回顾内容不能为空"},400);return
            with db() as c:
                y=c.execute("SELECT * FROM cycles WHERE id=?",(cid,)).fetchone()
                if not y:self.sendj({"error":"周期不存在"},404);return
                nxt=min(date.fromisoformat(y["next"])+timedelta(days=7),date.fromisoformat(y["ends"]))
                c.execute("UPDATE cycles SET reviews=?,next=? WHERE id=?",(y["reviews"]+1,nxt.isoformat(),cid))
            log("cycle.reviewed","周期回顾："+obs[:120]);self.sendj({"ok":True});return
        self.sendj({"error":"not found"},404)
    def log_message(self,fmt,*args):print(fmt%args)
if __name__=="__main__":
    init();print("本地审核测试环境：http://"+HOST+":"+str(PORT));print("仅监听本机。Ctrl+C 停止。")
    ThreadingHTTPServer((HOST,PORT),H).serve_forever()
