// Copyright (c) 2026 Huawei Technologies Co., Ltd.
// SPDX-License-Identifier: Apache-2.0
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {buildRegistrationItem, registrationErrorMessage} from '../src/components/registry_center/registration.js'

test('builds a layer-aware registration item with a dispatchable interface', () => {
    const item = buildRegistrationItem({
        name: 'fixture-agent',
        organization: 'Fixture Org',
        interfaceUrl: 'https://agents.example:8443/a2a',
        layer: 'network',
        skillName: 'Lookup',
    })
    assert.deepEqual(item.layer, 'network')
    assert.deepEqual(item.agentCard.provider, {organization: 'Fixture Org', url: 'https://agents.example:8443'})
    assert.deepEqual(item.agentCard.supportedInterfaces, [{url: 'https://agents.example:8443/a2a', protocolBinding: 'HTTP+JSON'}])
    assert.deepEqual(item.agentCard.capabilities, {})
    assert.equal(item.agentCard.skills[0].id, 'lookup')
    assert.equal(item.agentCard.skills[0].name, 'Lookup')
    assert.equal(item.agentCard.version, '1.0.0')
})

test('accepts an AgentCard with no optional skill and an unknown layer', () => {
    const item = buildRegistrationItem({name: 'minimal', organization: 'Org', interfaceUrl: 'http://127.0.0.1:9000'})
    assert.equal(item.agentCard.skills.length, 0)
    assert.equal(item.layer, 'unknown')
    assert.equal(item.agentCard.description, 'minimal agent')
})

test('rejects missing identity and non-http interface URLs', () => {
    assert.throws(() => buildRegistrationItem({organization: 'Org', interfaceUrl: 'https://x'}), /Agent name is required/)
    assert.throws(() => buildRegistrationItem({name: 'a', interfaceUrl: 'https://x'}), /Organization is required/)
    assert.throws(() => buildRegistrationItem({name: 'a', organization: 'Org', interfaceUrl: 'file:///tmp/a'}), /http/)
})

test('extracts displayable registration errors from the API shapes', () => {
    assert.equal(registrationErrorMessage({response: {data: {errors: {error: [{errorMessage: 'bad card'}]}}}}), 'bad card')
    assert.equal(registrationErrorMessage({response: {data: {message: 'duplicate'}}}), 'duplicate')
    assert.equal(registrationErrorMessage({message: 'network down'}), 'network down')
})
