// Copyright (c) 2026 Huawei Technologies Co., Ltd.
// SPDX-License-Identifier: Apache-2.0

// Build the layer-aware registration item submitted by the management form.
// The backend validates the resulting AgentCard; the form only assembles the
// fields it collects and rejects values it can check locally.
export function buildRegistrationItem(values = {}) {
    const name = String(values.name || '').trim()
    const organization = String(values.organization || '').trim()
    const interfaceUrl = String(values.interfaceUrl || '').trim()
    if (!name) throw new Error('Agent name is required')
    if (!organization) throw new Error('Organization is required')
    if (!/^https?:\/\//i.test(interfaceUrl)) {
        throw new Error('Interface URL must start with http:// or https://')
    }

    let providerUrl = 'https://example.invalid/'
    try {
        providerUrl = new URL(interfaceUrl).origin
    } catch (_e) {
        throw new Error('Interface URL is not a valid URL')
    }

    const protocolBinding = String(values.protocolBinding || '').trim() || 'HTTP+JSON'
    const description = String(values.description || '').trim() || `${name} agent`
    const skillName = String(values.skillName || '').trim()
    const skillSlug = skillName
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
    const skills = skillName
        ? [{ id: skillSlug || 'general', name: skillName, description, tags: [] }]
        : []

    return {
        agentCard: {
            name,
            description,
            version: String(values.version || '').trim() || '1.0.0',
            provider: { organization, url: providerUrl },
            capabilities: {},
            supportedInterfaces: [{ url: interfaceUrl, protocolBinding }],
            defaultInputModes: ['text'],
            defaultOutputModes: ['text'],
            skills,
        },
        layer: String(values.layer || '').trim() || 'unknown',
    }
}

export function registrationErrorMessage(error) {
    const data = error?.response?.data
    return (
        data?.errors?.error?.[0]?.errorMessage ||
        data?.message ||
        data?.detail ||
        error?.message ||
        'Registration failed'
    )
}
