// SPDX-FileCopyrightText: Copyright contributors to the OpenAN project
// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import React from 'react'
import { act, create } from 'react-test-renderer'

// The registry view offers the same review actions as the CLI, and only the
// ones the review status allows: publish and reject for a pending card,
// unpublish and deprecate for a published one, deprecate for a rejected one
// and none for a deprecated card.
const mocks = {
    '@/service/api.js': `
        export let cards = [];
        export const calls = [];
        export const setCards = value => { cards = value };
export const getAgentCardsManage = async () => ({ agentCards: cards });
export const getAgentsHealth = async () => ({});
export const getOperationLogs = async () => ({ operationLogs: [] });
export const registerAgentCards = async () => ({ results: [] });
export const reviewAgentCard = async (...args) => { calls.push(args); };
        export const getAgentReviewStatus = async () => ({ status: 'registered', history: [] });
    `,
    '@/hooks/use_health_polling.js': `
        const result = { data: { config: {}, agents: [] } };  // stable, like the real hook's state
        export const useHealthPolling = () => result;
    `,
    'react-dom': 'export const createPortal = children => children;',
    'react-i18next': 'export const useTranslation = () => ({ t: key => key });',
    'framer-motion': `
        export { Fragment as AnimatePresence } from 'react';
        export const motion = { div: 'div' };
    `,
    './agentcard_visualization/index.jsx': 'export default () => null;',
    './code_inspector/index.jsx': 'export default () => null;',
    '../heartbeat_monitor/index.jsx': 'export default () => null;',
}
const root = fileURLToPath(new URL('../', import.meta.url))
const { outputFiles } = await build({
    stdin: {
        contents: `export { default } from './src/components/registry_center/index.jsx';
            export * from '@/service/api.js';`,
        resolveDir: root,
    },
    bundle: true, write: false, platform: 'node', format: 'cjs',
    jsx: 'automatic', packages: 'external',
    plugins: [{
        name: 'registry-test-boundaries',
        setup(builder) {
            builder.onResolve({ filter: /.*/ }, ({ path }) =>
                Object.hasOwn(mocks, path) ? { path, namespace: 'mock' } : undefined)
            builder.onLoad({ filter: /.*/, namespace: 'mock' }, ({ path }) => ({ contents: mocks[path], resolveDir: root }))
        },
    }],
})
const loaded = { exports: {} }
new Function('require', 'module', 'exports', outputFiles[0].text)(
    createRequire(import.meta.url), loaded, loaded.exports,
)
const registry = loaded.exports
const fixture = (name, publishStatus) => ({
    name, provider: { organization: 'Org' }, publishStatus,
    description: 'Test agent', version: '1', skills: [],
})
const text = node => typeof node === 'string' ? node : (node.children || []).map(text).join('')
const buttons = (tree, label) => tree.findAllByType('button').filter(node => text(node) === label)
const rowFor = (tree, name) => tree.findAllByType('tr').find(row =>
    row.findAllByType('td').some(cell => text(cell).includes(name)))
const reviewActionsOf = (tree, name) => rowFor(tree, name).findAllByType('button').map(text)
    .filter(label => label.startsWith('registry.action_') && label !== 'registry.action_view')

async function mount(t, cards) {
    registry.setCards(cards)
    registry.calls.length = 0
    // The portal boundary returns its children; no actual DOM is accessed.
    const previousDocument = globalThis.document
    globalThis.document = { body: {} }
    t.after(() => {
        if (previousDocument === undefined) delete globalThis.document
        else globalThis.document = previousDocument
    })
    t.mock.method(globalThis, 'setTimeout', () => 0)
    let renderer
    await act(async () => { renderer = create(React.createElement(registry.default, { api: 'injected-api' })) })
    t.after(() => act(() => renderer.unmount()))
    return renderer.root
}

test('each review status offers the actions the state machine allows', async t => {
    const tree = await mount(t, [
        fixture('Pending', 'registered'), fixture('Live', 'published'),
        fixture('Declined', 'rejected'), fixture('Retired', 'deprecated'),
    ])

    assert.deepEqual(reviewActionsOf(tree, 'Pending'),
        ['registry.action_publish', 'registry.action_reject', 'registry.action_deprecate'])
    assert.deepEqual(reviewActionsOf(tree, 'Live'), ['registry.action_unpublish', 'registry.action_deprecate'])
    assert.deepEqual(reviewActionsOf(tree, 'Declined'), ['registry.action_deprecate'])
    assert.deepEqual(reviewActionsOf(tree, 'Retired'), [])
})

test('rejecting a pending card sends the action and the trimmed remark', async t => {
    const tree = await mount(t, [fixture('Pending', 'registered')])

    await act(async () => buttons(rowFor(tree, 'Pending'), 'registry.action_reject')[0].props.onClick())
    assert.equal(buttons(tree, 'registry.review_confirm_reject').length, 1)
    assert.equal(buttons(tree, 'registry.review_confirm_reject')[0].props.disabled, true, 'the remark is required')
    await act(async () => tree.findByType('textarea').props.onChange({ target: { value: '  not as described  ' } }))
    await act(async () => buttons(tree, 'registry.review_confirm_reject')[0].props.onClick())

    assert.deepEqual(registry.calls, [['Org', 'Pending', 'reject', 'not as described', 'injected-api']])
})

test('unpublishing a published card sends the unpublish action', async t => {
    const tree = await mount(t, [fixture('Live', 'published')])

    await act(async () => buttons(rowFor(tree, 'Live'), 'registry.action_unpublish')[0].props.onClick())
    await act(async () => tree.findByType('textarea').props.onChange({ target: { value: 'needs another review' } }))
    await act(async () => buttons(tree, 'registry.review_confirm_unpublish')[0].props.onClick())

    assert.deepEqual(registry.calls, [['Org', 'Live', 'unpublish', 'needs another review', 'injected-api']])
})
