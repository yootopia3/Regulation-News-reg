'use client'
import Link from 'next/link'
import { useState } from 'react'
import { ADMIN_SECTIONS } from '@/lib/admin-navigation'

export default function AdminNavigation() {
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    async function logout() {
        setBusy(true); setError('')
        try {
            const response = await fetch('/api/admin/logout', { method: 'POST' })
            if (!response.ok) throw new Error()
            window.location.assign('/admin/login')
        } catch { setError('로그아웃하지 못했습니다. 다시 시도해주세요.'); setBusy(false) }
    }
    return <div className="mb-6">
        <nav aria-label="관리자 메뉴" className="flex flex-wrap items-center gap-x-5 gap-y-3 text-sm text-blue-900">
            <Link href="/">대시보드</Link><Link href="/admin">설정 홈</Link>
            {ADMIN_SECTIONS.map(section => <Link key={section.href} href={section.href}>{section.name}</Link>)}
            <button type="button" onClick={() => void logout()} disabled={busy} className="disabled:opacity-50">{busy ? '로그아웃 중…' : '로그아웃'}</button>
        </nav>
        {error && <p role="alert" className="mt-3 text-sm text-red-800">{error}</p>}
    </div>
}
