import os
import logging
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt
from dotenv import load_dotenv
from .booking import BookingStore, BUSINESS
from .catalog import load_catalog
from .agent import Agent
from .conversation import ChatConflict, ConversationStore
from .database import POSTGRES_SCHEMA
from .schedule import load_schedule
from .telemetry import RequestTelemetryMiddleware, Telemetry, configure_logging

ROOT=Path(__file__).resolve().parent.parent
load_dotenv(ROOT/'.env')

class Message(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1,max_length=1000)
    request_id: UUID | None = None


class SessionRequest(BaseModel):
    session_id: UUID


class CustomerHistoryRequest(SessionRequest):
    before_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)


class HandoffResolution(BaseModel):
    ticket_id: StrictInt = Field(gt=0, le=2**63 - 1)


def create_app(db_path=None, mode=None, *, postgres_dsn: str | None = None, postgres_schema: str = POSTGRES_SCHEMA):
    mode=mode or os.getenv('AI_MODE','demo').lower()
    if mode not in {'demo','ollama','openai'}: raise ValueError('AI_MODE must be demo, ollama or openai')
    schedule = load_schedule(os.getenv('BUSINESS_SCHEDULE_PATH'))
    catalog = load_catalog(os.getenv('BUSINESS_CATALOG_PATH'))
    if postgres_dsn is None and db_path is None:
        postgres_dsn = os.getenv('BARBER_POSTGRES_DSN') or None
    if postgres_dsn is None and db_path is None:
        db_path = os.getenv('DB_PATH', str(ROOT/'data'/'appointments.db'))
    store = BookingStore(db_path, schedule=schedule, catalog=catalog,
                         postgres_dsn=postgres_dsn, postgres_schema=postgres_schema)
    history_setting = os.getenv('CONVERSATION_HISTORY_ENABLED', '0')
    if history_setting not in {'0', '1'}:
        raise ValueError('CONVERSATION_HISTORY_ENABLED must be 0 or 1')
    conversations = ConversationStore(store, Agent(store, mode), history_enabled=history_setting == '1')
    app=FastAPI(title='Barber AI MVP',version='0.1.0')
    metrics = Telemetry()
    configure_logging()
    app.add_middleware(RequestTelemetryMiddleware, telemetry=metrics)

    @app.get('/metrics', include_in_schema=False)
    def scrape_metrics():
        return Response(metrics.render(), media_type='text/plain; version=0.0.4; charset=utf-8')

    @app.get('/api/business')
    def business():
        return {'business': {
            **BUSINESS, 'hours': schedule.hours, 'professionals': catalog.professionals,
            'services': {key: service.model_dump(exclude={'aliases'}) for key, service in catalog.services.items()},
        }, 'mode': mode, 'conversation_history_enabled': conversations.history_enabled}
    @app.get('/api/health')
    def health(): return {'status':'ok','mode':mode}
    @app.post('/api/chat')
    def chat(body:Message):
        try:
            reply = conversations.reply(str(body.session_id), body.message, str(body.request_id) if body.request_id else None)
        except ChatConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception as exc:
            # Keep provider credentials and backend errors out of customer responses.
            logging.getLogger(__name__).warning('Chat failed: %s', type(exc).__name__)
            raise HTTPException(502, 'Não foi possível responder. Verifique a configuração da IA e tente novamente.') from None
        return {'reply':reply,'mode':mode}
    @app.get('/api/appointments')
    def appointments():
        # Local demo only, intentionally no authentication. Do not expose publicly.
        return {'appointments':[{k:v for k,v in a.items() if k!='customer_id'} for a in store.list()]}
    def require_local_browser(request: Request) -> None:
        loopback = {'localhost', '127.0.0.1', '::1'}
        if (request.client is None or request.client.host not in loopback
                or request.url.hostname not in loopback):
            raise HTTPException(403, 'Este recurso está disponível apenas no ambiente local.')
        origin = request.headers.get('origin')
        if origin is not None and origin != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Origem inválida.')

    @app.get('/api/appointments/summary')
    def weekly_summary(week_start: date, request: Request, response: Response):
        require_local_browser(request)
        week = timedelta(days=7)
        if week_start.weekday() != 0 or week_start > date.max - week:
            raise HTTPException(422, 'Informe uma segunda-feira válida para o início da semana.')
        response.headers['Cache-Control'] = 'no-store'
        return store.appointment_summary(week_start, week_start + week)

    @app.post('/api/customer/appointments')
    def customer_appointments(body: CustomerHistoryRequest, request: Request, response: Response):
        require_local_browser(request)
        appointments, next_before_id = store.customer_history(str(body.session_id), body.before_id)
        response.headers['Cache-Control'] = 'no-store'
        return {'appointments': appointments, 'next_before_id': next_before_id}

    @app.post('/api/customer/conversation')
    def customer_conversation(body: SessionRequest, request: Request, response: Response):
        require_local_browser(request)
        response.headers['Cache-Control'] = 'no-store'
        return {'turns': conversations.history(str(body.session_id))}

    @app.get('/api/handoffs')
    def open_handoffs(request: Request):
        require_local_browser(request)
        return {'requests': conversations.handoffs.open_requests()}

    @app.post('/api/handoffs/resolve', status_code=204)
    def resolve_handoff(body: HandoffResolution, request: Request):
        require_local_browser(request)
        if not conversations.handoffs.resolve(body.ticket_id):
            raise HTTPException(404, 'Pedido de atendimento não encontrado.')
        return Response(status_code=204)

    app.mount('/',StaticFiles(directory=ROOT/'app'/'static',html=True),name='web')
    return app

app=create_app()
