import DashboardSectionShell from '@/components/dashboard/DashboardSectionShell'

export default function AdminLayout({ children }: { children: React.ReactNode }) {
    // Protected child layouts/API routes still perform server-side authorization.
    return <DashboardSectionShell section="admin">{children}</DashboardSectionShell>
}
