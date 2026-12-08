import { randomUUID } from 'node:crypto'
import { z } from 'zod'
import { AdminError, adminRateLimit, serviceClient, type adminClient } from './admin-auth'
import { CREDENTIAL_METADATA, EMPLOYEE_METADATA, employeeNumber } from './admin-identity'

type DB = ReturnType<typeof adminClient>
const EmployeeInput = z.string().regex(/^[0-9]{6}$/)
export const AccountInput = z.object({
    employee_no: EmployeeInput,
    current_password: z.string().min(1).max(256),
    new_password: z.string().max(256).refine(value => !value || /^[0-9]{6}$/.test(value) || value.length >= 12),
}).strict()

async function permittedUsers(db: DB) {
    const ids = [...new Set((process.env.ADMIN_USER_IDS || '').split(',').map(value => value.trim()).filter(Boolean))]
    if (!ids.length || ids.length > 20) throw new AdminError(503, 'not_configured')
    return Promise.all(ids.map(async id => {
        const { data, error } = await db.auth.admin.getUserById(id)
        if (error || !data.user) throw new AdminError(503, 'not_configured')
        return data.user
    }))
}

export async function employeeLoginEmail(db: DB, employee: string) {
    const matches = (await permittedUsers(db)).filter(user => employeeNumber(user.app_metadata) === employee)
    if (matches.length !== 1 || !matches[0].email) throw new AdminError(401, 'invalid_credentials')
    return matches[0].email
}

export async function updateAccount(db: DB, userId: string, value: unknown) {
    const parsed = AccountInput.safeParse(value)
    if (!parsed.success) throw new AdminError(400, 'invalid_account')
    await adminRateLimit(db, 'account-change', userId, 5, 900)
    const users = await permittedUsers(db)
    const user = users.find(row => row.id === userId)
    if (!user?.email) throw new AdminError(403, 'forbidden')
    const input = parsed.data
    const { data: checked, error: authError } = await serviceClient().auth.signInWithPassword({ email: user.email, password: input.current_password })
    if (authError || !checked.session || checked.user?.id !== userId) throw new AdminError(401, 'invalid_credentials')
    if (users.some(row => row.id !== userId && employeeNumber(row.app_metadata) === input.employee_no)) throw new AdminError(409, 'employee_number_in_use')
    const { data, error } = await db.auth.admin.updateUserById(userId, {
        app_metadata: { ...user.app_metadata, [EMPLOYEE_METADATA]: input.employee_no, [CREDENTIAL_METADATA]: randomUUID() },
        ...(input.new_password ? { password: input.new_password } : {}),
    })
    if (error || !data.user) throw new AdminError(400, 'account_update_failed')
    return { ok: true }
}
