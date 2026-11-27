from datetime import date
import unittest

from ai_neo.model_pricing import reference_pricing, text_token_rates, ROUTER_ENDPOINT


class ReferencePricingTests(unittest.TestCase):
    def test_openrouter_context_tiers_and_manual_overrides(self):
        for name, boundaries in (
            ('qwen/qwen3.7-flash', ((31999, (.03, .13)), (32000, (.10, .40)),
                                   (255999, (.10, .40)), (256000, (.20, .80)))),
            ('anthropic/claude-haiku-5.5', ((99999, (.10, .50)), (100000, (.50, 2.50)))),
        ):
            price = reference_pricing(ROUTER_ENDPOINT, name)
            model = dict(base_url=ROUTER_ENDPOINT, model_name=name, pricing_source=price['source'],
                         pricing_checked_at=price['checked_at'], input_cost_per_million=price['input_cost'],
                         output_cost_per_million=price['output_cost'])
            for tokens, rates in boundaries:
                self.assertEqual(text_token_rates(model, tokens), rates)
            self.assertEqual(text_token_rates(model | dict(pricing_source='manual'), 500000),
                             (price['input_cost'], price['output_cost']))
            self.assertEqual(text_token_rates(model | dict(base_url='https://proxy.test'), 500000),
                             (price['input_cost'], price['output_cost']))
        self.assertEqual(text_token_rates({'base_url': None}, 80000), (0, 0))

    def test_cheaper_gemini_standard_prices_and_retired_ids(self):
        google = 'https://generativelanguage.googleapis.com/v1beta/openai'
        for model, rates in (('gemini-2.5-flash-lite', (.1, .4)), ('gemini-3.1-flash-lite', (.25, 1.5))):
            price = reference_pricing(google, model)
            self.assertEqual((price['input_cost'], price['output_cost']), rates)
            self.assertEqual(price['checked_at'], '2026-11-17')
        for model in ('gemini-2.0-flash-lite', 'gemini-2.5-flash-lite-preview-09-2025', 'gemini-3.1-flash-lite-preview'):
            self.assertIsNone(reference_pricing(google, model))

    def test_provider_and_model_must_match_exactly(self):
        google = 'https://generativelanguage.googleapis.com/v1beta/openai'
        self.assertEqual(reference_pricing(google + '/', 'gemini-3.5-flash-lite')['output_cost'], 2.5)
        for endpoint, model, modality in (
            ('https://proxy.example/v1', 'gemini-3.5-flash-lite', 'text'),
            (google + '.example', 'gemini-3.5-flash-lite', 'text'),
            (google, 'gemini-3.5-flash-lite', 'image'),
            (google, 'unknown-model', 'text'),
            ('https://api.test/v1', 'openrouter/free', 'text'),
            ('https://openrouter.ai/api/v1', 'unverified:free', 'text'),
            ('https://proxy.example/v1', 'qwen/qwen3-30b-a3b-instruct-2507', 'text'),
            ('https://openrouter.ai/api/v1', 'qwen/qwen3-30b-a3b-instruct-2507', 'image'),
            ('https://openrouter.ai/api/v1', 'qwen/qwen3-30b-a3b-instruct-2507:free', 'text'),
        ):
            with self.subTest(endpoint=endpoint, model=model, modality=modality):
                self.assertIsNone(reference_pricing(endpoint, model, modality))

    def test_google_promotion_expiration(self):
        args = ('https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.8-flash')
        before = reference_pricing(*args, today=date(2026, 12, 31))
        after = reference_pricing(*args, today=date(2027, 1, 1))
        self.assertEqual((before['input_cost'], before['output_cost']), (.75, 3.75))
        self.assertEqual((after['input_cost'], after['output_cost']), (1.5, 7.5))
