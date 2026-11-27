import {addDays, appointmentsByDay, businessToday, formatDay, weekDays} from './calendar.js';

const $=id=>document.getElementById(id);
const session=localStorage.getItem('barber-ai-session')||crypto.randomUUID();
localStorage.setItem('barber-ai-session',session);
const money=n=>n.toLocaleString('pt-BR',{style:'currency',currency:'BRL'});
function bubble(text,kind='bot',target=$('messages')){const div=document.createElement('div');div.className='bubble '+kind;div.textContent=text;target.append(div);if(target.id==='messages')target.scrollTop=target.scrollHeight;return div;}
async function api(path,options,retryTransport=false){
  const read=async()=>{
    const res=await fetch(path,options);
    return {res,body:await res.text()};
  };
  const request=read();
  const {res,body}=await (retryTransport?request.catch(()=>read()):request);
  if(res.status===204)return;
  const data=JSON.parse(body);
  if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Erro na requisição');
  return data;
}
function item(title,detail,tag){const el=document.createElement('div');el.className='item';const left=document.createElement('div');const strong=document.createElement('strong');strong.textContent=title;const small=document.createElement('small');small.textContent=detail;left.append(strong,small);const right=document.createElement('span');right.className='status';right.textContent=tag;el.append(left,right);return el;}
let services={};
let selectedDay=businessToday();
let appointmentsByDate=new Map();
let agendaStatus='loading';
let summaryWeek=null;
let summaryRequest=0;
const weekdays=['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'];

function renderWeek(){
  const days=weekDays(selectedDay);
  const today=businessToday();
  $('week-range').textContent=formatDay(days[0])+' a '+formatDay(days[6]);
  const buttons=days.map((day,index)=>{
    const button=document.createElement('button');
    const label=document.createElement('span');
    const number=document.createElement('strong');
    const count=document.createElement('span');
    const appointments=appointmentsByDate.get(day)??[];
    button.type='button';
    button.dataset.day=day;
    button.setAttribute('aria-pressed',String(day===selectedDay));
    if(day===today)button.setAttribute('aria-current','date');
    button.setAttribute('aria-label',formatDay(day,true)+
      (agendaStatus==='ready'?', '+appointments.length+' '+(appointments.length===1?'agendamento':'agendamentos'):''));
    label.textContent=weekdays[index];
    number.textContent=String(Number(day.slice(-2)));
    count.className='day-count';
    count.textContent=agendaStatus==='ready'&&appointments.length?String(appointments.length):'';
    button.append(label,number,count);
    button.addEventListener('click',()=>showDay(day));
    return button;
  });
  // Keep keyboard focus on the same day when rerendering the strip.
  const active=$('calendar-week').contains(document.activeElement)?document.activeElement.dataset.day:null;
  $('calendar-week').replaceChildren(...buttons);
  if(active)buttons.find(button=>button.dataset.day===active)?.focus();
}

function renderAppointments(){
  $('appointment-day').textContent=formatDay(selectedDay,true);
  const agenda=$('appointments');
  if(agendaStatus!=='ready'){
    agenda.textContent=agendaStatus==='error'?'Não foi possível atualizar a agenda.':'Carregando agenda…';
    return;
  }
  const appointments=appointmentsByDate.get(selectedDay)??[];
  agenda.replaceChildren(...appointments.map(a=>item(
    '#'+a.id+' · '+(Object.hasOwn(services,a.service)?services[a.service].name:a.service),
    a.start_at.slice(11,16)+' · '+a.professional,
    a.status==='confirmed'?'Confirmado':'Cancelado',
  )));
  if(!appointments.length)agenda.textContent='Nenhum agendamento neste dia.';
}

async function refreshSummary(weekStart){
  summaryWeek=weekStart;
  const request=++summaryRequest;
  const status=$('summary-status');
  $('confirmed').textContent='—';
  $('cancelled').textContent='—';
  $('revenue').textContent='—';
  status.textContent='Carregando resumo…';
  try{
    const summary=await api('/api/appointments/summary?'+new URLSearchParams({week_start:weekStart}));
    if(request!==summaryRequest)return;
    $('confirmed').textContent=summary.confirmed;
    $('cancelled').textContent=summary.cancelled;
    $('revenue').textContent=money(summary.scheduled_value);
    status.textContent='';
  }catch{
    if(request===summaryRequest)status.textContent='Não foi possível carregar o resumo da semana.';
  }
}

function showDay(day){
  selectedDay=day;
  renderWeek();
  renderAppointments();
  const monday=weekDays(day)[0];
  if(monday!==summaryWeek)refreshSummary(monday);
}

async function refresh(){
  const summary=refreshSummary(weekDays(selectedDay)[0]);
  try{
    const {appointments}=await api('/api/appointments');
    appointmentsByDate=appointmentsByDay(appointments);
    agendaStatus='ready';
  }catch{
    agendaStatus='error';
  }
  renderWeek();
  renderAppointments();
  await summary;
}

$('previous-week').addEventListener('click',()=>showDay(addDays(selectedDay,-7)));
$('next-week').addEventListener('click',()=>showDay(addDays(selectedDay,7)));
$('today').addEventListener('click',()=>showDay(businessToday()));
renderWeek();
renderAppointments();
async function refreshHandoffs(){
  const queue=$('handoffs');
  try{
    const {requests}=await api('/api/handoffs');
    const format=new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'});
    queue.replaceChildren(...requests.map(request=>{
      const entry=item('Pedido #'+request.id,format.format(new Date(request.created_at)),'Pendente');
      const button=document.createElement('button');
      button.type='button';
      button.textContent='Encerrar';
      button.addEventListener('click',async()=>{
        button.disabled=true;
        $('handoff-error').textContent='';
        try{
          await api('/api/handoffs/resolve',{
            method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({ticket_id:request.id}),
          });
          await refreshHandoffs();
        }catch(e){
          $('handoff-error').textContent=e.message;
          button.disabled=false;
        }
      });
      entry.append(button);
      return entry;
    }));
    if(!requests.length)queue.textContent='Nenhum pedido pendente.';
  }catch{
    queue.textContent='Não foi possível atualizar a fila.';
  }
}
const historyDialog=$('customer-history');
const historyMore=$('history-more');
let historyRun=0;
let historyCursor=null;

async function loadHistory(){
  const run=historyRun;
  const status=$('history-status');
  historyMore.disabled=true;
  status.textContent='Carregando seus horários…';
  try{
    const page=await api('/api/customer/appointments',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({session_id:session,before_id:historyCursor}),
    });
    if(run!==historyRun || !historyDialog.open)return;
    $('history-appointments').append(...page.appointments.map(a=>item(
      '#'+a.id+' · '+a.service_name,
      formatDay(a.start_at.slice(0,10),true)+' · '+a.start_at.slice(11,16)+' · '+a.professional+' · '+money(a.price),
      a.status==='confirmed'?'Confirmado':'Cancelado',
    )));
    historyCursor=page.next_before_id;
    historyMore.hidden=historyCursor===null;
    if(historyMore.hidden && document.activeElement===historyMore)historyDialog.querySelector('button').focus();
    status.textContent=page.appointments.length?'':'Você ainda não tem agendamentos.';
  }catch{
    if(run!==historyRun || !historyDialog.open)return;
    status.textContent='Não foi possível carregar seus horários.';
    historyMore.textContent='Tentar novamente';
    historyMore.hidden=false;
  }finally{
    if(run===historyRun)historyMore.disabled=false;
  }
}

$('open-history').addEventListener('click',()=>{
  historyRun++;
  historyCursor=null;
  historyMore.textContent='Carregar anteriores';
  $('history-appointments').replaceChildren();
  historyMore.hidden=true;
  historyDialog.showModal();
  loadHistory();
});
historyMore.addEventListener('click',()=>{
  historyMore.textContent='Carregar anteriores';
  loadHistory();
});

const conversationDialog=$('conversation-history');
const openConversationHistory=$('open-conversation-history');
let conversationHistoryRun=0;
openConversationHistory.addEventListener('click',async()=>{
  const run=++conversationHistoryRun;
  const status=$('conversation-history-status');
  const turns=$('conversation-turns');
  turns.replaceChildren();
  status.textContent='Carregando histórico…';
  conversationDialog.showModal();
  try{
    const page=await api('/api/customer/conversation',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({session_id:session}),
    });
    if(run!==conversationHistoryRun || !conversationDialog.open)return;
    for(const turn of page.turns){
      bubble(turn.message,'user',turns);
      bubble(turn.reply,'bot',turns);
    }
    status.textContent=page.turns.length?'':'Ainda não há mensagens salvas.';
  }catch{
    if(run===conversationHistoryRun && conversationDialog.open)status.textContent='Não foi possível carregar o histórico.';
  }
});

let busy=false;
async function send(message){if(busy||!message.trim())return;busy=true;$('send').disabled=true;bubble(message,'user');$('message').value='';const pending=bubble('Respondendo…');try{const data=await api('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:session,request_id:crypto.randomUUID(),message})},true);pending.textContent=data.reply;await Promise.all([refreshHandoffs(),refresh()]);}catch(e){pending.textContent=e.message;}finally{busy=false;$('send').disabled=false;$('message').focus();$('messages').scrollTop=$('messages').scrollHeight;}}
$('form').addEventListener('submit',e=>{e.preventDefault();send($('message').value);});document.querySelectorAll('[data-message]').forEach(b=>b.addEventListener('click',()=>send(b.dataset.message)));
(async()=>{bubble('Olá! Sou o assistente da Barbearia Demo. Posso informar preços e agendar seu atendimento. Como posso ajudar?');try{const data=await api('/api/business');services=data.business.services;openConversationHistory.hidden=!data.conversation_history_enabled;const hours=$('business-hours');hours.textContent=data.business.hours;hours.hidden=!data.business.hours;$('mode').textContent={demo:'Demo · sem IA',ollama:'IA · Ollama local',openai:'IA · OpenAI'}[data.mode];$('services').replaceChildren(...Object.values(services).map(s=>item(s.name,s.minutes+' min',money(s.price))));await refreshHandoffs();await refresh();}catch(e){$('mode').textContent='Offline';bubble(e.message);}})();
