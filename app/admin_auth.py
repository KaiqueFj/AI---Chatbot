import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from hmac import compare_digest
from uuid import UUID

import httpx
from fastapi import HTTPException, Request


TOKEN_PATTERN = re.compile(r'[A-Za-z0-9_-]{32,128}')
ACCESS_TOKEN_PATTERN = re.compile(r'[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}')
PROJECT_URL_PATTERN = re.compile(r'https://[a-z0-9]+\.supabase\.co')
PUBLISHABLE_KEY_PATTERN = re.compile(r'sb_publishable_[A-Za-z0-9_-]+')
NO_STORE = {'Cache-Control': 'no-store'}


def load_admin_token() -> str | None:
    token = os.getenv('BARBER_ADMIN_TOKEN') or None
    if token is not None and not TOKEN_PATTERN.fullmatch(token):
        raise ValueError('BARBER_ADMIN_TOKEN must contain 32 to 128 URL-safe characters.')
    return token


def admin_unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401, detail='Acesso administrativo necessário.',
        headers={'WWW-Authenticate': 'Bearer', **NO_STORE},
    )


def customer_unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401, detail='Entre na sua conta para continuar.',
        headers={'WWW-Authenticate': 'Bearer', **NO_STORE},
    )


def bearer_token(request: Request, unauthorized: Callable[[], HTTPException] = admin_unauthorized) -> str:
    headers = request.headers.getlist('authorization')
    if len(headers) == 1:
        scheme, _, supplied = headers[0].partition(' ')
        if scheme.lower() == 'bearer' and supplied:
            return supplied
    raise unauthorized()


def require_admin_token(request: Request, token: str | None) -> None:
    if token is None:
        return
    supplied = bearer_token(request)
    if not TOKEN_PATTERN.fullmatch(supplied) or not compare_digest(supplied, token):
        raise admin_unauthorized()


def _is_access_token(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 8192 and bool(ACCESS_TOKEN_PATTERN.fullmatch(value))


def _unavailable() -> HTTPException:
    return HTTPException(503, 'O serviço de autenticação está indisponível.', headers=NO_STORE)


def supabase_client() -> httpx.Client:
    return httpx.Client(timeout=6, follow_redirects=False, trust_env=False)


@dataclass(frozen=True)
class SupabaseAuth:
    url: str
    publishable_key: str

    _unauthorized = staticmethod(admin_unauthorized)

    def _request(self, method: str, path: str, *, token: str | None = None,
                 credentials: dict[str, str] | None = None) -> dict:
        headers = {'apikey': self.publishable_key}
        if token is not None:
            headers['Authorization'] = f'Bearer {token}'
        try:
            with supabase_client() as client:
                response = client.request(method, f'{self.url}/auth/v1/{path}', headers=headers, json=credentials)
        except (httpx.RequestError, httpx.InvalidURL):
            raise _unavailable() from None

        if response.status_code in (400, 401, 403, 404, 422):
            raise self._unauthorized()
        if response.status_code == 429:
            raise HTTPException(429, 'Muitas tentativas. Aguarde e tente novamente.', headers=NO_STORE)
        if response.status_code != 200:
            raise _unavailable()
        try:
            data = response.json()
        except ValueError:
            raise _unavailable() from None
        if not isinstance(data, dict):
            raise _unavailable()
        return data

    def _verified_user(self, token: str) -> tuple[UUID, dict]:
        if not _is_access_token(token):
            raise self._unauthorized()
        data = self._request('GET', 'user', token=token)
        user_id = data.get('id')
        try:
            user = UUID(user_id) if isinstance(user_id, str) else None
        except ValueError:
            raise _unavailable() from None
        if user is None:
            raise _unavailable()
        return user, data

    def _exchange_password(self, email: str, password: str) -> str:
        data = self._request('POST', 'token?grant_type=password', credentials={'email': email, 'password': password})
        token = data.get('access_token')
        if not isinstance(token, str) or not _is_access_token(token):
            raise _unavailable()
        return token


@dataclass(frozen=True)
class SupabaseAdminAuth(SupabaseAuth):
    user_ids: frozenset[UUID]

    def require_user(self, token: str) -> None:
        user_id, _ = self._verified_user(token)
        if user_id not in self.user_ids:
            raise HTTPException(403, 'Este usuário não tem acesso administrativo.', headers=NO_STORE)

    def sign_in(self, email: str, password: str) -> str:
        token = self._exchange_password(email, password)
        self.require_user(token)
        return token


@dataclass(frozen=True)
class SupabaseCustomerAuth(SupabaseAuth):
    user_ids: frozenset[UUID] | None = None

    _unauthorized = staticmethod(customer_unauthorized)

    def require_customer(self, token: str) -> str:
        user_id, data = self._verified_user(token)
        confirmed_at = data.get('email_confirmed_at')
        if not isinstance(confirmed_at, str) or not confirmed_at.strip() or data.get('is_anonymous') is True:
            raise HTTPException(403, 'Confirme o e-mail da sua conta para continuar.', headers=NO_STORE)
        if self.user_ids is not None and user_id not in self.user_ids:
            raise HTTPException(403, 'Sua conta não tem acesso ao atendimento deste estabelecimento.', headers=NO_STORE)
        return f'auth:{user_id}'

    def sign_in(self, email: str, password: str) -> str:
        token = self._exchange_password(email, password)
        self.require_customer(token)
        return token


def _supabase_settings(mode_variable: str) -> tuple[str, str] | None:
    mode = os.getenv(mode_variable, '')
    if not mode:
        return None
    if mode != 'supabase':
        raise ValueError(f'{mode_variable} must be empty or supabase.')
    url = os.getenv('BARBER_SUPABASE_AUTH_URL', '').removesuffix('/')
    if not PROJECT_URL_PATTERN.fullmatch(url):
        raise ValueError('BARBER_SUPABASE_AUTH_URL must be the HTTPS Supabase project URL.')
    key = os.getenv('BARBER_SUPABASE_AUTH_KEY', '')
    if not PUBLISHABLE_KEY_PATTERN.fullmatch(key):
        raise ValueError('BARBER_SUPABASE_AUTH_KEY must be a Supabase publishable key.')
    return url, key


def load_supabase_admin_auth(*, user_ids: frozenset[UUID] | None = None) -> SupabaseAdminAuth | None:
    settings = _supabase_settings('BARBER_ADMIN_AUTH_MODE')
    if settings is None:
        return None
    if user_ids is None:
        try:
            user_ids = frozenset(UUID(value.strip()) for value in os.getenv('BARBER_ADMIN_USER_IDS', '').split(','))
        except ValueError:
            raise ValueError('BARBER_ADMIN_USER_IDS must be a comma-separated list of user UUIDs.') from None
    return SupabaseAdminAuth(*settings, user_ids)


def load_supabase_customer_auth(*, user_ids: frozenset[UUID] | None = None) -> SupabaseCustomerAuth | None:
    settings = _supabase_settings('BARBER_CUSTOMER_AUTH_MODE')
    if settings is None:
        if user_ids is not None:
            raise ValueError('Tenant customer_user_ids requires BARBER_CUSTOMER_AUTH_MODE=supabase.')
        return None
    return SupabaseCustomerAuth(*settings, user_ids)
