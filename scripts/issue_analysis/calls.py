"""Claim, cache and audit explicit analysis calls without provider substitution."""
from copy import deepcopy
import json
import re
import time

from trend_poc.client import MODEL as CLAUDE_MODEL
from trend_poc.review import canonical, digest, now
from . import llm_provider
from .rate_limits import ProviderStop

CACHE_VERSION = 'provider-role-input-v3-generation'


class CallFailure(RuntimeError):
    def __init__(self, message, *, code='call_failed', retry_at=None, billing_status=None):
        super().__init__(message)
        self.code, self.retry_at, self.billing_status = code, retry_at, billing_status


class CallLimit(RuntimeError):
    pass


def _model_matches(actual, expected, provider):
    if actual == expected:
        return True
    # Gemini aliases may resolve to a numbered/date-stamped revision. Preserve it.
    if not isinstance(actual, str):
        return False
    if provider == 'openai':
        return bool(re.fullmatch(re.escape(expected) + r'-\d{4}-\d{2}-\d{2}', actual))
    return provider == 'gemini' and bool(re.fullmatch(re.escape(expected) + r'-\d[\d.-]*', actual))


def _response(raw, provider, model):
    if not isinstance(raw, dict):
        raise ProviderStop('invalid_response', billing_status='response_received')
    allowed = ('text', 'usage', 'provider_usage', 'message_id', 'actual_model', 'requested_model',
               'provider', 'stop_reason', 'provider_finish_reason', 'prompt_block_reason',
               'completion_status', 'usage_complete', 'attempt_count', 'input_token_estimate', 'billing_status')
    return {**{k: raw[k] for k in allowed if k in raw},
            'provider': raw.get('provider', provider), 'requested_model': raw.get('requested_model', model)}


def _reject_constant(value):
    raise ValueError('nonfinite_json')


def invoke(store, state, role, payload, client=None, on_partial=None):
    """Keep legacy injection/signature; external configuration is authoritative.

    Engine/service freezes provider/model/limits in versions['provider_configuration'].
    """
    mode = 'injected_test_client' if client is not None else 'external_api'
    if client is None:
        config = llm_provider.configuration()
        versions = state.get('versions', {})
        frozen = versions.get('provider_configuration') or versions.get('llm')
        if frozen and (any(frozen.get(k) != config.get(k) for k in ('provider', 'model', 'limits'))
                       or frozen.get('generation', {}) != config.get('generation', {})
                       or frozen.get('transport_version') != config.get('transport_version')):
            raise CallFailure('공급자 설정이 변경됐습니다. 입력을 다시 준비하세요.', code='configuration_changed')
    else:
        # Old fixtures lack metadata and implement the Claude completion envelope.
        config = dict(provider=getattr(client, 'provider', 'claude'),
                      model=getattr(client, 'model', payload.get('model', CLAUDE_MODEL)),
                      limits=getattr(client, 'configuration', {}).get('limits', {}),
                      generation=getattr(client, 'configuration', {}).get('generation', {}),
                      transport_version=getattr(client, 'transport_version', None))
    # The run policy disables transport retries as well as semantic rechecks.
    # Compare the frozen account configuration above before applying this policy.
    if state['options'].get('execution_mode') == 'single_pass':
        config = deepcopy(config)
        config['limits'] = {**config['limits'], 'max_retries': 0}
    provider, model = config['provider'], config['model']
    request = deepcopy(payload)
    request['model'] = model
    key = digest([CACHE_VERSION, provider, model, role, request, config['limits'], config.get('generation', {}), config.get('transport_version'),
                  state['retry_epoch'], mode, getattr(client, 'transport_version', 'default')])
    ident = state['id']
    limit = state['options']['max_calls']
    if limit is not None and len(store.calls(ident)) >= limit and not store.db.execute(
            'SELECT 1 FROM run_calls WHERE run_id=? AND call_id=?', (ident, key)).fetchone():
        raise CallLimit('사용자가 지정한 호출 상한에 도달했습니다. 완료된 판독과 검증 결과는 보존합니다.')
    record = dict(id=key, role=role, status='running', started_at=now(), request=request,
                  provider=provider, model=model, generation_config=config.get('generation', {}),
                  transport_version=config.get('transport_version'),
                  result_kind=mode, retry_epoch=state['retry_epoch'],
                  attempts=[], waits=[], attempt_count=0, billing_status='not_sent')
    with store.db:
        inserted = store.db.execute('INSERT OR IGNORE INTO calls VALUES(?,?,?,?)',
                                    (key, role, 'running', canonical(record))).rowcount
        store.db.execute('INSERT OR IGNORE INTO run_calls VALUES(?,?)', (ident, key))
        if not inserted:
            old = json.loads(store.db.execute('SELECT payload FROM calls WHERE id=?', (key,)).fetchone()[0])
            if old['status'] == 'complete':
                return old['result']
            # Cancelled before any send: resume can safely reclaim the same cache key.
            if old['status'] == 'cancelled' and not old.get('attempt_count'):
                inserted = store.db.execute("UPDATE calls SET status='running',payload=? WHERE id=? AND status='cancelled'",
                                            (canonical(record), key)).rowcount
            if not inserted:
                raise CallFailure('이 입력의 실패/중단 호출 기록을 보존했습니다. 명시적 재개가 필요합니다.',
                                  code=old.get('error_code', 'previous_call_unfinished'),
                                  billing_status=old.get('billing_status', 'unknown'))
    store.event(ident, 'api_started', role=role, call_id=key, provider=provider, model=model)
    owned = None
    started, last = time.monotonic(), 0

    def checkpoint(partial):
        nonlocal last
        stage = partial.get('stage')
        if stage in ('waiting', 'wait_finished') and record['waits'] and record['waits'][-1]['retry_at'] == partial['retry_at']:
            record['waits'][-1]['waited_seconds'] = partial.get('waited_seconds', 0)
        if stage not in ('attempt_started', 'attempt_finished', 'attempt_failed') and store.get(ident)['cancel_requested']:
            raise ProviderStop('cancelled', billing_status=record['billing_status'])
        if stage in ('before_send', 'attempt_started') and limit is not None:
            # User's cap includes physical retries, not just distinct logical inputs.
            used = sum(c.get('attempt_count', 0) for c in store.calls(ident))
            if used >= limit:
                raise ProviderStop('call_limit', billing_status=record['billing_status'])
        if stage == 'attempt_started':
            record['attempt_count'] = partial['attempt']
            record['billing_status'] = 'unknown'
            record['attempts'].append(dict(number=partial['attempt'], status='running', started_at=now(),
                                           input_token_estimate=partial.get('input_token_estimate')))
        elif stage in ('attempt_finished', 'attempt_failed'):
            detail = partial['detail']
            attempt = next((a for a in record['attempts'] if a['number'] == partial['attempt']), None)
            if attempt is not None:
                attempt.update(detail, ended_at=now())
            record['billing_status'] = detail.get('billing_status', 'unknown')
        elif stage == 'waiting':
            wait = dict(reason=partial['reason'], retry_at=partial['retry_at'])
            if not record['waits'] or record['waits'][-1]['retry_at'] != wait['retry_at'] or record['waits'][-1]['reason'] != wait['reason']:
                record['waits'].append(dict(**wait, started_at=now(), seconds=partial['wait_seconds'], waited_seconds=0))
                store.event(ident, 'api_waiting', role=role, call_id=key, **wait)
        if stage not in ('attempt_started', 'attempt_finished', 'attempt_failed') and time.monotonic() - last < 1:
            return
        last = time.monotonic()
        if stage:
            record['stage'] = stage
        else:
            record['partial'] = _response(partial, provider, model)
        store.db.execute('UPDATE calls SET payload=? WHERE id=?', (canonical(record), key))
        if on_partial is not None and partial.get('text'):
            on_partial(partial['text'])
        store.db.execute('UPDATE runs SET heartbeat=? WHERE id=?', (now(), ident))
        store.db.commit()

    try:
        checkpoint(dict(stage='before_create_client'))
        if client is None:
            owned = client = llm_provider.create_client(configuration=config)
        manages_attempts = getattr(client, 'provider', None) in ('gemini', 'openai') and hasattr(client, 'limiter')
        if not manages_attempts:
            checkpoint(dict(stage='attempt_started', attempt=1))
        raw = client.generate(request, checkpoint)
        record['response'] = response = _response(raw, provider, model)
        record['billing_status'] = 'response_received'
        if not manages_attempts:
            checkpoint(dict(stage='attempt_finished', attempt=1, detail=dict(status='response_received',
                            usage=response.get('usage', {}), billing_status='response_received')))
        if response['provider'] != provider or response['requested_model'] != model or not _model_matches(response.get('actual_model'), model, provider):
            raise ProviderStop('model_mismatch', billing_status='response_received')
        expected_stop = {'gemini': 'STOP', 'openai': 'completed'}.get(provider, 'end_turn')
        if response.get('stop_reason') != expected_stop or response.get('completion_status', 'complete') != 'complete':
            raise ProviderStop('incomplete_model_response', billing_status='response_received')
        if not response.get('usage_complete'):
            raise ProviderStop('incomplete_usage', billing_status='response_received')
        text = response.get('text', '').strip()
        if provider == 'claude' and text.startswith(chr(96) * 3 + 'json') and text.endswith(chr(96) * 3):
            text = text[7:-3].strip()
        try:
            result = json.loads(text, parse_constant=_reject_constant)
            if not isinstance(result, dict):
                raise ValueError('expected_object')
        except (ValueError, TypeError):
            raise ProviderStop('invalid_json', billing_status='response_received') from None
        record.update(result=result, status='complete')
    except Exception as exc:
        code = exc.code if isinstance(exc, ProviderStop) else 'transport_failed'
        billing = getattr(exc, 'billing_status', record['billing_status'])
        if billing == 'not_sent' and record['attempt_count']:
            billing = record['billing_status']  # A later local stop does not erase earlier attempts.
        record.update(status='cancelled' if code == 'cancelled' else 'failed', error=type(exc).__name__,
                      error_code=code, http_status=getattr(exc, 'status_code', None),
                      retry_at=getattr(exc, 'retry_at', None),
                      billing_status=billing)
    finally:
        record.update(ended_at=now(), elapsed_seconds=round(time.monotonic() - started, 3))
        record.pop('partial', None)
        store.db.execute('UPDATE calls SET status=?,payload=? WHERE id=?', (record['status'], canonical(record), key))
        store.db.commit()
        store.event(ident, 'api_finished', role=role, call_id=key, provider=provider, model=model,
                    status=record['status'], error_code=record.get('error_code'), retry_at=record.get('retry_at'),
                    attempt_count=record['attempt_count'], billing_status=record['billing_status'],
                    usage=record.get('response', {}).get('usage', {}), elapsed_seconds=record['elapsed_seconds'])
        if owned:
            try:
                owned.close()
            except Exception:
                pass  # Closing cannot erase an already received, persisted result.
    if record['status'] != 'complete':
        if record['error_code'] == 'call_limit':
            raise CallLimit('사용자가 지정한 실제 호출 상한에 도달했습니다. 저장 결과는 보존합니다.')
        raise CallFailure('외부 API 단계 중단: ' + record['error_code'] + '. 저장 기록을 확인한 뒤 재개하세요.',
                          code=record['error_code'], retry_at=record.get('retry_at'), billing_status=record['billing_status'])
    return record['result']
