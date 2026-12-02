from django.test import SimpleTestCase

from support.llm import CircuitBreaker, LLMUnavailable, ResilientModel

OUTAGE = "503 UNAVAILABLE. This model is currently experiencing high demand."


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Stub:
    def __init__(self, *items):
        self.items = list(items)
        self.calls = 0

    def invoke(self, messages, **kwargs):
        self.calls += 1
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, Exception):
            raise item
        return item

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema, **kwargs):
        return self


class BreakerTests(SimpleTestCase):
    def test_opens_after_threshold_and_allows_a_trial_after_cooldown(self):
        clock = Clock()
        breaker = CircuitBreaker(threshold=2, cooldown=30, clock=clock)
        breaker.record_failure()
        self.assertTrue(breaker.allow())
        breaker.record_failure()
        self.assertFalse(breaker.allow())            # খোলা
        clock.now = 29
        self.assertFalse(breaker.allow())
        clock.now = 31
        self.assertTrue(breaker.allow())             # পরীক্ষামূলক call
        breaker.record_success()
        self.assertTrue(breaker.allow())

    def test_a_failed_trial_reopens_the_circuit(self):
        clock = Clock()
        breaker = CircuitBreaker(threshold=1, cooldown=10, clock=clock)
        breaker.record_failure()
        clock.now = 11
        self.assertTrue(breaker.allow())
        breaker.record_failure()
        self.assertFalse(breaker.allow())


class ResilientModelTests(SimpleTestCase):
    def model(self, primary, fallback=None, **kwargs):
        return ResilientModel(primary, fallback, CircuitBreaker(clock=Clock(), **kwargs))

    def test_primary_success_never_touches_the_fallback(self):
        primary, fallback = Stub("ok"), Stub("fb")
        self.assertEqual(self.model(primary, fallback).invoke([]), "ok")
        self.assertEqual(fallback.calls, 0)

    def test_outage_uses_the_fallback(self):
        primary, fallback = Stub(RuntimeError(OUTAGE)), Stub("fb")
        self.assertEqual(self.model(primary, fallback).invoke([]), "fb")

    def test_other_errors_are_not_hidden_by_the_fallback(self):
        primary, fallback = Stub(RuntimeError("400 INVALID_ARGUMENT")), Stub("fb")
        with self.assertRaises(RuntimeError):
            self.model(primary, fallback).invoke([])
        self.assertEqual(fallback.calls, 0)

    def test_open_circuit_skips_the_primary_entirely(self):
        primary, fallback = Stub(RuntimeError(OUTAGE)), Stub("fb")
        model = self.model(primary, fallback, threshold=2)
        model.invoke([])
        model.invoke([])                              # এখন খোলা
        before = primary.calls
        self.assertEqual(model.invoke([]), "fb")
        self.assertEqual(primary.calls, before)       # প্রধান model-কে ডাকাই হয়নি

    def test_open_circuit_without_fallback_fails_fast(self):
        primary = Stub(RuntimeError(OUTAGE))
        model = self.model(primary, None, threshold=1)
        with self.assertRaises(RuntimeError):
            model.invoke([])                          # প্রথমবার আসল ত্রুটি
        before = primary.calls
        with self.assertRaises(LLMUnavailable):
            model.invoke([])                          # তারপর সাথে সাথে, অপেক্ষা ছাড়া
        self.assertEqual(primary.calls, before)

    def test_derived_models_share_the_breaker_and_keep_the_fallback(self):
        base = self.model(Stub("p"), Stub("f"))
        for derived in (base.bind_tools([]), base.with_structured_output(dict, include_raw=True)):
            self.assertIs(derived.breaker, base.breaker)
            self.assertIsNotNone(derived.fallback)