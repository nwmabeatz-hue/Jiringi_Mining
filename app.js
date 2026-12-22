const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const initData = tg?.initData || '';
const headers = {'X-Telegram-Init-Data': initData, 'Content-Type':'application/json'};
const $ = id => document.getElementById(id);
let state = null, tick = null;
function fmt(s){s=Math.max(0,Math.floor(s));const h=String(Math.floor(s/3600)).padStart(2,'0');const m=String(Math.floor(s%3600/60)).padStart(2,'0');const sec=String(s%60).padStart(2,'0');return `${h}:${m}:${sec}`}
function render(s){state=s;$('balance').textContent=Number(s.balance).toLocaleString('en-US',{maximumFractionDigits:2});$('total').textContent=Number(s.total_mined).toLocaleString('en-US',{maximumFractionDigits:2});$('rate').textContent=s.rate_per_hour;$('level').textContent=s.level;$('upgradeLevel').textContent=s.level;
 const btn=$('mainBtn'); if(s.session_active){$('status').textContent='استخراج در حال انجام';$('timer').textContent=fmt(s.remaining_seconds);$('hint').textContent=`تا این لحظه ${s.pending.toFixed(2)} امتیاز استخراج شده.`;btn.textContent='⛏️ استخراج فعال است';btn.disabled=true;}
 else if(s.can_collect){$('status').textContent='استخراج کامل شد';$('timer').textContent='00:00:00';$('hint').textContent=`${s.pending.toFixed(2)} امتیاز آماده دریافت است.`;btn.textContent='دریافت امتیاز و شروع دور بعد';btn.disabled=false;}
 else{$('status').textContent='آماده شروع';$('timer').textContent='24:00:00';$('hint').textContent='برای شروع، استخراج را فعال کن.';btn.textContent='شروع استخراج ۲۴ ساعته';btn.disabled=false;}
 const elapsed=s.session_started?86400-s.remaining_seconds:0;$('progress').style.width=(s.session_started?Math.min(100,elapsed/86400*100):0)+'%';}
async function request(path,method='GET'){const r=await fetch(path,{method,headers});const data=await r.json();if(!r.ok)throw new Error(data.detail||'خطا در ارتباط');return data}
async function refresh(){try{render(await request('/api/state'));}catch(e){$('status').textContent='خطا در ورود';$('hint').textContent=e.message;$('mainBtn').disabled=true;}}
$('mainBtn').addEventListener('click',async()=>{try{if(state?.can_collect)render(await request('/api/collect','POST'));else render(await request('/api/start','POST'));}catch(e){$('hint').textContent=e.message;}});
refresh();tick=setInterval(refresh,15000);
