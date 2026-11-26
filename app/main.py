import os
import logging
from pathlib import Path
from uuid import UUID
from fastapi import FastAPI, HTTPException, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from .booking import BookingStore, BUSINESS
from .agent import Agent
from .conversation import ChatConflict, ConversationStore
from .telemetry import RequestTelemetryMiddleware, Telemetry, configure_logging

ROOT=Path(__file__).resolve().parent.parent
load_dotenv(ROOT/'.env')

class Message(BaseModel):
    session_id: UUID
    message: str = Field(min_length=1,max_length=1000)
    request_id: UUID | None = None


def create_app(db_path=None, mode=None):
    mode=mode or os.getenv('AI_MODE','demo').lower()
    if mode not in {'demo','ollama','openai'}: raise ValueError('AI_MODE must be demo, ollama or openai')
    store=BookingStore(db_path or os.getenv('DB_PATH',str(ROOT/'data'/'appointments.db')))
    conversations = ConversationStore(store, Agent(store, mode))
    app=FastAPI(title='Barber AI MVP',version='0.1.0')
    metrics = Telemetry()
    configure_logging()
    app.add_middleware(RequestTelemetryMiddleware, telemetry=metrics)

    @app.get('/metrics', include_in_schema=False)
    def scrape_metrics():
        return Response(metrics.render(), media_type='text/plain; version=0.0.4; charset=utf-8')

    @app.get('/api/business')
    def business(): return {'business':BUSINESS,'mode':mode}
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
    app.mount('/',StaticFiles(directory=ROOT/'app'/'static',html=True),name='web')
    return app

app=create_app()
