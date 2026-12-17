// SPDX-FileCopyrightText: Copyright contributors to the OpenAN project
// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import React from 'react'
import { act, create } from 'react-test-renderer'

// Regression for #107: the publish toast must actually mount, and leave again.
// Unlike the other component tests, this one keeps framer-motion's real
// AnimatePresence (which renders only children that pass React.isValidElement)
// and gives createPortal a real portal object, so a portal placed inside
// AnimatePresence is dropped here exactly as it is in the browser. motion.div is
// replaced by a stand-in that keeps motion's side of the exit contract: while
// AnimatePresence marks it as no longer present it stays mounted and queues its
// safeToRemove callback, which the tests call to finish the exit animation.
const mocks = {
    '@/service/api.js': `
        export let cards = [];
        export let publishFails = false;
        export const setCards = value => { cards = value };
        export const setPublishFails = value => { publishFails = value };
        export const getAgentCardsManage = async () => ({ agentCards: cards });
        export const getAgentsHealth = async () => ({});
        export const getOperationLogs = async () => ({ operationLogs: [] });
        export const registerAgentCards = async () => ({ results: [] });
        export const reviewAgentCard = async () => {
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
        import { createElement, useEffect } from 'react';
        import { usePresence } from 'framer-motion?real';
        export { AnimatePresence } from 'framer-motion?real';
        export const pendingExits = [];
        const MotionDiv = ({ initial, animate, exit, children, ...props }) => {
            const [isPresent, safeToRemove] = usePresence();
            useEffect(() => {
                if (!isPresent) pendingExits.push(safeToRemove);
            }, [isPresent, safeToRemove]);
            return createElement('div', { ...props, 'data-exiting': !isPresent }, children);
        };
        export const motion = { div: MotionDiv };
    `,
    './agentcard_visualization/index.jsx': 'export default () => null;',
    './code_inspector/index.jsx': 'export default () => null;',
    '../heartbeat_monitor/index.jsx': 'export default () => null;',
}
const root = fileURLToPath(new URL('../', import.meta.url))
const { outputFiles } = await build({
    stdin: {
        contents: `export { default } from './src/components/registry_center/index.jsx';
            export * from '@/service/api.js';
            export { pendingExits } from 'framer-motion';`,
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
const toasts = tree => tree.findAll(node => node.type === 'div'
    && typeof node.props.className === 'string' && node.props.className.includes('animate-toast'))
const finishExitAnimations = () => act(async () => {
    registry.pendingExits.splice(0).forEach(safeToRemove => safeToRemove())
})

async function publishOnce(t, { fails }) {
    registry.setCards([{
        name: 'Agent', provider: { organization: 'Org' }, publishStatus: 'registered',
        description: 'Test agent', version: '1', skills: [],
    }])
    registry.setPublishFails(fails)
    registry.pendingExits.length = 0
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
    return tree
}

// A toast that is leaving must stay mounted for its exit animation and only
// unmount once that animation reports it has finished.
async function assertExitsThroughAnimatePresence(tree) {
    const leaving = toasts(tree)
    assert.equal(leaving.length, 1, 'the toast must stay mounted while its exit animation runs')
    assert.equal(leaving[0].props['data-exiting'], true, 'AnimatePresence must mark the toast as exiting')
    assert.equal(registry.pendingExits.length, 1, 'the exit must wait for the animation to finish')
    await finishExitAnimations()
    assert.equal(toasts(tree).length, 0, 'the toast must unmount once its exit animation finishes')
}

test('a successful publish mounts the success toast', async t => {
    const shown = toasts(await publishOnce(t, { fails: false }))
    assert.equal(shown.length, 1, 'the toast must be rendered, not dropped by AnimatePresence')
    assert.ok(text(shown[0]).includes('toast.publish_success'))
    assert.ok(shown[0].props.className.includes('bg-emerald-500'))
    assert.equal(shown[0].props['data-exiting'], false)
})

test('a failed publish mounts the error toast', async t => {
    const shown = toasts(await publishOnce(t, { fails: true }))
    assert.equal(shown.length, 1, 'the toast must be rendered, not dropped by AnimatePresence')
    assert.ok(text(shown[0]).includes('toast.publish_failed'))
    assert.ok(shown[0].props.className.includes('bg-red-500'))
    assert.equal(shown[0].props['data-exiting'], false)
})

test('dismissing the toast runs its exit animation and then unmounts it', async t => {
    const tree = await publishOnce(t, { fails: false })
    await act(async () => toasts(tree)[0].findByType('button').props.onClick())
    await assertExitsThroughAnimatePresence(tree)
})

test('the toast hides itself after 3.2 seconds', async t => {
    t.mock.timers.enable({ apis: ['setTimeout'] })
    const tree = await publishOnce(t, { fails: false })
    await act(async () => t.mock.timers.tick(3199))
    assert.equal(toasts(tree).length, 1)
    assert.equal(toasts(tree)[0].props['data-exiting'], false, 'the toast must not start leaving early')
    await act(async () => t.mock.timers.tick(1))
    await assertExitsThroughAnimatePresence(tree)
})
