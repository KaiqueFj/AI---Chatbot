import os
import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr, StrictInt, ValidationError
from dotenv import load_dotenv
from .admin_auth import (
    NO_STORE, bearer_token, customer_unauthorized, load_admin_token, load_supabase_admin_auth,
    load_supabase_customer_auth, require_admin_token,
)
from . import booking
from .booking import BUSINESS
from .business_profile import BusinessProfile, ProfileConflict, ProfileUpdate, read_profile, save_profile
from .business_runtime import ROOT, create_conversations, load_business_profile
from .development_database import DEV_DSN_SETTING
from .catalog import DEFAULT_CATALOG, load_catalog
from .conversation import ChatConflict
from .database import POSTGRES_SCHEMA
from .schedule import load_schedule
from .telemetry import RequestTelemetryMiddleware, Telemetry, configure_logging, whatsapp_recovery_result
from .tenants import Tenant, check_tenant_roles, load_tenants
from .whatsapp_outbox import WhatsAppOutbox
from .whatsapp_operations import RecoveryKind, WhatsAppOperations
from .whatsapp_webhook import PHONE_NUMBER_ID_PATTERN

load_dotenv(ROOT/'.env')

class Message(BaseModel):
    session_id: UUID | None = None
    message: str = Field(min_length=1,max_length=1000)
    request_id: UUID | None = None


class SessionRequest(BaseModel):
    session_id: UUID | None = None


class CustomerHistoryRequest(SessionRequest):
    before_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)


class SignInRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^@\s]+@[^@\s]+$')
    password: SecretStr = Field(min_length=1, max_length=1024)


class HandoffResolution(BaseModel):
    ticket_id: StrictInt = Field(gt=0, le=2**63 - 1)


class WhatsAppRequeue(BaseModel):
    kind: RecoveryKind
    id: Annotated[str, Field(pattern=r'^[1-9][0-9]{0,18}$')]
    version: Annotated[StrictInt, Field(ge=0, lt=2**31 - 1)]


def create_app(
    db_path=None, mode=None, *, postgres_dsn: str | None = None, postgres_schema: str = POSTGRES_SCHEMA,
    tenant: Tenant | None = None,
):
    if tenant is None:
        supabase_auth = load_supabase_admin_auth()
        schedule, catalog = load_business_profile()
        name = None
    else:
        supabase_auth = load_supabase_admin_auth(user_ids=tenant.admin_user_ids)
        if supabase_auth is None:
            raise ValueError('Tenant mode requires Supabase admin authentication.')
        name = tenant.name
        schedule = load_schedule(tenant.schedule_path)
        catalog = load_catalog(tenant.catalog_path)
        postgres_dsn, postgres_schema = tenant.dsn, tenant.schema

    customer_auth = load_supabase_customer_auth(user_ids=tenant.customer_user_ids if tenant else None)
    development = bool(os.getenv(DEV_DSN_SETTING)) and tenant is None and db_path is None and postgres_dsn is None
    if development and supabase_auth is None:
        raise ValueError(f'{DEV_DSN_SETTING} requires Supabase admin authentication.')
    admin_token = load_admin_token() if supabase_auth is None else None
    admin_mode = 'token' if admin_token is not None else 'none'
    if supabase_auth is not None:
        admin_mode = 'supabase'
    if customer_auth is not None and admin_mode == 'none':
        raise ValueError('BARBER_CUSTOMER_AUTH_MODE requires configured admin authentication.')
    conversations = create_conversations(db_path, mode, schedule=schedule, catalog=catalog, business_name=name,
                                         postgres_dsn=postgres_dsn, postgres_schema=postgres_schema,
                                         use_saved_profile=tenant is None)
    store = conversations.store
    schedule, catalog = store.schedule, store.catalog
    name = conversations.agent.business_name
    business_profile_editor = store.business_profile_revision is not None and admin_mode != 'none'
    whatsapp_phone = os.getenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', '')
    whatsapp_operations = None
    if not development and tenant is None and admin_mode != 'none' and re.fullmatch(PHONE_NUMBER_ID_PATTERN, whatsapp_phone):
        whatsapp_operations = WhatsAppOperations(store, whatsapp_phone)
    mode = conversations.agent.mode
    app=FastAPI(title='Barber AI MVP',version='0.1.0')
    metrics = Telemetry()
    configure_logging()
    app.add_middleware(RequestTelemetryMiddleware, telemetry=metrics)

    @app.exception_handler(RequestValidationError)
    async def redact_sign_in_errors(request: Request, error: RequestValidationError):
        path = getattr(request.scope.get('route'), 'path', None)
        if path == '/api/admin/whatsapp/requeue':
            return JSONResponse({'detail': 'Informe uma recuperação válida.'}, status_code=422, headers=NO_STORE)
        if path in {'/api/admin/sign-in', '/api/customer/sign-in'}:
            return JSONResponse({'detail': 'Informe um e-mail e uma senha válidos.'},
                                status_code=422, headers=NO_STORE)
        return await request_validation_exception_handler(request, error)

    def require_local_browser(request: Request) -> None:
        loopback = {'localhost', '127.0.0.1', '::1'}
        if (request.client is None or request.client.host not in loopback
                or request.url.hostname not in loopback):
            raise HTTPException(403, 'Este recurso está disponível apenas no ambiente local.')
        origin = request.headers.get('origin')
        server_origin = f'{request.url.scheme}://{request.url.netloc}'
        if origin is not None and origin != server_origin:
            raise HTTPException(403, 'Origem inválida.')

    def require_local_admin(request: Request) -> None:
        require_local_browser(request)
        if supabase_auth is not None:
            supabase_auth.require_user(bearer_token(request))
        else:
            require_admin_token(request, admin_token)

    def customer_key(request: Request, session_id: UUID | None) -> str:
        if customer_auth is not None:
            require_local_browser(request)
            return customer_auth.require_customer(bearer_token(request, customer_unauthorized))
        if session_id is None:
            raise HTTPException(422, 'Informe uma sessão válida.')
        return str(session_id)

    @app.get('/metrics', include_in_schema=False, dependencies=[Depends(require_local_admin)])
    def scrape_metrics():
        return Response(metrics.render(), media_type='text/plain; version=0.0.4; charset=utf-8',
                        headers={'Cache-Control': 'no-store'})

    @app.get('/api/admin/access', status_code=204, dependencies=[Depends(require_local_admin)])
    def admin_access():
        return Response(status_code=204, headers={'Cache-Control': 'no-store'})

    if business_profile_editor:
        @app.get('/api/admin/business-profile', dependencies=[Depends(require_local_admin)], include_in_schema=False)
        def get_business_profile(response: Response):
            response.headers.update(NO_STORE)
            with store.connect() as db:
                revision, profile = read_profile(db, BusinessProfile(catalog=catalog, schedule=schedule))
            return {'profile': profile, 'revision': revision, 'active_revision': store.business_profile_revision}

        async def parse_profile_update(request: Request) -> ProfileUpdate:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 512 * 1024:
                    raise HTTPException(413, 'O perfil excede o tamanho permitido.', headers=NO_STORE)
                body.extend(chunk)
            try:
                return ProfileUpdate.model_validate_json(body)
            except ValidationError as exc:
                # Locations can contain caller-supplied object keys. Only report known sections.
                locations = {'catalog': 'cadastro, serviços, equipe, perguntas ou mensagens',
                             'schedule': 'dias, horários ou regras da agenda'}
                field = next(iter(exc.errors(include_input=False)[0]['loc']), None)
                section = locations.get(field, 'campos do perfil')
                raise HTTPException(422, f'Revise os {section}. Confira limites e itens duplicados.',
                                    headers=NO_STORE) from None

        @app.put('/api/admin/business-profile', dependencies=[Depends(require_local_admin)], include_in_schema=False)
        def put_business_profile(response: Response, update: Annotated[ProfileUpdate, Depends(parse_profile_update)]):
            response.headers.update(NO_STORE)
            try:
                revision = save_profile(store, update, now_iso=booking.now().isoformat())
            except ProfileConflict as exc:
                raise HTTPException(409, str(exc), headers=NO_STORE) from None
            return {'revision': revision, 'active_revision': store.business_profile_revision}

    @app.post('/api/admin/sign-in', dependencies=[Depends(require_local_browser)])
    def admin_sign_in(body: SignInRequest, response: Response):
        if supabase_auth is None:
            raise HTTPException(404, 'O acesso por e-mail não está configurado.', headers=NO_STORE)
        token = supabase_auth.sign_in(body.email, body.password.get_secret_value())
        response.headers.update(NO_STORE)
        return {'access_token': token}

    @app.post('/api/customer/sign-in', dependencies=[Depends(require_local_browser)])
    def customer_sign_in(body: SignInRequest, response: Response):
        if customer_auth is None:
            raise HTTPException(404, 'O acesso por e-mail não está configurado.', headers=NO_STORE)
        token = customer_auth.sign_in(body.email, body.password.get_secret_value())
        response.headers.update(NO_STORE)
        return {'access_token': token}

    @app.get('/api/business')
    def business():
        return {'business': {
            **BUSINESS, 'name': name, 'address': BUSINESS['address'] if catalog is DEFAULT_CATALOG else catalog.address,
            'hours': schedule.hours, 'professionals': catalog.professionals,
            'services': {key: service.model_dump(exclude={'aliases'}) for key, service in catalog.services.items()},
        }, 'mode': mode, 'conversation_history_enabled': conversations.history_enabled,
            'admin_auth_required': admin_mode != 'none', 'admin_auth_mode': admin_mode,
            'business_profile_editor': business_profile_editor,
            'whatsapp_operations': whatsapp_operations is not None,
            'customer_auth_required': customer_auth is not None, 'customer_greeting': catalog.voice.greeting}
    @app.get('/api/health')
    def health(): return {'status':'ok','mode':mode}
    @app.post('/api/chat')
    def chat(body: Message, request: Request, response: Response):
        owner = customer_key(request, body.session_id)
        if customer_auth is not None:
            response.headers.update(NO_STORE)
        try:
            reply = conversations.reply(owner, body.message, str(body.request_id) if body.request_id else None)
        except ChatConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception as exc:
            # Keep provider credentials and backend errors out of customer responses.
            logging.getLogger(__name__).warning('Chat failed: %s', type(exc).__name__)
            raise HTTPException(502, 'Não foi possível responder. Verifique a configuração da IA e tente novamente.') from None
        return {'reply':reply,'mode':mode}
    @app.get('/api/appointments', dependencies=[Depends(require_local_admin)])
    def appointments(response: Response):
        response.headers['Cache-Control'] = 'no-store'
        return {'appointments':[{k:v for k,v in a.items() if k!='customer_id'} for a in store.list()]}

    @app.get('/api/appointments/summary', dependencies=[Depends(require_local_admin)])
    def weekly_summary(week_start: date, response: Response):
        week = timedelta(days=7)
        if week_start.weekday() != 0 or week_start > date.max - week:
            raise HTTPException(422, 'Informe uma segunda-feira válida para o início da semana.')
        response.headers['Cache-Control'] = 'no-store'
        return store.appointment_summary(week_start, week_start + week)

    @app.post('/api/customer/appointments')
    def customer_appointments(body: CustomerHistoryRequest, request: Request, response: Response):
        if customer_auth is None:
            require_local_browser(request)
        owner = customer_key(request, body.session_id)
        appointments, next_before_id = store.customer_history(owner, body.before_id)
        response.headers['Cache-Control'] = 'no-store'
        return {'appointments': appointments, 'next_before_id': next_before_id}

    @app.post('/api/customer/conversation')
    def customer_conversation(body: SessionRequest, request: Request, response: Response):
        if customer_auth is None:
            require_local_browser(request)
        owner = customer_key(request, body.session_id)
        response.headers.update(NO_STORE)
        return {'turns': conversations.history(owner)}

    @app.get('/api/handoffs', dependencies=[Depends(require_local_admin)])
    def open_handoffs(response: Response):
        response.headers['Cache-Control'] = 'no-store'
        return {'requests': conversations.handoffs.open_requests(whatsapp_phone if whatsapp_operations else None)}

    @app.post('/api/handoffs/resolve', status_code=204, dependencies=[Depends(require_local_admin)])
    def resolve_handoff(body: HandoffResolution):
        if not conversations.handoffs.resolve(body.ticket_id, whatsapp_phone if whatsapp_operations else None):
            raise HTTPException(404, 'Pedido de atendimento não encontrado.')
        return Response(status_code=204)

    if whatsapp_operations is not None:
        @app.post('/api/handoffs/takeover', status_code=204, dependencies=[Depends(require_local_admin)])
        def take_over_handoff(body: HandoffResolution):
            result = conversations.handoffs.take_over(body.ticket_id, whatsapp_phone)
            if result == 'missing':
                raise HTTPException(404, 'Pedido de atendimento do WhatsApp não encontrado.')
            if result == 'busy':
                raise HTTPException(409, 'Há um envio em andamento. Tente assumir o atendimento novamente.')
            return Response(status_code=204)

        @app.post('/api/handoffs/resume', status_code=204, dependencies=[Depends(require_local_admin)])
        def resume_handoff(body: HandoffResolution):
            if not conversations.handoffs.resume(body.ticket_id, whatsapp_phone):
                raise HTTPException(404, 'Atendimento assumido não encontrado.')
            return Response(status_code=204)

    if admin_mode != 'none':
        outbox = WhatsAppOutbox(store)

        @app.get('/api/admin/whatsapp-held', dependencies=[Depends(require_local_admin)])
        def held_whatsapp_replies(response: Response):
            response.headers.update(NO_STORE)
            if not re.fullmatch(PHONE_NUMBER_ID_PATTERN, whatsapp_phone):
                return {'total': 0, 'replies': []}
            total, replies = outbox.held_for_review(phone_number_id=whatsapp_phone)
            return {'total': total, 'replies': replies}

    if whatsapp_operations is not None:
        @app.get('/api/admin/whatsapp', dependencies=[Depends(require_local_admin)])
        def review_whatsapp(response: Response):
            response.headers.update(NO_STORE)
            return whatsapp_operations.review()

        @app.post('/api/admin/whatsapp/requeue', status_code=204, dependencies=[Depends(require_local_admin)])
        def requeue_whatsapp(body: WhatsAppRequeue):
            item_id = int(body.id)
            if item_id > 2**63 - 1:
                raise HTTPException(422, 'Informe uma recuperação válida.', headers=NO_STORE)
            try:
                changed = whatsapp_operations.requeue(body.kind, item_id, body.version)
            except Exception:
                whatsapp_recovery_result(body.kind, 'storage_error')
                raise HTTPException(503, 'Não foi possível reenfileirar a mensagem.', headers=NO_STORE) from None
            whatsapp_recovery_result(body.kind, 'requeued' if changed else 'conflict')
            if not changed:
                raise HTTPException(409, 'A mensagem mudou ou não pode ser reenfileirada.', headers=NO_STORE)
            return Response(status_code=204, headers=NO_STORE)

    app.mount('/',StaticFiles(directory=ROOT/'app'/'static',html=True),name='web')
    return app

def create_application() -> FastAPI:
    manifest = os.getenv('BARBER_TENANTS_PATH')
    if not manifest:
        return create_app()
    if os.getenv(DEV_DSN_SETTING):
        raise ValueError(f'{DEV_DSN_SETTING} and BARBER_TENANTS_PATH select different database scopes.')
    tenants = load_tenants(Path(manifest))
    if load_supabase_admin_auth(user_ids=tenants[0].admin_user_ids) is None:
        raise ValueError('Tenant mode requires Supabase admin authentication.')
    check_tenant_roles(tenants)
    router = FastAPI(title='Barber AI tenants', docs_url=None, redoc_url=None, openapi_url=None)
    for tenant in tenants:
        router.mount(f'/t/{tenant.slug}', create_app(tenant=tenant))
    return router


app=create_application()
