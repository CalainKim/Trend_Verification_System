"""Text-only Responses API with audited attempts and no implicit SDK retries.

Official contract: https://developers.openai.com/api/reference/resources/responses/methods/create
No tools, remote token counting, automatic continuation or provider fallback.
"""
import json
import math
from email.utils import parsedate_to_datetime

import requests

from . import llm_provider
from .gemini_transport import _text, example_schema
from .rate_limits import ProjectLimiter, ProviderStop

VERSION = llm_provider.OPENAI_TRANSPORT_VERSION
ENDPOINT = 'https://api.openai.com/v1/responses'


def request_arguments(payload, model, generation=None):
    if payload.get('tools') or payload.get('thinking'):
        raise ProviderStop('unsupported_payload_fields')
    messages = payload.get('messages', [])
    if not messages:
        raise ProviderStop('missing_messages')
    inputs, schema = [], payload.get('response_json_schema')
    for message in messages:
        if message.get('role') not in ('user', 'assistant'):
            raise ProviderStop('unsupported_message_role')
        content = _text(message['content'])
        inputs.append(dict(role=message['role'], content=content))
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
    format_ = (dict(type='json_schema', name='issue_analysis', schema=schema, strict=True)
               if schema is not None else dict(type='json_object'))
    result = dict(model=model, instructions=_text(payload.get('system', '')), input=inputs,
                  max_output_tokens=maximum, text=dict(format=format_), store=False)
    if generation.get('thinking_level'):
        result['reasoning'] = dict(effort=generation['thinking_level'])
    if payload.get('stream') is True:
        result['stream'] = True
    return result


def read_stream(response, checkpoint):
    """Expose only answer text; require the provider's terminal response."""
    text = ''
    for line in response.iter_lines():
        if not line or not line.startswith(b'data: '):
            continue
        data = line[6:]
        if data == b'[DONE]':
            break
        event = json.loads(data)
        if event.get('type') == 'response.output_text.delta':
            text += event.get('delta', '')
            checkpoint(dict(text=text))
        elif event.get('type') in ('response.completed', 'response.incomplete', 'response.failed'):
            return event['response']
        elif event.get('type') == 'error':
            raise ProviderStop('stream_error', billing_status='unknown')
    raise ProviderStop('stream_interrupted', billing_status='unknown')


def normalize(response, model):
    """Persist answer text and token accounting, never hidden reasoning items."""
    if not isinstance(response, dict):
        raise ProviderStop('invalid_response', billing_status='response_received')
    output = response.get('output') or []
    text, refused, unexpected = [], False, False
    for item in output:
        if not isinstance(item, dict):
            unexpected = True
            continue
        if item.get('type') == 'reasoning':
            continue
        if item.get('type') != 'message' or item.get('role') != 'assistant':
            unexpected = True
            continue
        for part in item.get('content', []):
            if part.get('type') == 'output_text' and isinstance(part.get('text'), str):
                text.append(part['text'])
            elif part.get('type') == 'refusal':
                refused = True
            else:
                unexpected = True
    usage, provider_usage = {}, {}
    metadata = response.get('usage') or {}
    for name in ('input_tokens', 'output_tokens', 'total_tokens'):
        value = metadata.get(name)
        if type(value) is int and value >= 0:
            usage[name] = provider_usage[name] = value
    for group, source, target in [('input_tokens_details', 'cached_tokens', 'cached_input_tokens'),
                                   ('output_tokens_details', 'reasoning_tokens', 'thinking_tokens')]:
        value = (metadata.get(group) or {}).get(source)
        if type(value) is int and value >= 0:
            usage[target] = value
            provider_usage[group] = {source: value}
    finish = ('refusal' if refused else 'unexpected_output' if unexpected else response.get('status'))
    complete = finish == 'completed' and bool(text)
    return dict(provider='openai', requested_model=model, actual_model=response.get('model'),
                stop_reason=finish, completion_status='complete' if complete else 'incomplete',
                usage_complete=all(k in usage for k in ('input_tokens', 'output_tokens', 'total_tokens')),
                usage=usage, provider_usage=provider_usage, text=''.join(text),
                message_id=response.get('id'), provider_finish_reason=finish)


class _Rejected(Exception):
    def __init__(self, status, body, headers):
        self.status, self.body, self.headers = status, body, headers


def classify_error(exc, timestamp):
    """Only safe categories/numbers leave this boundary; no error body or key."""
    status = exc.status if isinstance(exc, _Rejected) else None
    body = exc.body if isinstance(exc, _Rejected) and isinstance(exc.body, dict) else {}
    error = body.get('error', {})
    code = error.get('code') if isinstance(error, dict) else None
    headers = exc.headers if isinstance(exc, _Rejected) else {}
    delay = None
    retry = headers.get('retry-after', headers.get('Retry-After'))
    if retry is not None:
        try:
            delay = float(retry)
        except (ValueError, TypeError):
            try:
                delay = parsedate_to_datetime(retry).timestamp() - timestamp
            except (ValueError, TypeError, OverflowError):
                pass
    if delay is not None and (not math.isfinite(delay) or delay < 0):
        delay = None
    if status == 402 or code in ('insufficient_quota', 'billing_hard_limit_reached'):
        category = 'billing_blocked'
    elif status == 429:
        category = 'transient_rate_limit'
    elif status in (401, 403):
        category = 'authentication_or_permission'
    elif status in (400, 404, 422) or status is not None and 300 <= status < 400:
        category = 'request_rejected'
    else:
        category = 'billing_unknown'  # Never repeat a lost or ambiguous server response.
    return dict(code=category, http_status=status, retry_after=delay,
                billing_status='unknown' if category == 'billing_unknown' else 'provider_rejected')


class OpenAIClient:
    provider = 'openai'
    transport_version = VERSION

    def __init__(self, settings_root=None, configuration=None, *, session=None, limiter=None):
        self.configuration = configuration or llm_provider.configuration(settings_root)
        self.model = self.configuration['model']
        if self.configuration['provider'] != self.provider:
            raise ProviderStop('provider_mismatch')
        values = llm_provider._settings(settings_root)
        self._key = values.get('OPENAI_API_KEY')
        if not self._key:
            raise ProviderStop('api_key_missing')
        self.client = session or requests.Session()
        scope = 'openai:' + values.get('ISSUE_ANALYSIS_PROJECT_SCOPE', 'default-project')
        path = values.get('ISSUE_ANALYSIS_RATE_LIMIT_DB') or llm_provider.ROOT / 'private/local_demo/issue_analysis/project-quota.sqlite3'
        try:
            self.limiter = limiter or ProjectLimiter(path, scope, self.configuration['limits'],
                                                      provider_scope=scope+':model:'+self.model)
        except Exception:
            if session is None:
                self.client.close()
            raise

    def close(self):
        self.client.close()

    def generate(self, payload, checkpoint):
        request = request_arguments(payload, self.model, self.configuration.get('generation'))
        estimated = len(json.dumps(request, ensure_ascii=False).encode('utf-8')) + 256
        limits, attempts = self.configuration['limits'], []
        for number in range(1, limits['max_retries'] + 2):
            token = self.limiter.acquire(estimated, checkpoint)
            sent, usage = False, None
            try:
                checkpoint(dict(stage='before_send', attempt=number, input_token_estimate=estimated))
                sent = True
                checkpoint(dict(stage='attempt_started', attempt=number, input_token_estimate=estimated))
                response = self.client.post(ENDPOINT, json=request, headers={
                    'Authorization': 'Bearer ' + self._key, 'Content-Type': 'application/json'},
                    timeout=(15, 120), allow_redirects=False, **({'stream': True} if request.get('stream') else {}))
                try:
                    if request.get('stream') and 200 <= response.status_code < 300:
                        body = read_stream(response, checkpoint)
                    else:
                        try:
                            body = response.json()
                        except ValueError:
                            body = None
                finally:
                    if request.get('stream'):
                        response.close()
                if not 200 <= response.status_code < 300:
                    raise _Rejected(response.status_code, body, response.headers)
                raw = normalize(body, self.model)
                usage = raw['usage'].get('input_tokens')
                attempt = dict(number=number, status='response_received', usage=raw['usage'],
                               billing_status='response_received', finish_reason=raw['stop_reason'])
                attempts.append(attempt)
                raw.update(attempts=attempts, attempt_count=number, input_token_estimate=estimated,
                           billing_status='response_received')
                checkpoint(dict(stage='attempt_finished', attempt=number, detail=attempt))
                return raw
            except ProviderStop:
                raise
            except Exception as exc:
                error = classify_error(exc, self.limiter.clock())
                attempt = dict(number=number, status='failed', **error)
                attempts.append(attempt)
                checkpoint(dict(stage='attempt_failed', attempt=number, detail=attempt))
                if error['code'] != 'transient_rate_limit':
                    raise ProviderStop(error['code'], status_code=error['http_status'],
                                       billing_status=error['billing_status']) from None
                wait = max(error['retry_after'] or 0, min(2 ** (number - 1), 30))
                until = self.limiter.clock() + wait
                self.limiter.block(until, 'transient_rate_limit')
                if number > limits['max_retries'] or wait > limits['max_retry_wait_seconds']:
                    raise ProviderStop('retry_exhausted' if number > limits['max_retries'] else 'retry_wait_exceeded',
                                       status_code=error['http_status'], billing_status=error['billing_status'], retry_at=until) from None
            finally:
                self.limiter.finish(token, usage, sent=sent)
            self.limiter.wait(wait, checkpoint)
        raise ProviderStop('retry_exhausted')
