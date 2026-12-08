import { NextRequest } from 'next/server'
import { ADMIN_COOKIE, requireAdmin, boundedJson, privateJson, adminFailure } from '@/lib/admin-auth'
import { employeeNumber } from '@/lib/admin-identity'
import { updateAccount } from '@/lib/admin-account'

export async function GET(request: NextRequest) {
    try {
        const { user } = await requireAdmin(request)
        return privateJson({ employee_no: employeeNumber(user.app_metadata) })
    } catch (error) { return adminFailure(error) }
}

export async function POST(request: NextRequest) {
    try {
        const { db, userId } = await requireAdmin(request)
        const result = await updateAccount(db, userId, await boundedJson(request, 4096))
        const response = privateJson(result)
        response.cookies.set(ADMIN_COOKIE, '', { httpOnly: true, sameSite: 'strict', path: '/', maxAge: 0 })
        return response
    } catch (error) { return adminFailure(error) }
}
