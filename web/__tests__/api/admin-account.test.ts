// @vitest-environment node
import { beforeEach, afterEach, describe, it, expect, vi } from 'vitest'
import { NextRequest } from 'next/server'
const { auth, rpc } = vi.hoisted(() => ({ rpc: vi.fn(), auth: {
    getUser: vi.fn(), signInWithPassword: vi.fn(), admin: { getUserById: vi.fn(), updateUserById: vi.fn() },
} }))
vi.mock('@supabase/supabase-js', () => ({ createClient: () => ({ auth, rpc }) }))
import { POST as login } from '@/app/api/admin/login/route'
import { GET, POST } from '@/app/api/admin/account/route'
import { CREDENTIAL_METADATA, EMPLOYEE_METADATA } from '@/lib/admin-identity'
import { verifyAdmin } from '@/lib/admin-auth'
const user = { id: 'allowed-admin', email: 'admin@example.test', app_metadata: { [EMPLOYEE_METADATA]: '123456', provider: 'email' } }
const input = () => ({ employee_no: '654321', current_password: 'current-fixture', new_password: 'updated-fixture-password' })
function request(body?: object, cookie = 'mp_admin_session=fixture', origin = 'https://site.test') {
    return new NextRequest('https://site.test/api/admin/account', { method: body ? 'POST' : 'GET', headers: { origin, cookie }, body: body ? JSON.stringify(body) : undefined })
}
beforeEach(() => {
    vi.resetAllMocks()
    for (const [key, value] of Object.entries({ INTERNAL_DOCUMENTS_ENABLED: 'true', NEXT_PUBLIC_SUPABASE_URL: 'https://example.supabase.co', SUPABASE_SERVICE_ROLE_KEY: 'fixture-service', ADMIN_USER_IDS: user.id })) vi.stubEnv(key, value)
    auth.getUser.mockResolvedValue({ data: { user }, error: null })
    auth.admin.getUserById.mockResolvedValue({ data: { user }, error: null })
    auth.signInWithPassword.mockResolvedValue({ data: { user, session: { access_token: 'new-session', expires_at: Math.floor(Date.now() / 1000) + 3600 } }, error: null })
    auth.admin.updateUserById.mockResolvedValue({ data: { user }, error: null })
    rpc.mockResolvedValue({ data: true, error: null })
})
afterEach(() => { vi.unstubAllEnvs() })
describe('employee administrator identity', () => {
    it('maps only server-owned metadata of allowlisted users and keeps the existing email entry', async () => {
        expect((await login(request({ employee_no: '123456', password: 'fixture-password' }))).status).toBe(200)
        expect(auth.signInWithPassword).toHaveBeenCalledWith({ email: user.email, password: 'fixture-password' })
        expect(auth.admin.getUserById).toHaveBeenCalledWith(user.id)
        expect((await login(request({ email: user.email, password: 'fixture-password' }))).status).toBe(200)
    })
    it('ignores user-editable metadata and rejects unknown/ambiguous identities', async () => {
        auth.admin.getUserById.mockResolvedValue({ data: { user: { ...user, app_metadata: {}, user_metadata: { [EMPLOYEE_METADATA]: '123456' } } }, error: null })
        expect((await login(request({ employee_no: '123456', password: 'fixture-password' }))).status).toBe(401)
        expect(auth.signInWithPassword).not.toHaveBeenCalled()
        auth.admin.getUserById.mockResolvedValue({ data: { user }, error: null })
        vi.stubEnv('ADMIN_USER_IDS', `${user.id},another-admin`)
        expect((await login(request({ employee_no: '123456', password: 'fixture-password' }))).status).toBe(401)
    })
    it('rejects foreign origins, ordinary cookies, and unverified password changes', async () => {
        expect((await POST(request(input(), 'mp_admin_session=fixture', 'https://other.test'))).status).toBe(403)
        expect((await POST(request(input(), 'mp_session=ordinary'))).status).toBe(401)
        auth.signInWithPassword.mockResolvedValue({ data: { user: null, session: null }, error: new Error('private provider message') })
        const result = await POST(request(input()))
        expect(result.status).toBe(401)
        expect(await result.text()).not.toContain('private provider message')
        expect(auth.admin.updateUserById).not.toHaveBeenCalled()
    })
    it('limits account changes and checks that reauthentication returns the same user', async () => {
        rpc.mockResolvedValueOnce({ data: false })
        expect((await POST(request(input()))).status).toBe(429)
        auth.signInWithPassword.mockResolvedValue({ data: { user: { id: 'other-user' }, session: {} } })
        expect((await POST(request(input()))).status).toBe(401)
        expect(auth.admin.updateUserById).not.toHaveBeenCalled()
    })
    it('sets the alias and rotates a version after password confirmation, without returning secrets', async () => {
        const response = await POST(request(input()))
        expect(response.status).toBe(200)
        expect(await response.json()).toEqual({ ok: true })
        expect(response.headers.get('set-cookie')).toContain('Max-Age=0')
        expect(auth.admin.updateUserById).toHaveBeenCalledWith(user.id, { password: input().new_password, app_metadata: expect.objectContaining({ provider: 'email', [EMPLOYEE_METADATA]: '654321', [CREDENTIAL_METADATA]: expect.any(String) }) })
        const current = auth.admin.updateUserById.mock.calls[0][1].app_metadata
        auth.getUser.mockResolvedValue({ data: { user: { ...user, app_metadata: current } }, error: null })
        await expect(verifyAdmin('old-token')).rejects.toMatchObject({ status: 401 })
        const token = `fixture.${Buffer.from(JSON.stringify({ app_metadata: current })).toString('base64url')}.fixture`
        expect((await verifyAdmin(token)).userId).toBe(user.id)
    })
    it('allows alias-only setup without changing a password and rejects invalid employee numbers', async () => {
        expect((await POST(request({ ...input(), employee_no: '12345' }))).status).toBe(400)
        expect((await POST(request({ ...input(), new_password: '' }))).status).toBe(200)
        expect(auth.admin.updateUserById.mock.calls[0][1]).not.toHaveProperty('password')
        const response = await GET(request())
        expect(await response.json()).toEqual({ employee_no: '123456' })
        expect(response.headers.get('cache-control')).toContain('no-store')
    })
})
