import Link from 'next/link'
import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { ADMIN_COOKIE, verifyAdmin } from '@/lib/admin-auth'
import { employeeNumber } from '@/lib/admin-identity'
import { ADMIN_SECTIONS } from '@/lib/admin-navigation'
import AdminNavigation from '@/components/admin/AdminNavigation'

export const dynamic = 'force-dynamic'
export default async function AdminPage() {
    const token = (await cookies()).get(ADMIN_COOKIE)?.value
    const admin = await verifyAdmin(token).catch(() => null)
    if (!admin) redirect('/admin/login')
    const employee = employeeNumber(admin.user.app_metadata)
    return <div className="mx-auto max-w-5xl text-slate-900">
        <h1 className="mb-5 text-3xl font-bold">관리자 설정</h1>
        <p className="mb-6 rounded-lg bg-blue-50 p-4 text-sm text-blue-900">{employee ? `관리자 ${employee} 계정으로 로그인했습니다.` : '관리자 계정으로 로그인했습니다. 계정 설정에서 행내와 같은 직원번호를 등록할 수 있습니다.'}</p>
        <AdminNavigation />
        <div className="grid gap-4 sm:grid-cols-2">{ADMIN_SECTIONS.map(section => <section key={section.href} className="rounded-xl border border-slate-200 bg-white p-6">
            <Link href={section.href} className="text-lg font-bold text-blue-900">{section.name}</Link><p className="mt-3 text-sm text-slate-600">{section.description}</p>
        </section>)}</div>
        <section className="mt-6 rounded-xl border border-slate-200 bg-white p-6"><h2 className="font-bold">분석 사용 순서</h2>
            <ol className="mt-3 list-inside list-decimal space-y-2 text-sm text-slate-700"><li>AI 연결 설정에서 서버·모델·API 키 입력 후 연결 시험과 저장</li><li>제재공시 분석 관리에서 대상 공시 선택 후 분석 실행</li><li>생성된 초안과 점검 포인트 확인</li></ol>
            <p className="mt-4 text-sm text-slate-500">인터넷 자료는 기존 수집기로 등록됩니다. 분석 기준과 게시 상태는 제재공시 분석 관리에서 확인하세요.</p>
        </section>
    </div>
}
