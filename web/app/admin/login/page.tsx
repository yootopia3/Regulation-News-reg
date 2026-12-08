'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'

export default function AdminLogin() {
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const [legacy, setLegacy] = useState(false)
    const router = useRouter()
    async function submit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        setBusy(true); setError('')
        try {
            const response = await fetch('/api/admin/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...(legacy ? { email: form.get('email') } : { employee_no: form.get('employee_no') }), password: form.get('password') }) })
            if (!response.ok) { setError(response.status === 503 ? '관리자 계정 설정을 확인해주세요.' : response.status === 429 ? '시도 횟수를 초과했습니다. 잠시 후 다시 시도해주세요.' : '로그인에 실패했습니다. 관리자 계정을 확인해주세요.'); return }
            router.replace('/admin'); router.refresh()
        } catch { setError('연결에 실패했습니다. 다시 시도해주세요.') }
        finally { setBusy(false) }
    }
    return <section className="w-full max-w-xl bg-white rounded-xl border border-slate-200 p-6">
        <p className="text-sm font-semibold text-blue-800">관리자 설정</p><h1 className="text-2xl font-bold mt-2 text-slate-900">관리자 로그인</h1>
        <p className="text-sm text-slate-600 mt-3">일반 플랫폼 로그인과 별도로 관리자 계정을 확인합니다.</p>
        <form onSubmit={submit} className="mt-6 space-y-4">
            {legacy ? <label className="block text-sm text-slate-800">기존 관리자 이메일<input name="email" type="email" autoComplete="username" required maxLength={254} className="block w-full border rounded-lg p-3 mt-1" /></label> : <label className="block text-sm text-slate-800">관리자 직원번호<input name="employee_no" autoComplete="username" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required className="block w-full border rounded-lg p-3 mt-1" /></label>}
            <label className="block text-sm text-slate-800">관리자 비밀번호<input name="password" type="password" autoComplete="current-password" required maxLength={256} className="block w-full border rounded-lg p-3 mt-1" /></label>
            {error && <p role="alert" className="text-red-700 text-sm">{error}</p>}
            <button disabled={busy} className="w-full rounded-lg bg-blue-900 text-white p-3 disabled:opacity-50">{busy ? '확인 중…' : '로그인'}</button>
        </form>
        <button type="button" disabled={busy} onClick={() => { setLegacy(!legacy); setError('') }} className="mt-5 text-sm text-blue-800 underline">{legacy ? '직원번호로 로그인' : '처음 연결하기 · 기존 이메일 로그인'}</button>
        {legacy && <p className="mt-3 text-xs leading-5 text-slate-500">기존 인터넷 관리자 계정으로 로그인한 뒤 계정 설정에서 직원번호를 등록해주세요.</p>}
        <Link href="/" className="block mt-5 text-sm text-blue-800">대시보드로 돌아가기</Link>
    </section>
}
