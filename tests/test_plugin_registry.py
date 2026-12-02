# Copyright (c) 2026 Huawei Technologies Co., Ltd.
# All Rights Reserved.
#
# SPDX-License-Identifier: Apache-2.0

"""PluginRegistry: registration lookup, cached instantiation, and the two
decorator forms plugins use to register themselves."""

import pytest

from common.plugin_framework.registry import PluginRegistry

pytestmark = pytest.mark.unit


class FakePlugin:
    built = []

    def __init__(self, config):
        self.config = config
        FakePlugin.built.append(config)


@pytest.fixture(autouse=True)
def reset_built():
    FakePlugin.built = []
    yield
    FakePlugin.built = []


def test_get_provider_returns_registered_class():
    registry = PluginRegistry()
    registry.register('fake', FakePlugin)
    assert registry.get_provider('fake') is FakePlugin


def test_unknown_key_raises_key_error():
    registry = PluginRegistry()
    with pytest.raises(KeyError):
        registry.get_provider('missing')


def test_create_instance_builds_provider_with_config():
    registry = PluginRegistry()
    registry.register('fake', FakePlugin)
    instance = registry.create_instance('fake', {'size': 3})
    assert isinstance(instance, FakePlugin)
    assert instance.config == {'size': 3}
    assert FakePlugin.built == [{'size': 3}]


def test_get_or_create_instance_is_cached_per_key():
    registry = PluginRegistry()
    registry.register('fake', FakePlugin)
    cache = {}
    first = registry.get_or_create_instance('fake', {'a': 1}, cache)
    second = registry.get_or_create_instance('fake', {'a': 1}, cache)
    assert first is second
    assert FakePlugin.built == [{'a': 1}]  # built exactly once


def test_get_or_create_instance_respects_separate_caches():
    registry = PluginRegistry()
    registry.register('fake', FakePlugin)
    one = registry.get_or_create_instance('fake', {}, {})
    two = registry.get_or_create_instance('fake', {}, {})
    assert one is not two


def test_register_decorator_registers_under_every_key():
    registry = PluginRegistry()

    @registry.register_decorator('k1', 'k2')
    class Decorated(FakePlugin):
        pass

    assert registry.get_provider('k1') is Decorated
    assert registry.get_provider('k2') is Decorated


def test_make_decorator_accepts_a_single_list_of_keys():
    registry = PluginRegistry()
    register = registry.make_decorator()

    @register(['a', 'b'])
    class Decorated(FakePlugin):
        pass

    assert registry.get_provider('a') is Decorated
    assert registry.get_provider('b') is Decorated


def test_make_decorator_accepts_vararg_keys():
    registry = PluginRegistry()
    register = registry.make_decorator()

    @register('x', 'y')
    class Decorated(FakePlugin):
        pass

    assert registry.get_provider('x') is Decorated
    assert registry.get_provider('y') is Decorated
