const $=id=>document.getElementById(id);
const session=localStorage.getItem('barber-ai-session')||crypto.randomUUID();
localStorage.setItem('barber-ai-session',session);
const money=n=>n.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
function bubble(text,kind='bot'){const div=document.createElement('div');div.className='bubble '+kind;div.textContent=text;$('messages').append(div);$('messages').scrollTop=$('messages').scrollHeight;return div;}
async function api(path,options,retryTransport=false){
  const read=async()=>{
    const res=await fetch(path,options);
    return {res,body:await res.text()};
  };
  const request=read();
  const {res,body}=await (retryTransport?request.catch(()=>read()):request);
  const data=JSON.parse(body);
  if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Erro na requisição');
  return data;
}
function item(title,detail,tag){const el=document.createElement('div');el.className='item';const left=document.createElement('div');const strong=document.createElement('strong');strong.textContent=title;const small=document.createElement('small');small.textContent=detail;left.append(strong,small);const right=document.createElement('span');right.className='status';right.textContent=tag;el.append(left,right);return el;}
let services={};
async function refresh(){const {appointments}=await api('/api/appointments');const confirmed=appointments.filter(a=>a.status==='confirmed');$('confirmed').textContent=confirmed.length;$('revenue').textContent=money(confirmed.reduce((n,a)=>n+a.price,0));$('appointments').replaceChildren(...appointments.map(a=>item('#'+a.id+' · '+(services[a.service]?.name||a.service),a.start_at.slice(0,10)+' · '+a.start_at.slice(11,16)+' · '+a.professional,a.status==='confirmed'?'Confirmado':'Cancelado')));if(!appointments.length)$('appointments').textContent='Nenhum agendamento ainda.';}
let busy=false;
async function send(message){if(busy||!message.trim())return;busy=true;$('send').disabled=true;bubble(message,'user');$('message').value='';const pending=bubble('Respondendo…');try{const data=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:session,request_id:crypto.randomUUID(),message})},true);pending.textContent=data.reply;await refresh().catch(()=>{ $('appointments').textContent='Não foi possível atualizar a agenda.'; });}catch(e){pending.textContent=e.message;}finally{busy=false;$('send').disabled=false;$('message').focus();$('messages').scrollTop=$('messages').scrollHeight;}}
$('form').addEventListener('submit',e=>{e.preventDefault();send($('message').value);});document.querySelectorAll('[data-message]').forEach(b=>b.addEventListener('click',()=>send(b.dataset.message)));
(async()=>{bubble('Olá! Sou o assistente da Barbearia Demo. Posso informar preços e agendar seu atendimento. Como posso ajudar?');try{const data=await api('/api/business');services=data.business.services;$('mode').textContent={demo:'Demo · sem IA',ollama:'IA · Ollama local',openai:'IA · OpenAI'}[data.mode];$('services').replaceChildren(...Object.values(services).map(s=>item(s.name,s.minutes+' min',money(s.price))));await refresh();}catch(e){$('mode').textContent='Offline';bubble(e.message);}})();
