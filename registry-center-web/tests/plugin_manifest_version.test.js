// Copyright (c) 2026 Huawei Technologies Co., Ltd.
// SPDX-License-Identifier: Apache-2.0
import {test} from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

test('plugin manifest version matches package and lockfile versions', () => {
    const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'))
    const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8'))
    const manifest = fs.readFileSync(path.join(root, 'plugin.manifest.js'), 'utf8')
    const match = manifest.match(/version:\s*'([^']+)'/)
    assert.ok(match, 'plugin.manifest.js declares a version')
    assert.equal(match[1], pkg.version)
    assert.equal(lock.version, pkg.version)
    assert.equal(lock.packages[''].version, pkg.version)
})
