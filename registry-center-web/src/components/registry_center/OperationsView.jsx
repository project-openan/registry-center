// Copyright (c) 2026 Huawei Technologies Co., Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useState } from 'react'
import { Activity, CheckCircle2, Clock, RefreshCw, ScrollText, XCircle } from 'lucide-react'
import { getOperationLogs } from '@/service/api.js'

const STATUS_KEYS = ['published', 'registered', 'rejected', 'deprecated']

const formatTimestamp = (value) => {
    if (!value) return '-'
    const date = new Date(value)
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString()
}

const MetricCard = ({ icon: Icon, label, value, tone }) => (
    <div className="rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 flex items-center gap-4">
        <div className={`w-11 h-11 rounded-xl grid place-items-center shrink-0 ${tone}`}>
            <Icon size={21} />
        </div>
        <div className="min-w-0">
            <div className="text-2xl font-black tabular-nums text-zinc-900 dark:text-white">{value}</div>
            <div className="text-xs font-bold text-zinc-500 dark:text-zinc-400 mt-0.5 truncate">{label}</div>
        </div>
    </div>
)

const OperationsView = ({ api, agents, statusCounts, t }) => {
    const [logs, setLogs] = useState([])
    const [loading, setLoading] = useState(true)
    const [failed, setFailed] = useState(false)

    const loadLogs = useCallback(async () => {
        setLoading(true)
        setFailed(false)
        try {
            const response = await getOperationLogs(200, api)
            setLogs(response?.operationLogs || [])
        } catch (_e) {
            setFailed(true)
            setLogs([])
        } finally {
            setLoading(false)
        }
    }, [api])

    useEffect(() => {
        loadLogs()
    }, [loadLogs])

    const counts = STATUS_KEYS.reduce((acc, status) => {
        const fromResponse = Number(statusCounts?.[status])
        acc[status] = Number.isFinite(fromResponse)
            ? fromResponse
            : (agents || []).filter((agent) => (agent.publishStatus || 'published') === status).length
        return acc
    }, {})
    const total = STATUS_KEYS.reduce((sum, status) => sum + counts[status], 0)
    const newestFirst = [...logs].reverse()

    return (
        <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar space-y-6">
            <section>
                <div className="flex items-center justify-between mb-3">
                    <h2 className="text-sm font-black uppercase tracking-wider text-zinc-500 dark:text-zinc-400 flex items-center gap-2">
                        <Activity size={15} />
                        {t('registry.ops_metrics_title')}
                    </h2>
                </div>
                <div className="grid grid-cols-2 xl:grid-cols-5 gap-3">
                    <MetricCard icon={Activity} label={t('registry.ops_total')} value={total} tone="bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400" />
                    <MetricCard icon={CheckCircle2} label={t('registry.status_published')} value={counts.published} tone="bg-emerald-100 text-emerald-600 dark:bg-emerald-900/30 dark:text-emerald-400" />
                    <MetricCard icon={Clock} label={t('registry.status_registered')} value={counts.registered} tone="bg-amber-100 text-amber-600 dark:bg-amber-900/30 dark:text-amber-400" />
                    <MetricCard icon={XCircle} label={t('registry.status_rejected')} value={counts.rejected} tone="bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400" />
                    <MetricCard icon={ScrollText} label={t('registry.status_deprecated')} value={counts.deprecated} tone="bg-zinc-200 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300" />
                </div>
            </section>

            <section>
                <div className="flex items-center justify-between mb-3">
                    <h2 className="text-sm font-black uppercase tracking-wider text-zinc-500 dark:text-zinc-400 flex items-center gap-2">
                        <ScrollText size={15} />
                        {t('registry.ops_logs_title')}
                    </h2>
                    <button
                        type="button"
                        onClick={loadLogs}
                        disabled={loading}
                        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200 dark:hover:bg-zinc-700 disabled:opacity-50 transition-colors"
                    >
                        <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
                        {t('registry.ops_refresh')}
                    </button>
                </div>

                {failed ? (
                    <p role="alert" className="rounded-xl border border-red-500/20 bg-red-500/10 p-4 text-sm text-red-600 dark:text-red-400">
                        {t('registry.ops_logs_failed')}
                    </p>
                ) : loading && logs.length === 0 ? (
                    <p className="rounded-xl border border-zinc-200 dark:border-zinc-800 p-6 text-sm text-zinc-400">
                        {t('registry.ops_logs_loading')}
                    </p>
                ) : newestFirst.length === 0 ? (
                    <p className="rounded-xl border border-zinc-200 dark:border-zinc-800 p-6 text-sm text-zinc-400">
                        {t('registry.ops_logs_empty')}
                    </p>
                ) : (
                    <div className="overflow-x-auto rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900">
                        <table className="w-full text-left text-xs">
                            <thead className="border-b border-zinc-200 dark:border-zinc-800 text-[10px] uppercase tracking-wider text-zinc-400">
                                <tr>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_time')}</th>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_action')}</th>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_agent')}</th>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_transition')}</th>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_operator')}</th>
                                    <th className="px-4 py-3 font-black">{t('registry.ops_col_remark')}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {newestFirst.map((entry, index) => (
                                    <tr key={`${entry.timestamp || 'log'}-${index}`} className="border-b border-zinc-100 dark:border-zinc-800/60 last:border-0 align-top">
                                        <td className="px-4 py-3 whitespace-nowrap text-zinc-500 dark:text-zinc-400">{formatTimestamp(entry.timestamp)}</td>
                                        <td className="px-4 py-3 font-bold text-zinc-900 dark:text-white whitespace-nowrap">
                                            {t(`registry.ops_action_${entry.action}`, { defaultValue: entry.action || '-' })}
                                        </td>
                                        <td className="px-4 py-3 text-zinc-700 dark:text-zinc-300">
                                            <div className="font-bold">{entry.agent_name || '-'}</div>
                                            <div className="text-[10px] text-zinc-400">{entry.organization || ''}</div>
                                        </td>
                                        <td className="px-4 py-3 whitespace-nowrap text-zinc-500 dark:text-zinc-400">
                                            {t(`registry.status_${entry.from_status}`, { defaultValue: entry.from_status || '-' })}
                                            {' → '}
                                            {t(`registry.status_${entry.to_status}`, { defaultValue: entry.to_status || '-' })}
                                        </td>
                                        <td className="px-4 py-3 text-zinc-500 dark:text-zinc-400">{entry.operator || '-'}</td>
                                        <td className="px-4 py-3 text-zinc-600 dark:text-zinc-300 max-w-xs break-words">{entry.remark || '-'}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </section>
        </div>
    )
}

export default OperationsView
