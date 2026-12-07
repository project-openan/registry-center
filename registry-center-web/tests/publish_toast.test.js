// SPDX-FileCopyrightText: Copyright contributors to the OpenAN project
// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import React from 'react'
import { act, create } from 'react-test-renderer'

// Regression for #107: the publish toast must actually mount. Unlike the other
// component tests, this one keeps framer-motion's real AnimatePresence (which
// renders only children that pass React.isValidElement) and gives createPortal a
// real portal object, so a portal placed inside AnimatePresence is dropped here
// exactly as it is in the browser.
const mocks = {
    '@/service/api.js': `
        export let cards = [];
        export let publishFails = false;
        export const setCards = value => { cards = value };
        export const setPublishFails = value => { publishFails = value };
        export const getAgentCardsManage = async () => ({ agentCards: cards });
        export const getAgentsHealth = async () => ({});
        export const publishAgentCard = async () => {
            if (publishFails) throw new Error('publish refused');
        };
        export const getAgentReviewStatus = async () => ({ status: 'registered', history: [] });
    `,
    '@/hooks/use_health_polling.js': `
        const result = { data: { config: {}, agents: [] } };  // stable, like the real hook's state
        export const useHealthPolling = () => result;
    `,
    'react-dom': `
        // The object React's createPortal builds, aimed at a container shaped
        // like react-test-renderer's own, so the renderer can mount into it.
        const container = { children: [], tag: 'CONTAINER', createNodeMock: () => null };
        export const createPortal = children => ({
            $$typeof: Symbol.for('react.portal'), key: null, children,
            containerInfo: container, implementation: null,
        });
    `,
    'react-i18next': 'export const useTranslation = () => ({ t: key => key });',
    'framer-motion': `
        export { AnimatePresence } from 'framer-motion?real';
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
            builder.onResolve({ filter: /^framer-motion\?real$/ }, () => ({ path: 'framer-motion', external: true }))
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
const text = node => typeof node === 'string' ? node : (node.children || []).map(text).join('')
const buttons = (tree, label) => tree.findAllByType('button').filter(node => text(node) === label)
const toasts = tree => tree.findAll(node => typeof node.props?.className === 'string'
    && node.props.className.includes('animate-toast'))

async function publishOnce(t, { fails }) {
    registry.setCards([{
        name: 'Agent', provider: { organization: 'Org' }, publishStatus: 'registered',
        description: 'Test agent', version: '1', skills: [],
    }])
    registry.setPublishFails(fails)
    const previousDocument = globalThis.document
    globalThis.document = { body: {} }
    t.after(() => {
        if (previousDocument === undefined) delete globalThis.document
        else globalThis.document = previousDocument
    })
    let renderer
    await act(async () => { renderer = create(React.createElement(registry.default, { api: 'injected-api' })) })
    t.after(() => act(() => renderer.unmount()))
    const tree = renderer.root
    assert.equal(toasts(tree).length, 0, 'no toast before publishing')
    await act(async () => buttons(tree, 'registry.action_publish')[0].props.onClick())
    await act(async () => tree.findByType('textarea').props.onChange({ target: { value: 'approved' } }))
    await act(async () => buttons(tree, 'registry.review_confirm')[0].props.onClick())
    return toasts(tree)
}

test('a successful publish mounts the success toast', async t => {
    const shown = await publishOnce(t, { fails: false })
    assert.equal(shown.length, 1, 'the toast must be rendered, not dropped by AnimatePresence')
    assert.ok(text(shown[0]).includes('toast.publish_success'))
    assert.ok(shown[0].props.className.includes('bg-emerald-500'))
})

test('a failed publish mounts the error toast', async t => {
    const shown = await publishOnce(t, { fails: true })
    assert.equal(shown.length, 1, 'the toast must be rendered, not dropped by AnimatePresence')
    assert.ok(text(shown[0]).includes('toast.publish_failed'))
    assert.ok(shown[0].props.className.includes('bg-red-500'))
})
