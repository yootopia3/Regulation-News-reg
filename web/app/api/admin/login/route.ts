import { z } from 'zod'
import { ADMIN_COOKIE, AdminError, adminClient, adminRateLimit, allowedAdmin, assertOrigin, boundedJson, privateJson, adminFailure } from '@/lib/admin-auth'
import { employeeLoginEmail } from '@/lib/admin-account'

export async function POST(request: Request) {
    try {
        assertOrigin(request)
        const credentials = { password: z.string().min(1).max(256), scope: z.enum(['documents', 'board']).default('documents') }
        const input = z.union([
            z.object({ ...credentials, employee_no: z.string().regex(/^[0-9]{6}$/) }).strict(),
            z.object({ ...credentials, email: z.string().email().max(254) }).strict(),
        ]).safeParse(await boundedJson(request, 4096))
        if (!input.success) throw new AdminError(400, 'invalid_credentials')
        const db = adminClient(input.data.scope)
        const limiter = input.data.scope === 'board' ? 'board_rate_limit' : 'internal_admin_rate_limit'
        await adminRateLimit(db, 'login', 'global', 30, 60, limiter)
        const identity = 'employee_no' in input.data ? input.data.employee_no : input.data.email.trim().toLowerCase()
        await adminRateLimit(db, 'login-identity', identity, 5, 900, limiter)
        const email = 'employee_no' in input.data ? await employeeLoginEmail(db, input.data.employee_no) : input.data.email
        const { data, error } = await db.auth.signInWithPassword({ email, password: input.data.password })
        if (error || !data.session || !data.user || !allowedAdmin(data.user.id)) throw new AdminError(401, 'invalid_credentials')
        const response = privateJson({ ok: true })
        response.cookies.set(ADMIN_COOKIE, data.session.access_token, {
            httpOnly: true, secure: new URL(request.url).protocol === 'https:', sameSite: 'strict', path: '/',
            maxAge: Math.max(0, Math.min(3600, (data.session.expires_at || 0) - Math.floor(Date.now() / 1000))),
        })
        return response
    } catch (error) { return adminFailure(error) }
}
