const weekdays=['Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo'];
const messages={
  greeting:'Apresentação e identidade da assistente',
  fallback:'Quando a assistente não entende',
  ask_service:'Pergunta sobre o serviço',
  ask_day:'Pergunta sobre o dia',
  ask_professional:'Pergunta sobre o profissional',
  ask_slot:'Pergunta sobre o horário',
  no_availability:'Quando não há horário disponível',
  booking_proposal:'Pedido de confirmação do agendamento',
  reschedule_proposal:'Pedido de confirmação da remarcação',
  cancellation_proposal:'Pedido de confirmação do cancelamento',
  booking_success:'Mensagem após agendar',
  reschedule_success:'Mensagem após remarcar',
  cancellation_success:'Mensagem após cancelar',
};

const byId=id=>document.getElementById(id);
function element(tag,text){
  const node=document.createElement(tag);
  if(text!==undefined)node.textContent=text;
  return node;
}
function button(label,action){
  const node=element('button',label);
  node.type='button';
  node.addEventListener('click',action);
  return node;
}
function field(parent,label,value,options,update){
  const node=element(options.tag || 'input');
  const wrapper=element('label',label);
  wrapper.className='profile-field';
  const {tag,...attributes}=options;
  Object.assign(node,attributes);
  node.value=value ?? '';
  node.addEventListener('input',()=>update(node.value.trim()));
  wrapper.append(node);
  parent.append(wrapper);
  return node;
}
function checkbox(parent,label,checked,update){
  const wrapper=element('label',label);
  const node=element('input');
  node.type='checkbox';
  node.checked=checked;
  node.addEventListener('change',()=>update(node.checked));
  wrapper.prepend(node);
  parent.append(wrapper);
}
function section(parent,title,open=false){
  const details=element('details');
  details.open=open;
  const summary=element('summary',title);
  const body=element('div');
  body.className='profile-section';
  details.append(summary,body);
  parent.append(details);
  return {details,summary,body};
}
function lines(value){
  return value.split('\n').map(line=>line.trim()).filter(Boolean);
}
function numberField(parent,label,value,min,max,update){
  return field(parent,label,value,{type:'number',min,max,step:1,required:true},value=>update(Number(value)));
}

function renderProfile(root,{catalog,schedule},selected){
  const settings=section(root,'Estabelecimento e horários',selected==='settings').body;
  field(settings,'Nome do estabelecimento',catalog.business_name,{maxLength:80},
    value=>catalog.business_name=value || null);
  field(settings,'Endereço para informar aos clientes',catalog.address,{maxLength:200},
    value=>catalog.address=value || null);
  const days=element('fieldset');
  days.className='profile-weekdays';
  days.append(element('legend','Dias de atendimento'));
  weekdays.forEach((day,index)=>checkbox(days,day,schedule.weekdays.includes(index),checked=>{
    schedule.weekdays=checked ? [...schedule.weekdays,index].sort() : schedule.weekdays.filter(value=>value!==index);
  }));
  settings.append(days);
  const times=element('div');
  times.className='profile-columns';
  settings.append(times);
  field(times,'Abertura',schedule.opens_at,{type:'time',required:true},value=>schedule.opens_at=value);
  field(times,'Fechamento',schedule.closes_at,{type:'time',required:true},value=>schedule.closes_at=value);
  numberField(times,'Intervalo entre horários (min)',schedule.slot_minutes,1,1440,value=>schedule.slot_minutes=value);
  numberField(times,'Antecedência máxima (dias)',schedule.booking_horizon_days,0,365,
    value=>schedule.booking_horizon_days=value);

  const professionals=section(root,'Profissionais',selected==='professionals').body;
  field(professionals,'Profissionais (um por linha)',catalog.professionals.join('\n'),
    {tag:'textarea',rows:4,required:true},value=>catalog.professionals=lines(value));

  const services=section(root,'Serviços e preços',selected==='services').body;
  const serviceRows=element('div');
  services.append(serviceRows);
  function serviceRow(id,service,open=false){
    const {details,summary,body}=section(serviceRows,service.name || 'Novo serviço',open);
    const name=field(body,'Nome do serviço',service.name,{maxLength:80,required:true},value=>{
      service.name=value;
      summary.textContent=value || 'Novo serviço';
    });
    const terms=element('div');
    terms.className='profile-columns';
    body.append(terms);
    numberField(terms,'Preço (R$ inteiros)',service.price,0,1000000,value=>service.price=value);
    numberField(terms,'Duração (min)',service.minutes,1,1440,value=>service.minutes=value);
    field(body,'Outros nomes (um por linha)',service.aliases.join('\n'),{tag:'textarea',rows:2},
      value=>service.aliases=lines(value));
    body.append(button('Remover serviço',()=>{
      if(catalog.faqs.some(faq=>faq.service===id)){
        details.dispatchEvent(new CustomEvent('profile-error',{
          bubbles:true,detail:'Altere as perguntas vinculadas a este serviço antes de removê-lo.',
        }));
        return;
      }
      delete catalog.services[id];
      details.remove();
    }));
    if(open)name.focus();
  }
  Object.entries(catalog.services).forEach(([id,service])=>serviceRow(id,service));
  services.append(button('Adicionar serviço',()=>{
    const id='servico_'+crypto.randomUUID().replaceAll('-','').slice(0,24);
    const service={name:'',price:0,minutes:30,aliases:[]};
    catalog.services[id]=service;
    serviceRow(id,service,true);
  }));

  const faqs=section(root,'Perguntas frequentes e políticas',selected==='faq').body;
  const faqRows=element('div');
  faqs.append(element('p','Use respostas prontas para informar políticas como pagamentos, atrasos e cancelamentos.'),faqRows);
  function faqRow(faq,open=false){
    const {details,summary,body}=section(faqRows,faq.questions[0] || 'Nova pergunta',open);
    const questions=field(body,'Formas de perguntar (uma por linha)',faq.questions.join('\n'),
      {tag:'textarea',rows:3,required:true},value=>{
        faq.questions=lines(value);
        summary.textContent=faq.questions[0] || 'Nova pergunta';
      });
    const source=element('select');
    for(const [key,label] of Object.entries({literal:'Resposta escrita',hours:'Horários do estabelecimento',duration:'Duração de um serviço'})){
      const option=element('option',label);
      option.value=key;
      source.append(option);
    }
    source.value=faq.source || 'literal';
    const label=element('label','Como responder');
    label.className='profile-field';
    label.append(source);
    const answerFields=element('div');
    body.append(label,answerFields);
    function renderAnswer(){
      answerFields.replaceChildren();
      if(!faq.source){
        field(answerFields,'Resposta enviada ao cliente',faq.answer,{tag:'textarea',rows:3,maxLength:1000,required:true},
          value=>faq.answer=value);
      }
      if(faq.source==='duration'){
        const select=element('select');
        select.required=true;
        const prompt=element('option','Selecione um serviço');
        prompt.value='';
        select.append(prompt);
        for(const [id,service] of Object.entries(catalog.services)){
          const option=element('option',service.name || 'Novo serviço');
          option.value=id;
          select.append(option);
        }
        select.value=faq.service || '';
        select.addEventListener('change',()=>faq.service=select.value || null);
        const serviceLabel=element('label','Serviço');
        serviceLabel.className='profile-field';
        serviceLabel.append(select);
        answerFields.append(serviceLabel);
      }
    }
    source.addEventListener('change',()=>{
      faq.source=source.value==='literal' ? null : source.value;
      faq.answer=null;
      faq.service=null;
      renderAnswer();
    });
    details.addEventListener('toggle',()=>{if(details.open && faq.source==='duration')renderAnswer();});
    renderAnswer();
    body.append(button('Remover pergunta',()=>{
      catalog.faqs.splice(catalog.faqs.indexOf(faq),1);
      details.remove();
    }));
    if(open)questions.focus();
  }
  catalog.faqs.forEach(faq=>faqRow(faq));
  faqs.append(button('Adicionar pergunta',()=>{
    const faq={questions:[],answer:null,source:null,service:null};
    catalog.faqs.push(faq);
    faqRow(faq,true);
  }));

  const voice=section(root,'Assistente e mensagens',selected==='voice').body;
  voice.append(element('p','Deixe em branco para usar a mensagem padrão. Os pedidos de confirmação continuam obrigatórios.'));
  for(const [key,label] of Object.entries(messages)){
    field(voice,label,catalog.voice[key],{tag:'textarea',rows:2,maxLength:240},
      value=>catalog.voice[key]=value || null);
  }
  checkbox(voice,'Responder apenas aos tópicos solicitados no chat de teste',catalog.voice.focused_information,
    value=>catalog.voice.focused_information=value);
}

export function setupProfileEditor(api){
  const dialog=byId('business-profile-dialog');
  const form=byId('business-profile-form');
  const fields=byId('business-profile-fields');
  const status=byId('business-profile-status');
  const feedback=byId('profile-feedback');
  const submit=form.querySelector('button[type=submit]');
  const path='api/admin/business-profile';
  let session;
  let showingInvalid=false;
  const activation=data=>data.revision!==data.active_revision
    ? 'Perfil salvo. Reinicie o painel e o serviço local do WhatsApp para aplicar.' : '';

  function clear(){
    session=null;
    dialog.close();
    fields.replaceChildren();
    status.textContent='';
    submit.disabled=false;
    fields.inert=false;
    form.hidden=true;
  }

  async function open(selected){
    clear();
    const current={};
    session=current;
    status.textContent='Carregando perfil…';
    dialog.showModal();
    try{
      const data=await api(path);
      if(session!==current)return;
      Object.assign(current,data);
      renderProfile(fields,data.profile,selected);
      form.hidden=false;
      status.textContent=activation(data);
    }catch(error){
      if(session===current)status.textContent=error.message;
    }
  }
  document.querySelectorAll('[data-profile-section]').forEach(button=>{
    button.addEventListener('click',()=>open(button.dataset.profileSection));
  });
  byId('business-profile-close').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{
    if(dialog.open)return;
    session=null;
    fields.replaceChildren();
  });
  form.addEventListener('profile-error',event=>status.textContent=event.detail);
  form.addEventListener('invalid',event=>{
    if(showingInvalid)return;
    showingInvalid=true;
    for(let parent=event.target.parentElement;parent && parent!==form;parent=parent.parentElement){
      if(parent.tagName==='DETAILS')parent.open=true;
    }
    status.textContent='Confira o campo indicado antes de salvar.';
    queueMicrotask(()=>showingInvalid=false);
  },true);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(!session?.profile || submit.disabled)return;
    const current=session;
    submit.disabled=true;
    fields.inert=true;
    status.textContent='Salvando…';
    try{
      const data=await api(path,{
        method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...current.profile,revision:current.revision}),
      });
      if(session!==current)return;
      current.revision=data.revision;
      status.textContent=activation(data) || 'Perfil atualizado.';
      feedback.textContent=status.textContent;
      feedback.hidden=false;
    }catch(error){
      if(session===current)status.textContent=error.message;
    }finally{
      if(session===current){
        submit.disabled=false;
        fields.inert=false;
      }
    }
  });
  return {clear(){
    clear();
    feedback.textContent='';
    feedback.hidden=true;
  }};
}
