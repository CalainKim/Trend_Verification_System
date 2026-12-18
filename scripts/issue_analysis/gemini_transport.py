"""Text-only Google Gen AI transport; bounded, observable 429/HTTP 503 retries.

No fallback, remote token counting, implicit tool execution, or continuation.
SDK errors and headers are classified here and never stored verbatim.
"""
import json
import math
import random
import re
from email.utils import parsedate_to_datetime

from . import llm_provider
from .rate_limits import ProjectLimiter, ProviderStop, day_bounds

VERSION = llm_provider.GEMINI_TRANSPORT_VERSION


def _get(value, name, default=None):
    if isinstance(value, dict):
        camel = re.sub(r'_([a-z])', lambda m: m[1].upper(), name)
        return value.get(name, value.get(camel, default))
    return getattr(value, name, default)


def _enum(value):
    return str(getattr(value, 'value', value)) if value is not None else None


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(isinstance(p, dict) and p.get('type') == 'text' for p in content):
        return '\n'.join(p['text'] for p in content)
    raise ProviderStop('unsupported_nontext_input')


def example_schema(value):
    """Convert the existing prompt's illustrative shape, not its example values."""
    if isinstance(value, dict):
        return dict(type='object', properties={k: example_schema(v) for k, v in value.items()},
                    required=list(value), additionalProperties=False)
    if isinstance(value, list):
        return dict(type='array', items=example_schema(value[0]) if value else dict(type='string'))
    if isinstance(value, bool):
        return dict(type='boolean')
    if isinstance(value, (float, int)):
        return dict(type='number')
    if value is None:
        return dict(type='null')
    return dict(type='string')


def request_arguments(payload, model, generation=None):
    """Translate the engine's legacy text envelope to official SDK arguments."""
    if payload.get('tools') or payload.get('thinking'):
        raise ProviderStop('unsupported_payload_fields')
    messages = payload.get('messages', [])
    if not messages:
        raise ProviderStop('missing_messages')
    contents = []
    schema = payload.get('response_json_schema')
    for message in messages:
        if message.get('role') not in ('user', 'assistant'):
            raise ProviderStop('unsupported_message_role')
        content = _text(message['content'])
        contents.append(dict(role='user' if message['role'] == 'user' else 'model', parts=[dict(text=content)]))
        if schema is None and message['role'] == 'user':
            try:
                wrapper = json.loads(content)
                if isinstance(wrapper, dict) and isinstance(wrapper.get('output_schema'), dict):
                    schema = example_schema(wrapper['output_schema'])
            except (ValueError, TypeError):
                pass
    generation = generation or {}
    maximum = generation.get('max_output_tokens', payload.get('max_tokens', 4096))
    if type(maximum) is not int or not 1 <= maximum <= 65536:
        raise ProviderStop('unsupported_output_limit')
    config = dict(system_instruction=_text(payload.get('system', '')),
                  max_output_tokens=maximum, response_mime_type='application/json',
                  automatic_function_calling=dict(disable=True))
    if schema is not None:
        config['response_json_schema'] = schema
    if generation.get('thinking_level'):
        config['thinking_config'] = dict(thinking_level=generation['thinking_level'])
    # Gemini's output cap includes thinking tokens. An explicit run configuration
    # can reserve sufficient total space; do not reinterpret Claude effort.
    return dict(model=model, contents=contents, config=config)


def normalize(response, model):
    candidates = _get(response, 'candidates', []) or []
    candidate = candidates[0] if len(candidates) == 1 else None
    parts = _get(_get(candidate, 'content'), 'parts', []) or []
    text = ''.join(_get(part, 'text', '') or '' for part in parts if not _get(part, 'thought', False))
    finish = _enum(_get(candidate, 'finish_reason'))
    metadata = _get(response, 'usage_metadata')
    mapping = dict(prompt_token_count='input_tokens', candidates_token_count='output_tokens',
                   total_token_count='total_tokens', thoughts_token_count='thinking_tokens',
                   cached_content_token_count='cached_input_tokens', tool_use_prompt_token_count='tool_input_tokens')
    usage, provider_usage = {}, {}
    for source, target in mapping.items():
        value = _get(metadata, source)
        if type(value) is int and value >= 0:
            usage[target] = value
            provider_usage[source] = value
    return dict(provider='gemini', requested_model=model, actual_model=_get(response, 'model_version'),
                stop_reason=finish, completion_status='complete' if finish == 'STOP' and len(candidates) == 1 else 'incomplete',
                usage_complete=all(k in usage for k in ('input_tokens', 'output_tokens', 'total_tokens')),
                usage=usage, provider_usage=provider_usage, text=text,
                message_id=_get(response, 'response_id'),
                provider_finish_reason=finish,
                prompt_block_reason=_enum(_get(_get(response, 'prompt_feedback'), 'block_reason')))


def classify_error(exc, timestamp):
    """Only return safe categories/numbers, never API messages, URLs or headers."""
    status = getattr(exc, 'code', None) or getattr(exc, 'status_code', None)
    if type(status) is not int:
        status = None
    # google-genai 2.34 stores the response body in APIError.details.
    body = getattr(exc, 'details', None) or getattr(exc, 'response_json', {})
    if not isinstance(body, dict):
        body = {}
    error = body.get('error', body)
    if not isinstance(error, dict):
        error = {}
    details = error.get('details', [])
    details = details if isinstance(details, list) else []
    quota_ids, delays, billing = [], [], False
    for detail in details:
        if not isinstance(detail, dict):
            continue
        for violation in detail.get('violations', []) or []:
            if isinstance(violation, dict):
                quota_ids.append(str(violation.get('quotaId', '')) + ' ' + str(violation.get('quotaMetric', '')))
        duration = detail.get('retryDelay')
        if isinstance(duration, str) and re.fullmatch(r'\d+(?:\.\d+)?s', duration):
            delays.append(float(duration[:-1]))
        elif isinstance(duration, dict):
            try:
                delays.append(float(duration.get('seconds', 0)) + float(duration.get('nanos', 0)) / 1e9)
            except (ValueError, TypeError):
                pass
        billing |= any(s in str(detail.get('reason', '')).lower() for s in ('billing', 'payment', 'credit'))
    headers = getattr(getattr(exc, 'response', None), 'headers', {}) or {}
    retry = headers.get('retry-after', headers.get('Retry-After'))
    if retry is not None:
        try:
            delays.append(float(retry))
        except (ValueError, TypeError):
            try:
                delays.append(parsedate_to_datetime(retry).timestamp() - timestamp)
            except (ValueError, TypeError, OverflowError):
                pass
    delays = [v for v in delays if math.isfinite(v) and v >= 0]
    joined = ' '.join(quota_ids).lower().replace('_', '')
    if status == 402 or billing:
        code = 'billing_blocked'
    elif status == 429 and any(s in joined for s in ('perday', '/day', 'daily')):
        code = 'daily_limit'
    elif status == 429 and (delays or any(s in joined for s in ('perminute', '/minute'))):
        code = 'transient_rate_limit'
    elif status == 429:
        code = 'quota_unknown'
    elif status in (401, 403):
        code = 'authentication_or_permission'
    elif status in (400, 404, 422):
        code = 'request_rejected'
    elif status == 503:
        # An explicit HTTP error is distinct from a lost response. Google's
        # billing guide says HTTP 4xx/5xx errors are not billed, and its
        # troubleshooting guide recommends bounded exponential backoff for 503.
        code = 'transient_server_error'
    else:
        code = 'billing_unknown'  # timeout, connection reset, server failure: never replay
    return dict(code=code, http_status=status, retry_after=max(delays) if delays else None,
                billing_status='unknown' if code == 'billing_unknown' else 'provider_rejected')


class GeminiClient:
    provider = 'gemini'
    transport_version = VERSION

    def __init__(self, settings_root=None, configuration=None, *, sdk_client=None, limiter=None):
        self.configuration = configuration or llm_provider.configuration(settings_root)
        self.model = self.configuration['model']
        if self.configuration['provider'] != self.provider:
            raise ProviderStop('provider_mismatch')
        values = llm_provider._settings(settings_root)
        self.client = sdk_client
        if self.client is None:
            key = values.get('GOOGLE_API_KEY') or values.get('GEMINI_API_KEY')
            if not key:
                raise ProviderStop('api_key_missing')
            try:
                from google import genai
            except ImportError:
                raise ProviderStop('google_genai_sdk_missing') from None
            # Disable SDK retries so every actual attempt is claimed and recorded.
            self.client = genai.Client(api_key=key, vertexai=False, http_options=dict(
                api_version='v1beta', timeout=120000, retry_options=dict(attempts=1)))
        scope = 'gemini:' + values.get('ISSUE_ANALYSIS_PROJECT_SCOPE', 'default-project')
        path = values.get('ISSUE_ANALYSIS_RATE_LIMIT_DB') or llm_provider.ROOT / 'private/local_demo/issue_analysis/project-quota.sqlite3'
        try:
            self.limiter = limiter or ProjectLimiter(path, scope, self.configuration['limits'],
                provider_scope=scope+':model:'+self.model)
        except Exception:
            if sdk_client is None:
                self.client.close()
            raise

    def close(self):
        self.client.close()

    def generate(self, payload, checkpoint):
        request = request_arguments(payload, self.model, self.configuration.get('generation'))
        # A deliberately conservative local estimate. No external count_tokens call.
        estimated = len(json.dumps(request, ensure_ascii=False).encode('utf-8')) + 256
        limits = self.configuration['limits']
        attempts = []
        for number in range(1, limits['max_retries'] + 2):
            token = self.limiter.acquire(estimated, checkpoint)
            sent = False
            usage = None
            try:
                checkpoint(dict(stage='before_send', attempt=number, input_token_estimate=estimated))
                sent = True
                checkpoint(dict(stage='attempt_started', attempt=number, input_token_estimate=estimated))
                response = self.client.models.generate_content(**request)
                raw = normalize(response, self.model)
                usage = raw['usage'].get('input_tokens')
                attempt = dict(number=number, status='response_received', usage=raw['usage'],
                               billing_status='response_received', finish_reason=raw['stop_reason'])
                attempts.append(attempt)
                raw.update(attempts=attempts, attempt_count=number, input_token_estimate=estimated,
                           billing_status='response_received')
                # Persist a received result even when cancellation arrived during the request.
                checkpoint(dict(stage='attempt_finished', attempt=number, detail=attempt))
                return raw
            except ProviderStop:
                raise
            except Exception as exc:
                error = classify_error(exc, self.limiter.clock())
                attempt = dict(number=number, status='failed', **error)
                attempts.append(attempt)
                checkpoint(dict(stage='attempt_failed', attempt=number, detail=attempt))
                code = error['code']
                if code == 'daily_limit':
                    until = day_bounds(self.limiter.clock())[1]
                    self.limiter.block(until, 'daily_limit')
                    raise ProviderStop(code, status_code=error['http_status'], billing_status=error['billing_status'], retry_at=until) from None
                if code not in ('transient_rate_limit', 'transient_server_error'):
                    raise ProviderStop(code, status_code=error['http_status'], billing_status=error['billing_status']) from None
                base = 5 if code == 'transient_server_error' else 1
                wait = max(error['retry_after'] or 0, min(base * 2 ** (number - 1), 30) + random.uniform(0, 0.25))
                until = self.limiter.clock() + wait
                self.limiter.block(until, code)
                if number > limits['max_retries'] or wait > limits['max_retry_wait_seconds']:
                    raise ProviderStop('retry_exhausted' if number > limits['max_retries'] else 'retry_wait_exceeded',
                                       status_code=error['http_status'], billing_status=error['billing_status'], retry_at=until) from None
            finally:
                self.limiter.finish(token, usage, sent=sent)
            self.limiter.wait(wait, checkpoint)
        raise ProviderStop('retry_exhausted')
