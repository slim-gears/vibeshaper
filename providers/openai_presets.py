"""Opt-in Chat Completions presets with fixed endpoints and separate credentials."""
import os
import urllib.request

from .base import ModelInfo, SettingDef
from .openai import OpenAIProvider


class _HostedProvider(OpenAIProvider):
    id = ''
    short_name = ''
    multiple = False
    order = 50

    def instance_names(self, values, index=0):
        return self.name, self.short_name

    def get_settings_schema(self):
        return [
            SettingDef('api_key', 'API key', 'secret', refreshes_models=True),
            SettingDef('key_fallback', 'When the key is empty', 'select', 'none',
                       options=(('none', 'Leave unconfigured'), ('env', f'Use {self.env}')),
                       refreshes_models=True),
        ]

    def _key(self, values):
        key = str(values.get('api_key') or '').strip()
        if not key and values.get('key_fallback') == 'env':
            key = os.environ.get(self.env, '').strip()
        return key

    def is_configured(self, values):
        return bool(self._key(values))

    def _base_url(self, values):
        return self.endpoint

    def _request(self, url, values, data=None):
        req = urllib.request.Request(url, data)
        for key, value in self._headers(values, json_body=data is not None).items():
            req.add_unredirected_header(key, value)
        return req

    def list_models(self, values, timeout=5.0):
        available = super().list_models(values, timeout)
        if not any(m.id == self.model for m in available):
            raise RuntimeError(f'{self.name} did not list {self.model} for this key.')
        return [ModelInfo(self.model, tools=True)]

    def generate(self, model, messages, values, options=None, on_chunk=None, stop_event=None, on_open=None, log=print):
        if model != self.model:
            raise ValueError(f'Select {self.model} for {self.name}.')
        if any(m.get('images') for m in messages):
            raise ValueError(f'The {self.name} preset does not accept images.')
        return super().generate(model, messages, values, options, on_chunk, stop_event, on_open, log)


class CheaperInferenceProvider(_HostedProvider):
    id = 'cheaperinference'
    name = 'Cheaper Inference'
    endpoint = 'https://api.cheaperinference.com/v1'
    env = 'CHEAPER_INFERENCE_API_KEY'
    model = 'deepseek-v4.1-flash'


class FreeAIProvider(_HostedProvider):
    id = 'freeai'
    name = 'FreeAI'
    endpoint = 'https://www.freeai.com/api/v1'
    env = 'FREEAI_API_KEY'
    model = 'auto/coding:free'
