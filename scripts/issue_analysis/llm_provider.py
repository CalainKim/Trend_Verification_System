"""Network-free public configuration and explicit-execution client factory.

Only create_client/generate may construct a transport. configuration never imports
an SDK, probes a model, or exposes credentials. Defaults are local operating caps,
not the limits of any Google account.
"""
import os
from pathlib import Path
import re

from trend_poc.client import ClaudeClient, MODEL as CLAUDE_MODEL

GEMINI_MODEL = 'gemini-4-hydrogen'
GEMINI_TRANSPORT_VERSION = 'gemini-generate-json-v4-model-blocks'
OPENAI_MODEL = 'gpt-5.4-mini-2026-03-17'
OPENAI_TRANSPORT_VERSION = 'openai-responses-json-v1'
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIMITS = dict(rpm=6, input_tpm=120000, rpd=500, concurrency=3,
                      max_retries=2, max_retry_wait_seconds=60)
_KEYS = {'ISSUE_ANALYSIS_PROVIDER', 'ISSUE_ANALYSIS_MODEL', 'GEMINI_API_KEY',
         'GOOGLE_API_KEY', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'ISSUE_ANALYSIS_PROJECT_SCOPE',
         'ISSUE_ANALYSIS_RATE_LIMIT_DB',
         'ISSUE_ANALYSIS_MAX_OUTPUT_TOKENS', 'ISSUE_ANALYSIS_THINKING_LEVEL',
         *('ISSUE_ANALYSIS_' + k.upper() for k in DEFAULT_LIMITS)}


def settings_directory(settings_root=None):
    return Path(settings_root or os.environ.get('REASONING_API_SETTINGS_ROOT') or ROOT)


def _settings(settings_root=None):
    values = {}
    path = settings_directory(settings_root) / '.env'
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            key, sep, value = line.strip().partition('=')
            if not sep or key.strip() not in _KEYS:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in '\"\'':
                value = value[1:-1]
            values[key.strip()] = value
    values.update({k: os.environ[k].strip() for k in _KEYS if k in os.environ})
    return values


def configuration(settings_root=None):
    """Return only provider/model/configured/limits; key presence is not API access."""
    values = _settings(settings_root)
    provider = values.get('ISSUE_ANALYSIS_PROVIDER', 'gemini').lower()
    if provider not in ('gemini', 'claude', 'openai'):
        raise ValueError('ISSUE_ANALYSIS_PROVIDER must be gemini, claude or openai')
    model = values.get('ISSUE_ANALYSIS_MODEL') or dict(gemini=GEMINI_MODEL, claude=CLAUDE_MODEL, openai=OPENAI_MODEL)[provider]
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,149}', model):
        raise ValueError('ISSUE_ANALYSIS_MODEL must be a model ID')
    limits = {}
    for name, default in DEFAULT_LIMITS.items():
        if provider == 'openai' and name == 'max_retries':
            default = 0
        try:
            value = int(values.get('ISSUE_ANALYSIS_' + name.upper(), default))
            if value < (0 if name == 'max_retries' else 1):
                raise ValueError
            if name == 'max_retries' and value > 5:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError('Invalid local limit: ' + name) from None
        limits[name] = value
    limits.update(scope='project', source=('local_operating_policy_not_provider_quota' if provider == 'openai'
                                        else 'local_operating_policy_not_google_quota'),
                  daily_reset_timezone='America/Los_Angeles')
    generation = {}
    if values.get('ISSUE_ANALYSIS_MAX_OUTPUT_TOKENS'):
        try:
            maximum = int(values['ISSUE_ANALYSIS_MAX_OUTPUT_TOKENS'])
            if not 1 <= maximum <= 65536:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError('Invalid output token limit') from None
        generation['max_output_tokens'] = maximum
    if values.get('ISSUE_ANALYSIS_THINKING_LEVEL'):
        level = values['ISSUE_ANALYSIS_THINKING_LEVEL'].lower()
        if level not in ('minimal', 'low', 'medium', 'high', 'xhigh') and not (provider == 'openai' and level == 'none'):
            raise ValueError('Invalid thinking level')
        generation['thinking_level'] = level
    configured = bool(dict(gemini=values.get('GOOGLE_API_KEY') or values.get('GEMINI_API_KEY'),
                           claude=values.get('ANTHROPIC_API_KEY'), openai=values.get('OPENAI_API_KEY'))[provider])
    return dict(provider=provider, model=model, configured=configured, limits=limits, generation=generation,
        transport_version=dict(gemini=GEMINI_TRANSPORT_VERSION, openai=OPENAI_TRANSPORT_VERSION,
                               claude='claude-legacy-v1')[provider])


def create_client(settings_root=None, configuration=None):
    """Create a generate(payload, checkpoint)/close transport without sending data."""
    config = configuration or globals()['configuration'](settings_root)
    if config['provider'] == 'gemini':
        from .gemini_transport import GeminiClient
        return GeminiClient(settings_root=settings_root, configuration=config)
    if config['provider'] == 'claude':
        client = ClaudeClient(settings_directory(settings_root))
        client.provider, client.model = 'claude', config['model']
        return client
    if config['provider'] == 'openai':
        from .openai_transport import OpenAIClient
        return OpenAIClient(settings_root=settings_root, configuration=config)
    raise ValueError('Unsupported LLM provider')
