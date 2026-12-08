'use client'
import { usePathname } from 'next/navigation'
import DashboardSectionShell from '@/components/dashboard/DashboardSectionShell'

export default function BoardShell({ children }: { children: React.ReactNode }) {
    const pathname = usePathname()
    const pageTitle = pathname === '/board/new' ? '글쓰기' : pathname?.endsWith('/edit') ? '글 수정·삭제' : pathname === '/board' ? null : '글 상세'
    return <DashboardSectionShell section="board" pageTitle={pageTitle}>
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
            <div><h1 className="text-2xl font-bold tracking-tight text-slate-900">게시판</h1><p className="mt-2 text-sm text-slate-500">업무에 대한 생각이나 규제 관련 자료를 함께 나누는 공간입니다.</p></div>
        </div>
        {children}
    </DashboardSectionShell>
}
