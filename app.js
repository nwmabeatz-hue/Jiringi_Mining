const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
let token = "", state = null, tonUI = null, currentInvoice = null;
const $ = id => document.getElementById(id);
function toast(s){const el=$("toast");el.textContent=s;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),3000)}
async function api(path, method="GET", body=null){
  const r=await fetch(path,{method,headers:{"Content-Type":"application/json",...(token?{"Authorization":"Bearer "+token}:{})},body:body?JSON.stringify(body):null});
  const data=await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(data.detail||data.message||"خطا در ارتباط با سرور");
  return data;
}
function fmt(n){return Number(n||0).toLocaleString("en-US",{maximumFractionDigits:4})}
function render(){
 if(!state)return;
 $("playerName").textContent=state.first_name||"ماینر";
 $("balance").textContent=fmt(state.balance);
 $("levelTag").textContent="LEVEL "+state.level;
 $("rate").textContent=state.rate;
 $("walletStatus").textContent=state.wallet?state.wallet.slice(0,8)+"…"+state.wallet.slice(-6):"هنوز ثبت نشده";
 $("withdrawTag").textContent=state.withdraw_unlocked?"فعال":"قفل";
 $("withdrawInfo").textContent=state.withdraw_unlocked?"برداشت برای سطح ۲ به بالا فعال است. حداقل برداشت ۵۰۰۰ امتیاز است.":"برای فعال شدن برداشت، ابتدا به سطح ۲ ارتقا بده.";
 $("withdrawBtn").disabled=!state.withdraw_unlocked;
 $("levels").innerHTML="";
 for(let lv=2;lv<=6;lv++){
  const x=state.levels[lv], div=document.createElement("div");
  div.className="level-card"+(lv===state.level?" current":"");
  const label=lv===state.level?"سطح فعلی":lv<state.level?"تکمیل شده":lv===state.level+1?"قابل ارتقا":"ابتدا سطح قبلی";
  const btn=document.createElement("button");btn.className="outline-btn";btn.textContent=lv<=state.level?"تکمیل شده":`ارتقا با ${x.price} TON`;
  btn.disabled=lv!==state.level+1;btn.onclick=()=>upgrade(lv);
  div.innerHTML=`<h3>سطح ${lv}</h3><p>استخراج: ${fmt(x.rate)} امتیاز در ۲۴ ساعت</p><p>${label}</p>`;
  div.appendChild(btn);$("levels").appendChild(div);
 }
 $("mineBtn").disabled=state.mining_active;
 $("mineBtn").textContent=state.mining_active?"استخراج فعال است":"شروع استخراج";
 $("timerCaption").textContent=state.mining_active?"در حال استخراج":"آماده شروع";
 $("mineHint").textContent=state.mining_active?"استخراج حتی با بستن بازی ادامه دارد.":"با شروع، استخراج تا ۲۴ ساعت ادامه دارد.";
 updateTimer();
}
function updateTimer(){
 if(!state)return;
 const sec=state.mining_active?Math.max(0,Math.floor((state.mining_ends*1000-Date.now())/1000)):86400;
 const h=String(Math.floor(sec/3600)).padStart(2,"0"),m=String(Math.floor(sec%3600/60)).padStart(2,"0"),s=String(sec%60).padStart(2,"0");
 $("timer").textContent=`${h}:${m}:${s}`;
 if(state.mining_active&&sec===0) refresh();
}
async function refresh(){try{state=await api("/api/state");render()}catch(e){toast(e.message)}}
async function login(){
 const initData=tg?.initData;
 if(!initData){$("mineHint").textContent="این بازی را از دکمه داخل ربات تلگرام باز کن.";throw new Error("ورود فقط از داخل تلگرام امکان‌پذیر است.")}
 const data=await api("/api/auth","POST",{initData});token=data.token;state=data.state;render();
}
$("mineBtn").onclick=async()=>{try{state=await api("/api/mine/start","POST",{});render();toast("استخراج ۲۴ ساعته شروع شد.")}catch(e){toast(e.message)}};
async function connectWallet(){
 if(!tonUI)throw new Error("اتصال کیف پول در دسترس نیست.");
 await tonUI.openModal();
}
async function upgrade(level){
 try{
  if(!tonUI)throw new Error("ابتدا کیف پول TON را متصل کن.");
  const inv=await api("/api/upgrade/create","POST",{level});currentInvoice=inv;
  $("paymentStatus").textContent=`در انتظار پرداخت ${inv.price_ton} TON…`;
  const result=await tonUI.sendTransaction({validUntil:inv.valid_until, messages:[{address:inv.to,amount:inv.amount,payload:await commentPayload(inv.comment)}]});
  $("paymentStatus").textContent="پرداخت ارسال شد؛ در حال بررسی تراکنش روی شبکه TON…";
  for(let i=0;i<18;i++){
   await new Promise(r=>setTimeout(r,5000));
   try{state=await api("/api/upgrade/verify","POST",{invoice_id:inv.invoice_id});render();$("paymentStatus").textContent="پرداخت تأیید شد و سطح ارتقا یافت.";toast("ارتقا با موفقیت انجام شد.");return;}
   catch(e){if(!String(e.message).includes("تراکنش هنوز"))throw e;}
  }
  $("paymentStatus").textContent="تراکنش هنوز تأیید نشده؛ بعداً روی «بررسی پرداخت» تلاش کن.";
  const check=document.createElement("button");check.className="outline-btn";check.textContent="بررسی پرداخت";check.onclick=async()=>{try{state=await api("/api/upgrade/verify","POST",{invoice_id:inv.invoice_id});render();toast("پرداخت تأیید شد.");check.remove()}catch(e){toast(e.message)}};
  $("paymentStatus").appendChild(check);
 }catch(e){$("paymentStatus").textContent=e.message;toast(e.message)}
}
async function commentPayload(comment){
 const { beginCell } = await import("https://esm.sh/@ton/core@0.59.0");
 return beginCell().storeUint(0,32).storeStringTail(comment).endCell().toBoc().toString("base64");
}
$("connectBtn").onclick=()=>connectWallet().catch(e=>toast(e.message));
$("withdrawBtn").onclick=async()=>{try{
 const amount=Number($("withdrawAmount").value);
 if(!state.wallet)throw new Error("ابتدا کیف پول را متصل کن.");
 const res=await api("/api/withdraw","POST",{amount,wallet:state.wallet});
 state=res.state;render();toast(res.message);
}catch(e){toast(e.message)}};
async function boot(){
 try{
  const tonModule = await import("https://esm.sh/@tonconnect/ui@2.0.9");
  if(tonModule?.TonConnectUI){
   tonUI=new tonModule.TonConnectUI({manifestUrl:location.origin+"/tonconnect-manifest.json",buttonRootId:"ton-connect"});
   tonUI.onStatusChange(async w=>{
    if(w?.account?.address){
     try{state=await api("/api/wallet","POST",{wallet:w.account.address});render();toast("کیف پول متصل شد.")}catch(e){toast(e.message)}
    }
   });
  }
  await login();
 }catch(e){$("mineHint").textContent=e.message;toast(e.message)}
}
setInterval(updateTimer,250);
setInterval(()=>{if(token)refresh()},30000);
boot();
