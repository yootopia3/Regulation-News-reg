'use client'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { useState } from 'react'
import DashboardFrame from './DashboardFrame'
import Header from './Header'
import { dashboardHref } from './navigation'
import type { DashboardCategory } from './constants'

export default function DashboardSectionShell({ children, section, pageTitle }: { children: React.ReactNode; section: 'board' | 'admin'; pageTitle?: string | null }) {
    const [isMenuOpen, setMenuOpen] = useState(false)
    const router = useRouter()
    const pathname = usePathname()
    const label = section === 'board' ? '게시판' : '관리자 설정'
    function selectCategory(category: DashboardCategory, agency: string | null = null) {
        setMenuOpen(false)
        router.push(dashboardHref(category, agency))
    }
    return <DashboardFrame contentKey={pathname} sidebar={{
        isMenuOpen, onCloseMenu: () => setMenuOpen(false), currentCategory: null, selectedAgency: null, isBoardActive: section === 'board',
        onSelectHome: () => { setMenuOpen(false); router.push('/') },
        onSelectPress: agency => selectCategory('press_release', agency), onSelectReg: agency => selectCategory('regulation_notice', agency), onSelectSanction: agency => selectCategory('sanction_notice', agency),
        isAgencyExpanded: false, isRegExpanded: false, isFSSRegGroupExpanded: false, isSanctionExpanded: false,
        onToggleAgency: () => selectCategory('press_release'), onToggleReg: () => selectCategory('regulation_notice'),
        onToggleFSSRegGroup: () => selectCategory('regulation_notice', 'FSS_REG'), onToggleSanction: () => selectCategory('sanction_notice'),
        hasNewPress: false, hasNewReg: false, hasNewSanction: false,
    }} header={<Header onMenuClick={() => setMenuOpen(open => !open)} isMenuOpen={isMenuOpen}>
        <nav aria-label="현재 위치" className="flex items-center gap-2 text-sm text-slate-500"><Link href={`/${section}`} className="font-semibold text-blue-900">{label}</Link>{pageTitle && <><span aria-hidden="true">/</span><span>{pageTitle}</span></>}</nav>
    </Header>}>{children}</DashboardFrame>
}
