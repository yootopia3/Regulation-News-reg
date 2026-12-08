'use client'
import { useEffect, useState } from 'react'
import AdminNavigation from '@/components/admin/AdminNavigation'

const ERRORS: Record<string, string> = {
    invalid_credentials: '현재 인터넷 관리자 비밀번호를 확인해주세요.',
    invalid_account: '직원번호 6자리와 새 비밀번호 입력 조건을 확인해주세요.',
    employee_number_in_use: '다른 관리자에게 연결된 직원번호입니다.',
    rate_limited: '시도 횟수를 초과했습니다. 15분 후 다시 시도해주세요.',
    unauthorized: '관리자 로그인이 만료되었습니다. 다시 로그인해주세요.',
    account_update_failed: '저장하지 못했습니다. 새 비밀번호가 인증 서비스의 비밀번호 조건에 맞는지 확인해주세요.',
}
export default function AccountPage() {
    const [employee, setEmployee] = useState('')
    const [busy, setBusy] = useState(true)
    const [error, setError] = useState('')
    useEffect(() => {
        let active = true
        fetch('/api/admin/account', { cache: 'no-store' }).then(async response => {
            if (!response.ok) throw new Error()
            const data = await response.json()
            if (active) setEmployee(data.employee_no || '')
        }).catch(() => { if (active) setError('계정을 불러오지 못했습니다. 다시 로그인해주세요.') })
            .finally(() => { if (active) setBusy(false) })
        return () => { active = false }
    }, [])
    async function submit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault()
        const form = event.currentTarget
        const values = new FormData(form)
        if (values.get('new_password') !== values.get('confirm_password')) { setError('새 비밀번호 확인이 일치하지 않습니다.'); return }
        setBusy(true); setError('')
        try {
            const response = await fetch('/api/admin/account', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ employee_no: employee, current_password: values.get('current_password'), new_password: values.get('new_password') }) })
            const data = await response.json()
            if (!response.ok) throw new Error(ERRORS[data.error] || '계정 설정을 저장하지 못했습니다.')
            window.location.assign('/admin/login?account_changed=1')
        } catch (failure) { setError((failure as Error).message) }
        finally {
            for (const name of ['current_password', 'new_password', 'confirm_password']) (form.elements.namedItem(name) as HTMLInputElement).value = ''
            setBusy(false)
        }
    }
    const input = 'mt-2 block w-full rounded-lg border border-slate-300 bg-white p-3 text-slate-900'
    return <div className="mx-auto max-w-5xl text-slate-900">
        <h1 className="mb-5 text-3xl font-bold">관리자 설정</h1><AdminNavigation />
        <form onSubmit={submit} className="max-w-xl space-y-5 rounded-xl border border-slate-200 bg-white p-6">
            <h2 className="text-xl font-bold">관리자 직원번호·비밀번호</h2>
            <p className="text-sm leading-6 text-slate-600">행내와 같은 직원번호와 비밀번호를 직접 설정할 수 있습니다. 저장하면 인터넷 플랫폼의 관리자 세션이 종료됩니다.</p>
            {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
            <fieldset disabled={busy} className="space-y-5">
                <label className="block text-sm">관리자 직원번호<input name="employee_no" autoComplete="username" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required value={employee} onChange={e => setEmployee(e.target.value)} className={input} /></label>
                <label className="block text-sm">현재 인터넷 관리자 비밀번호<input name="current_password" type="password" autoComplete="current-password" maxLength={256} required className={input} /></label>
                <label className="block text-sm">새 비밀번호 · 숫자 6자리 또는 12자 이상<input name="new_password" type="password" autoComplete="new-password" maxLength={256} pattern="(?:[0-9]{6}|[\s\S]{12,256})" className={input} /><span className="mt-2 block text-xs text-slate-500">비워두면 현재 비밀번호를 유지합니다.</span></label>
                <label className="block text-sm">새 비밀번호 확인<input name="confirm_password" type="password" autoComplete="new-password" maxLength={256} className={input} /></label>
                <button className="rounded-lg bg-blue-900 px-5 py-3 text-sm font-semibold text-white disabled:opacity-50">{busy ? '처리 중…' : '계정 설정 저장'}</button>
            </fieldset>
        </form>
    </div>
}
