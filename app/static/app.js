import {setupAgenda, money} from './agenda.js';
import {setupProfileEditor} from './business-profile.js';

const $=id=>document.getElementById(id);
const appBase=new URL('.',import.meta.url);
const sessionKey=appBase.pathname==='/'?'barber-ai-session':`barber-ai-session:${appBase.pathname}`;
let session;
let customerAuthRequired=null;
let customerToken='';
let customerGeneration=0;
let customerController=new AbortController();
function bubble(text,kind='bot',target=$('messages')){const div=document.createElement('div');div.className='bubble '+kind;div.textContent=text;target.append(div);if(target.id==='messages')target.scrollTop=target.scrollHeight;return div;}
async function api(path,options,retryTransport=false){
  const read=async()=>{
    const res=await fetch(new URL(path,appBase),options);
    return {res,body:await res.text()};
  };
  const request=read();
  const {res,body}=await (retryTransport?request.catch(error=>{
    if(options?.signal?.aborted)throw error;
    return read();
  }):request);
  if(res.status===204)return;
  if(!res.ok){
    let detail;
    try{detail=JSON.parse(body)?.detail;}catch{}
    const error=Error(typeof detail==='string'?detail:'Erro na requisição');
    error.status=res.status;
    throw error;
  }
  return JSON.parse(body);
}
function item(title,detail,tag){const el=document.createElement('div');el.className='item';const left=document.createElement('div');const strong=document.createElement('strong');strong.textContent=title;const small=document.createElement('small');small.textContent=detail;left.append(strong,small);const right=document.createElement('span');right.className='status';right.textContent=tag;el.append(left,right);return el;}
let services={};
let customerGreeting='';
let handoffsRequest=0;
let adminAuthMode=null;
let whatsappOperations=false;
let adminToken='';
let adminGeneration=0;
let adminController=new AbortController();
const navigation=$('sidebar-nav');
const navToggle=$('nav-toggle');
const chat=document.querySelector('.chat');
const conversationLayout=document.querySelector('.conversation-layout');
const views=[...navigation.querySelectorAll('[data-view]')];
let activeView='agenda';

function closeMenu(){
  navigation.classList.remove('expanded');
  navToggle.setAttribute('aria-expanded','false');
}

function showView(view,focus=false){
  activeView=view;
  for(const page of document.querySelectorAll('[data-page]'))page.hidden=page.dataset.page!==view;
  for(const button of views){
    if(button.dataset.view===view)button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  }
  const title=$('view-title');
  title.textContent=views.find(button=>button.dataset.view===view).textContent.trim().slice(1).trim();
  closeMenu();
  if(focus)title.focus();
}
function exposeDashboard(){
  $('admin-access').hidden=true;
  $('locked-chat').hidden=true;
  conversationLayout.prepend(chat);
  $('admin-dashboard').hidden=false;
  navigation.hidden=false;
  navToggle.hidden=false;
  showView('agenda');
}
navToggle.addEventListener('click',()=>{
  const expanded=navigation.classList.toggle('expanded');
  navToggle.setAttribute('aria-expanded',String(expanded));
});
views.forEach(button=>button.addEventListener('click',()=>{
  if(!canReadAdmin())return;
  showView(button.dataset.view,true);
  if(activeView==='overview')refreshAgenda();
  if(activeView==='conversations')refreshHandoffs();
}));
$('overview-agenda').addEventListener('click',()=>showView('agenda',true));
$('open-locked-chat').addEventListener('click',()=>{
  $('locked-chat').append(chat);
  $('locked-chat').hidden=false;
  $('admin-access').hidden=true;
  $('view-title').textContent='Conversas';
  $('view-title').focus();
});
$('back-to-access').addEventListener('click',()=>{
  $('locked-chat').hidden=true;
  $('admin-access').hidden=false;
  $('view-title').textContent='Painel de gestão';
  $('open-locked-chat').focus();
});

const themeButton=$('theme');
function setTheme(dark){
  document.documentElement.dataset.theme=dark?'dark':'light';
  themeButton.setAttribute('aria-pressed',String(dark));
}
try{
  const preferred=localStorage.getItem('atendeflow-theme');
  setTheme(preferred?preferred==='dark':matchMedia('(prefers-color-scheme: dark)').matches);
}catch{setTheme(false);}
themeButton.addEventListener('click',()=>{
  const dark=themeButton.getAttribute('aria-pressed')!=='true';
  setTheme(dark);
  try{localStorage.setItem('atendeflow-theme',dark?'dark':'light');}catch{}
});

function canReadAdmin(){
  return adminAuthMode==='none' || Boolean(adminToken);
}

function lockAdmin(message=''){
  const dashboard=$('admin-dashboard');
  const restoreFocus=$('admin-lock')===document.activeElement || dashboard.contains(document.activeElement) || navigation.contains(document.activeElement);
  adminToken='';
  adminGeneration++;
  adminController.abort();
  adminController=new AbortController();
  profileEditor.clear();
  dashboard.hidden=true;
  navigation.hidden=true;
  navToggle.hidden=true;
  $('admin-lock').hidden=true;
  $('locked-chat').hidden=true;
  $('view-title').textContent='Painel de gestão';
  closeMenu();
  $('admin-access').hidden=false;
  $('admin-token').value='';
  $('admin-email').value='';
  $('admin-password').value='';
  $('admin-unlock').disabled=false;
  $('admin-access-status').textContent=message;

  agenda.clear();
  $('handoffs').replaceChildren();
  $('handoff-error').textContent='';
  $('held-replies').replaceChildren();
  $('whatsapp-inbound-failures').replaceChildren();
  $('whatsapp-queue-summary').textContent='';
  $('whatsapp-recovery-status').textContent='';
  $('held-replies-status').textContent='';
  $('held-replies-refresh').disabled=false;
  if(restoreFocus)$(adminAuthMode==='supabase'?'admin-email':'admin-token').focus();
}

async function adminApi(path,options={}){
  const generation=adminGeneration;
  const headers=new Headers(options.headers);
  if(adminToken)headers.set('Authorization','Bearer '+adminToken);
  try{
    return await api(path,{
      ...options,headers,cache:'no-store',redirect:'error',signal:adminController.signal,
    });
  }catch(error){
    if(adminToken && (error.status===401 || error.status===403) && generation===adminGeneration){
      const message=adminAuthMode==='supabase'
        ? 'Acesso encerrado. Entre novamente para continuar.'
        : 'Acesso encerrado. Informe o token para continuar.';
      lockAdmin(message);
    }
    throw error;
  }
}

const profileEditor=setupProfileEditor(adminApi);

const agenda=setupAgenda(refreshAgenda);

async function refreshAgenda(){
  if(!canReadAdmin())return;
  const generation=adminGeneration;
  await agenda.refresh(()=>adminApi('api/appointments'),()=>generation===adminGeneration);
}

$('handoffs-refresh').addEventListener('click',refreshHandoffs);
async function refreshHandoffs(){
  if(!canReadAdmin())return;
  const generation=adminGeneration;
  const request=++handoffsRequest;
  const queue=$('handoffs');
  try{
    const {requests}=await adminApi('api/handoffs');
    if(generation!==adminGeneration || request!==handoffsRequest)return;
    const format=new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'});
    queue.replaceChildren(...requests.map(request=>{
      const paused=request.automation_paused===true;
      const takeover=request.automation_paused===false;
      const entry=item('Pedido #'+request.id,format.format(new Date(request.created_at)),
        paused?'Automação pausada':'Pendente');
      const actions=paused?[['resume','Retomar automação']]:[['resolve','Encerrar']];
      if(takeover)actions.unshift(['takeover','Assumir atendimento']);
      for(const [action,label] of actions){
        const button=document.createElement('button');
        button.type='button';
        button.textContent=label;
        button.addEventListener('click',async()=>{
          if(generation!==adminGeneration || !canReadAdmin())return;
          const buttons=entry.querySelectorAll('button');
          buttons.forEach(item=>{item.disabled=true;});
          $('handoff-error').textContent='';
          try{
            await adminApi('api/handoffs/'+action,{
              method:'POST',headers:{'Content-Type':'application/json'},
              body:JSON.stringify({ticket_id:request.id}),
            });
            if(generation===adminGeneration)await refreshHandoffs();
          }catch(e){
            if(generation!==adminGeneration)return;
            $('handoff-error').textContent=e.message;
            buttons.forEach(item=>{item.disabled=false;});
          }
        });
        entry.append(button);
      }
      return entry;
    }));
    if(!requests.length)queue.textContent='Nenhum pedido pendente.';
  }catch{
    if(generation===adminGeneration && request===handoffsRequest){
      queue.textContent='Não foi possível atualizar a fila.';
    }
  }
}

const whatsappStates={
  queued:'Na fila',sending:'Enviando',accepted:'Aceita pela Meta',sent:'Enviada',
  delivered:'Entregue',read:'Lida',held:'Retida',failed:'Falhou',cancelled:'Cancelada pelo atendimento',
};
const whatsappFailures={
  processing_error:'Falha no processamento',interrupted:'Processamento interrompido',
  receipt_conflict:'Conflito de processamento',unsupported_type:'Tipo não suportado',
  meta_delivery_failed:'Falha de entrega informada pela Meta',transient:'Falha temporária',
  retry_exhausted:'Limite de tentativas atingido',provider_rejected:'Recusada pela Meta',
  expired:'Janela de atendimento expirada',invalid_reply:'Resposta ou destino inválido',
  unknown_window:'Janela de atendimento indisponível',
  correlation_conflict:'Identificador de envio conflitante',
};

function whatsappRow(row,kind,generation,format){
  const date=value=>value?format.format(new Date(value)):'data indisponível';
  const details=[
    'Criada em '+date(row.created_at),'Atualizada em '+date(row.updated_at),
    'Tentativas '+row.attempts,whatsappFailures[row.category],
  ].filter(Boolean).join(' · ');
  const entry=item((kind==='inbound'?'Mensagem #':'Resposta #')+row.id,details,whatsappStates[row.state]);
  if(!row.can_requeue)return entry;
  const button=document.createElement('button');
  button.type='button';
  button.textContent='Reenfileirar';
  button.setAttribute('aria-label','Reenfileirar '+(kind==='inbound'?'mensagem ':'resposta ')+row.id);
  button.addEventListener('click',async()=>{
    if(generation!==adminGeneration || !adminToken || !window.confirm('Reenfileirar esta mensagem?'))return;
    const feedback=$('whatsapp-recovery-status');
    button.disabled=true;
    feedback.textContent='';
    try{
      await adminApi('api/admin/whatsapp/requeue',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({kind,id:row.id,version:row.version}),
      });
      if(generation===adminGeneration)feedback.textContent='Mensagem reenfileirada.';
    }catch(error){
      if(generation===adminGeneration)feedback.textContent=error.message;
    }finally{
      if(generation===adminGeneration){
        await refreshHeldReplies();
        if(button.isConnected)button.disabled=false;
      }
    }
  });
  entry.append(button);
  return entry;
}

async function refreshHeldReplies(){
  const button=$('held-replies-refresh');
  if(!adminToken || button.disabled)return;
  const generation=adminGeneration;
  const status=$('held-replies-status');
  const list=$('held-replies');
  button.disabled=true;
  status.textContent='Carregando…';
  try{
    const format=new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'});
    if(whatsappOperations){
      const data=await adminApi('api/admin/whatsapp');
      if(generation!==adminGeneration)return;
      const pendingAge=seconds=>Number.isInteger(seconds)
        ? ' (mais antiga: '+(seconds<60 ? 'menos de 1 min' : Math.floor(seconds/60)+' min')+')'
        : '';
      $('whatsapp-queue-summary').textContent=data.pending_inbound+' mensagens pendentes na entrada'
        +pendingAge(data.oldest_pending_seconds)+' · '+data.blocked_conversations+' conversas bloqueadas · '
        +data.pending_outbound+' respostas pendentes na saída'+pendingAge(data.oldest_pending_outbound_seconds)
        +' · '+data.held_outbound+' respostas retidas · '+data.accepted_outbound+' aceitas pela Meta';
      const inbound=$('whatsapp-inbound-failures');
      inbound.replaceChildren(...data.inbound.map(row=>whatsappRow(row,'inbound',generation,format)));
      if(!data.inbound.length)inbound.textContent='Nenhuma falha de entrada.';
      list.replaceChildren(...data.outbound.map(row=>whatsappRow(row,'outbound',generation,format)));
      if(!data.outbound.length)list.textContent='Nenhuma resposta registrada.';
      status.textContent='';
      return;
    }
    const {total,replies}=await adminApi('api/admin/whatsapp-held');
    if(generation!==adminGeneration)return;
    list.replaceChildren(...replies.map(reply=>item(
      'Resposta #'+reply.id,
      reply.queued_at?format.format(new Date(reply.queued_at)):'Data indisponível',
      'Retida',
    )));
    if(total===0){
      status.textContent='Nenhuma resposta retida.';
    }else if(replies.length<total){
      status.textContent='Mostrando '+replies.length+' de '+total+' respostas retidas.';
    }else{
      status.textContent=total===1?'1 resposta retida.':total+' respostas retidas.';
    }
  }catch{
    if(generation===adminGeneration){
      list.replaceChildren();
      $('whatsapp-inbound-failures').replaceChildren();
      $('whatsapp-queue-summary').textContent='';
      status.textContent='Não foi possível atualizar as mensagens do WhatsApp.';
    }
  }finally{
    if(generation===adminGeneration)button.disabled=false;
  }
}
$('held-replies-refresh').addEventListener('click',refreshHeldReplies);

async function refreshDashboard(){
  if(canReadAdmin())await Promise.all([refreshHandoffs(),refreshAgenda(),refreshHeldReplies()]);
}

$('admin-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const button=$('admin-unlock');
  if(button.disabled || !adminAuthMode || canReadAdmin())return;
  const individual=adminAuthMode==='supabase';
  const status=$('admin-access-status');
  const tokenInput=$('admin-token');
  const passwordInput=$('admin-password');
  const email=$('admin-email').value.trim();
  const password=passwordInput.value;
  let token=tokenInput.value.trim();
  tokenInput.value='';
  passwordInput.value='';
  if(individual?(!email || !password):!token){
    status.textContent=individual?'Informe o e-mail e a senha.':'Informe o token de acesso.';
    return;
  }
  let generation=adminGeneration;
  const options={cache:'no-store',redirect:'error',signal:adminController.signal};
  button.disabled=true;
  status.textContent='Validando acesso…';
  try{
    if(individual){
      const result=await api('api/admin/sign-in',{
        ...options,method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({email,password}),
      });
      token=result?.access_token;
      if(typeof token!=='string' || !token)throw Error('Resposta de autenticação inválida.');
    }else{
      await api('api/admin/access',{...options,headers:{Authorization:'Bearer '+token}});
    }
    if(generation!==adminGeneration)return;
    adminToken=token;
    generation=++adminGeneration;
    const restoreFocus=$('admin-access').contains(document.activeElement);
    exposeDashboard();
    $('admin-lock').hidden=false;
    status.textContent='';
    if(restoreFocus)$('admin-lock').focus();
    await refreshDashboard();
  }catch(error){
    if(generation!==adminGeneration)return;
    if(!individual){
      status.textContent=error.status===401?'Token de acesso inválido.':'Não foi possível validar o acesso.';
    }else{
      const messages={
        401:'E-mail ou senha inválidos.',
        403:'Esta conta não tem acesso administrativo.',
        429:'Muitas tentativas. Aguarde e tente novamente.',
        503:'O serviço de autenticação está indisponível. Tente novamente.',
      };
      status.textContent=messages[error.status] || 'Não foi possível entrar.';
    }
  }finally{
    if(generation===adminGeneration)button.disabled=false;
  }
});
$('admin-lock').addEventListener('click',()=>lockAdmin());

function canUseCustomer(){
  return customerAuthRequired===false || Boolean(customerToken);
}

function customerPayload(payload={}){
  if(customerAuthRequired)return payload;
  if(!session){
    session=localStorage.getItem(sessionKey)||crypto.randomUUID();
    localStorage.setItem(sessionKey,session);
  }
  return {...payload,session_id:session};
}

async function customerApi(path,payload,retryTransport=false){
  const headers=new Headers({'Content-Type':'application/json'});
  if(customerToken)headers.set('Authorization','Bearer '+customerToken);
  const generation=customerGeneration;
  try{
    return await api(path,{
      method:'POST',headers,body:JSON.stringify(customerPayload(payload)),
      cache:'no-store',redirect:'error',signal:customerController.signal,
    },retryTransport);
  }catch(error){
    if(customerToken && (error.status===401 || error.status===403) && generation===customerGeneration){
      lockCustomer('Acesso encerrado. Entre novamente para continuar.');
    }
    throw error;
  }
}

const historyDialog=$('customer-history');
const historyMore=$('history-more');
let historyRun=0;
let historyCursor=null;

async function loadHistory(){
  if(!canUseCustomer())return;
  const run=historyRun;
  const status=$('history-status');
  historyMore.disabled=true;
  status.textContent='Carregando seus horários…';
  try{
    const payload=historyCursor===null?{}:{before_id:historyCursor};
    const page=await customerApi('api/customer/appointments',payload);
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
  if(!canUseCustomer())return;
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
  if(!canUseCustomer())return;
  const run=++conversationHistoryRun;
  const status=$('conversation-history-status');
  const turns=$('conversation-turns');
  turns.replaceChildren();
  status.textContent='Carregando histórico…';
  conversationDialog.showModal();
  try{
    const page=await customerApi('api/customer/conversation',{});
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

function welcome(){
  const name=$('business-name').textContent;
  bubble(customerGreeting || `Olá! ${name} por aqui. Posso informar preços e agendar seu atendimento. Como posso ajudar?`);
}

function lockCustomer(message=''){
  const chat=$('customer-chat');
  const signOut=$('customer-lock');
  const focused=document.activeElement;
  const restoreFocus=chat.contains(focused) || signOut===focused
    || historyDialog.contains(focused) || conversationDialog.contains(focused);
  customerToken='';
  customerGeneration++;
  customerController.abort();
  customerController=new AbortController();
  historyRun++;
  historyCursor=null;
  conversationHistoryRun++;
  if(historyDialog.open)historyDialog.close();
  if(conversationDialog.open)conversationDialog.close();
  $('history-appointments').replaceChildren();
  $('history-status').textContent='';
  historyMore.hidden=true;
  historyMore.disabled=false;
  $('conversation-turns').replaceChildren();
  $('conversation-history-status').textContent='';
  $('messages').replaceChildren();
  $('message').value='';
  $('send').disabled=false;
  busy=false;

  chat.hidden=true;
  signOut.hidden=true;
  $('customer-access').hidden=false;
  $('customer-email').value='';
  $('customer-password').value='';
  $('customer-unlock').disabled=false;
  $('customer-access-status').textContent=message;
  if(restoreFocus)$('customer-email').focus();
}

$('customer-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const button=$('customer-unlock');
  if(button.disabled || !customerAuthRequired || canUseCustomer())return;
  const status=$('customer-access-status');
  const email=$('customer-email').value.trim();
  const passwordInput=$('customer-password');
  const password=passwordInput.value;
  passwordInput.value='';
  if(!email || !password){
    status.textContent='Informe o e-mail e a senha.';
    return;
  }

  let generation=customerGeneration;
  button.disabled=true;
  status.textContent='Entrando…';
  try{
    const data=await api('api/customer/sign-in',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password}),
      cache:'no-store',redirect:'error',signal:customerController.signal,
    });
    if(generation!==customerGeneration)return;
    if(typeof data?.access_token!=='string' || !data.access_token)throw Error('Resposta de autenticação inválida.');
    customerToken=data.access_token;
    generation=++customerGeneration;
    const access=$('customer-access');
    const restoreFocus=access.contains(document.activeElement);
    $('customer-email').value='';
    access.hidden=true;
    $('customer-chat').hidden=false;
    $('customer-lock').hidden=false;
    status.textContent='';
    welcome();
    if(restoreFocus)$('message').focus();
  }catch(error){
    if(generation!==customerGeneration)return;
    const messages={
      401:'E-mail ou senha inválidos.',
      403:error.message,
      429:'Muitas tentativas. Aguarde e tente novamente.',
      503:'O serviço de autenticação está indisponível. Tente novamente.',
    };
    status.textContent=messages[error.status] || 'Não foi possível entrar.';
  }finally{
    if(generation===customerGeneration)button.disabled=false;
  }
});
$('customer-lock').addEventListener('click',()=>{if(customerToken)lockCustomer();});

async function send(message){
  if(!canUseCustomer() || busy || !message.trim())return;
  const generation=customerGeneration;
  busy=true;
  $('send').disabled=true;
  bubble(message,'user');
  $('message').value='';
  const pending=bubble('Respondendo…');
  try{
    const data=await customerApi('api/chat',{request_id:crypto.randomUUID(),message},true);
    if(generation!==customerGeneration)return;
    pending.textContent=data.reply;
    await refreshDashboard();
  }catch(error){
    if(generation===customerGeneration)pending.textContent=error.message;
  }finally{
    if(generation===customerGeneration){
      busy=false;
      $('send').disabled=false;
      $('message').focus();
      $('messages').scrollTop=$('messages').scrollHeight;
    }
  }
}
$('form').addEventListener('submit',e=>{e.preventDefault();send($('message').value);});document.querySelectorAll('[data-message]').forEach(b=>b.addEventListener('click',()=>send(b.dataset.message)));
(async()=>{
  const businessName=$('business-name');
  try{
    const data=await api('api/business');
    if(typeof data.business.name==='string' && data.business.name.trim()){
      businessName.textContent=data.business.name;
      $('workspace-name').textContent=data.business.name;
    }
    services=data.business.services;
    agenda.setCatalog(services,data.business.professionals);
    customerGreeting=typeof data.customer_greeting==='string'?data.customer_greeting:'';
    customerAuthRequired=data.customer_auth_required===true;
    openConversationHistory.hidden=!data.conversation_history_enabled;
    if(customerAuthRequired){
      lockCustomer();
    }else{
      $('customer-chat').hidden=false;
      welcome();
    }
    const hours=$('business-hours');
    hours.textContent=data.business.hours;
    hours.hidden=!data.business.hours;
    $('mode').textContent={demo:'Demo · sem IA',ollama:'IA · Ollama local',openai:'IA · OpenAI'}[data.mode];
    $('services').replaceChildren(...Object.values(services).map(s=>item(s.name,s.minutes+' min',money(s.price))));
    adminAuthMode=data.admin_auth_mode ?? (data.admin_auth_required===true?'token':'none');
    document.querySelectorAll('[data-profile-actions]').forEach(node=>node.hidden=data.business_profile_editor!==true);
    document.querySelectorAll('[data-profile-unavailable]').forEach(node=>node.hidden=data.business_profile_editor===true);
    whatsappOperations=data.whatsapp_operations===true;
    if(!['none','token','supabase'].includes(adminAuthMode)) throw Error('Modo de autenticação inválido.');
    const authRequired=adminAuthMode!=='none';
    const individual=adminAuthMode==='supabase';
    const tokenFields=$('admin-token-fields');
    const signInFields=$('admin-sign-in-fields');
    tokenFields.hidden=tokenFields.disabled=individual;
    signInFields.hidden=signInFields.disabled=!individual;
    $('admin-unlock').textContent=individual?'Entrar':'Desbloquear painel';
    $('admin-lock').textContent=individual?'Sair do painel':'Bloquear painel';
    $('admin-demo-hint').hidden=authRequired;
    $('held-replies-panel').hidden=!authRequired;
    $('operations-unavailable').hidden=authRequired;
    $('whatsapp-operations-summary').hidden=!whatsappOperations;
    $('held-replies-heading').textContent=whatsappOperations?'Mensagens do WhatsApp':'Respostas retidas';
    if(authRequired){
      lockAdmin();
    }else{
      exposeDashboard();
      await refreshDashboard();
    }
  }catch(error){
    $('mode').textContent='Offline';
    $('view-title').textContent='Painel indisponível';
    $('workspace-name').textContent='Falha ao conectar';
  }
})();
