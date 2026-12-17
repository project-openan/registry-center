// Copyright (c) 2026 Huawei Technologies Co., Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useState } from 'react'
import { AlertCircle, Plus, X } from 'lucide-react'
import { registerAgentCards } from '@/service/api.js'
import { buildRegistrationItem, registrationErrorMessage } from './registration.js'

const FIELD_CLASS =
    'w-full px-3.5 py-2.5 bg-zinc-50 dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 rounded-xl text-sm font-medium text-zinc-900 dark:text-white placeholder-zinc-400 focus:ring-2 focus:ring-blue-500/20 focus:border-blue-400 outline-none transition-all'
const LABEL_CLASS =
    'block text-xs font-black uppercase tracking-wider text-zinc-500 dark:text-zinc-400 mb-2'

const RegisterAgentModal = ({ onClose, onRegistered, api, t }) => {
    const [values, setValues] = useState({
        name: '',
        organization: '',
        description: '',
        version: '1.0.0',
        layer: 'service',
        interfaceUrl: '',
        protocolBinding: 'HTTP+JSON',
        skillName: '',
    })
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState('')

    const update = (field) => (event) => {
        setValues((current) => ({ ...current, [field]: event.target.value }))
    }

    const submit = async (event) => {
        event.preventDefault()
        setError('')
        let item
        try {
            item = buildRegistrationItem(values)
        } catch (validationError) {
            setError(validationError.message)
            return
        }
        setSubmitting(true)
        try {
            await registerAgentCards([item], api)
            onRegistered?.(item)
            onClose()
        } catch (requestError) {
            setError(registrationErrorMessage(requestError))
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="register-agent-title"
            className="fixed inset-0 z-[200] flex items-center justify-center p-6 bg-black/40 dark:bg-black/60 backdrop-blur-sm"
        >
            <form
                onSubmit={submit}
                className="bg-white dark:bg-zinc-950 w-full max-w-2xl rounded-2xl shadow-2xl border border-zinc-200 dark:border-zinc-800 overflow-hidden"
            >
                <div className="px-6 py-4 border-b border-zinc-100 dark:border-zinc-800 flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                        <div className="p-2 rounded-lg bg-blue-600 text-white shadow-sm">
                            <Plus size={16} />
                        </div>
                        <h3 id="register-agent-title" className="text-base font-black text-zinc-900 dark:text-white">
                            {t('registry.register_title')}
                        </h3>
                    </div>
                    <button
                        type="button"
                        onClick={onClose}
                        aria-label={t('registry.register_close')}
                        className="p-1.5 rounded-lg hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                    >
                        <X size={16} className="text-zinc-400" />
                    </button>
                </div>

                <div className="px-6 py-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                        <label htmlFor="register-name" className={LABEL_CLASS}>{t('registry.register_name')}</label>
                        <input id="register-name" required value={values.name} onChange={update('name')} className={FIELD_CLASS} placeholder="agent-name" />
                    </div>
                    <div>
                        <label htmlFor="register-org" className={LABEL_CLASS}>{t('registry.register_organization')}</label>
                        <input id="register-org" required value={values.organization} onChange={update('organization')} className={FIELD_CLASS} placeholder="organization" />
                    </div>
                    <div className="sm:col-span-2">
                        <label htmlFor="register-description" className={LABEL_CLASS}>{t('registry.register_description')}</label>
                        <input id="register-description" value={values.description} onChange={update('description')} className={FIELD_CLASS} />
                    </div>
                    <div>
                        <label htmlFor="register-version" className={LABEL_CLASS}>{t('registry.register_version')}</label>
                        <input id="register-version" value={values.version} onChange={update('version')} className={FIELD_CLASS} />
                    </div>
                    <div>
                        <label htmlFor="register-layer" className={LABEL_CLASS}>{t('registry.register_layer')}</label>
                        <select id="register-layer" value={values.layer} onChange={update('layer')} className={FIELD_CLASS}>
                            <option value="service">{t('registry.tab_service')}</option>
                            <option value="network">{t('registry.tab_network')}</option>
                            <option value="other">{t('registry.tab_other')}</option>
                        </select>
                    </div>
                    <div>
                        <label htmlFor="register-url" className={LABEL_CLASS}>{t('registry.register_interface_url')}</label>
                        <input id="register-url" required value={values.interfaceUrl} onChange={update('interfaceUrl')} className={FIELD_CLASS} placeholder="https://host:port/a2a" />
                    </div>
                    <div>
                        <label htmlFor="register-binding" className={LABEL_CLASS}>{t('registry.register_protocol_binding')}</label>
                        <input id="register-binding" value={values.protocolBinding} onChange={update('protocolBinding')} className={FIELD_CLASS} />
                    </div>
                    <div className="sm:col-span-2">
                        <label htmlFor="register-skill" className={LABEL_CLASS}>{t('registry.register_skill')}</label>
                        <input id="register-skill" value={values.skillName} onChange={update('skillName')} className={FIELD_CLASS} />
                    </div>
                    {error && (
                        <p role="alert" className="sm:col-span-2 flex items-start gap-2 text-sm text-red-600 dark:text-red-400">
                            <AlertCircle size={16} className="mt-0.5 shrink-0" />
                            {error}
                        </p>
                    )}
                </div>

                <div className="px-6 py-4 border-t border-zinc-100 dark:border-zinc-800 flex items-center justify-end gap-2.5">
                    <button
                        type="button"
                        onClick={onClose}
                        className="px-4 py-2 rounded-xl text-xs font-black text-zinc-500 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                    >
                        {t('registry.register_cancel')}
                    </button>
                    <button
                        type="submit"
                        disabled={submitting}
                        className="px-4 py-2 rounded-xl text-xs font-black bg-blue-600 hover:bg-blue-500 disabled:opacity-40 disabled:cursor-not-allowed text-white shadow-md shadow-blue-500/20 transition-colors inline-flex items-center gap-1.5"
                    >
                        <Plus size={13} />
                        {submitting ? t('registry.register_submitting') : t('registry.register_submit')}
                    </button>
                </div>
            </form>
        </div>
    )
}

export default RegisterAgentModal
