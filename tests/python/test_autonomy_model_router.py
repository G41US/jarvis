import os
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))

from autonomy_model_router import AutonomyModelRouter, ModelRouteError


class FakeOllama:
    def __init__(self, content="local answer"):
        self.content = content
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": self.content}}


class ModelRouterTests(unittest.TestCase):
    def test_auto_prefers_existing_groq_provider(self):
        groq_create = Mock(return_value=Mock(choices=[Mock(message=Mock(content="cloud answer"))]))
        local = FakeOllama()
        router = AutonomyModelRouter({
            "groq_client": object(), "_groq_create": groq_create,
            "ollama": local, "GROQ_MODEL": "fast-model", "OLLAMA_MODEL": "local-model",
        }, environ={})
        self.assertEqual(router.complete([{"role": "user", "content": "hello"}]), "cloud answer")
        self.assertEqual(groq_create.call_args.kwargs["model"], "fast-model")
        self.assertEqual(local.calls, [])
        health = router.health()
        self.assertEqual(health["groq"]["calls"], 1)
        self.assertIsNotNone(health["groq"]["last_latency_ms"])
        self.assertNotIn("test-secret", str(router.status()))

    def test_auto_falls_back_to_local_when_groq_fails(self):
        def fail(**kwargs):
            raise RuntimeError("cloud unavailable")
        local = FakeOllama()
        router = AutonomyModelRouter({
            "groq_client": object(), "_groq_create": fail,
            "ollama": local, "OLLAMA_MODEL": "local-model",
        }, environ={})
        self.assertEqual(router.complete([{"role": "user", "content": "hello"}]), "local answer")
        self.assertEqual(local.calls[0]["model"], "local-model")

    def test_openai_compatible_provider_uses_configured_endpoint_and_model(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"choices": [{"message": {"content": "custom cloud"}}]}
        env = {
            "JARVIS_AUTONOMY_PROVIDER": "openai-compatible",
            "JARVIS_AUTONOMY_BASE_URL": "https://api.example.test/v1",
            "JARVIS_AUTONOMY_API_KEY": "test-secret",
            "JARVIS_AUTONOMY_MODEL": "reasoning-model",
            "JARVIS_AUTONOMY_MODEL_PLANNER": "planner-model",
            "JARVIS_AUTONOMY_FALLBACK": "none",
        }
        post = Mock(return_value=response)
        router = AutonomyModelRouter({}, environ=env, http_post=post)
        result = router.complete([{"role": "user", "content": "plan"}], task="planner")
        self.assertEqual(result, "custom cloud")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.example.test/v1/chat/completions")
        self.assertEqual(kwargs["json"]["model"], "planner-model")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-secret")

    def test_missing_provider_configuration_fails_cleanly(self):
        router = AutonomyModelRouter({}, environ={"JARVIS_AUTONOMY_PROVIDER": "openai-compatible", "JARVIS_AUTONOMY_FALLBACK": "none"})
        with self.assertRaises(ModelRouteError):
            router.complete([{"role": "user", "content": "hello"}])


if __name__ == "__main__":
    unittest.main()
