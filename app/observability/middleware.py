"""HTTP request metrics and correlation IDs."""
from time import perf_counter
from uuid import uuid4

from .events import _result
from .logging import RequestContext, _request
from .metrics import ROUTES, STATIC, Telemetry


class RequestTelemetryMiddleware:
    def __init__(self, app, telemetry: Telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        path = scope['path']
        root_path = scope.get('root_path', '').rstrip('/')
        if root_path and path.startswith(root_path + '/'):
            path = path[len(root_path):]
        measured = path != '/metrics'
        route = path if path in ROUTES else 'static' if path in STATIC else 'other'
        context = RequestContext(self.telemetry, uuid4().hex)
        started = perf_counter()
        status = '500'
        response_started = False
        token = _request.set(context if measured else None)
        if measured:
            self.telemetry.add('api_requests_in_progress')

        async def send_response(message):
            nonlocal status, response_started
            if message['type'] == 'http.response.start':
                status = str(message['status'])
                response_started = True
                headers = [(key, value) for key, value in message.get('headers', ()) if key.lower() != b'x-request-id']
                message = {**message, 'headers': [*headers, (b'x-request-id', context.correlation_id.encode('ascii'))]}
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        except Exception:
            if response_started:
                # A partial response cannot be replaced. Keep the original error out of server logs.
                raise RuntimeError('HTTP response interrupted.') from None
            await send_response({
                'type': 'http.response.start', 'status': 500,
                'headers': [(b'content-type', b'text/plain; charset=utf-8')],
            })
            await send_response({'type': 'http.response.body', 'body': b'Internal Server Error'})
        finally:
            try:
                if measured:
                    self.telemetry.add('api_requests_in_progress', -1)
                    _result('api_requests_total', 'api_request_duration_seconds', 'api.request',
                            perf_counter() - started, method=scope['method'], route=route, status=status)
            finally:
                _request.reset(token)
