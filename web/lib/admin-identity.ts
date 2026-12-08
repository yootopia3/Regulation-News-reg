// Only server-controlled app_metadata can bind an employee number to an admin.
export const EMPLOYEE_METADATA = 'reg_admin_employee_no'
export const CREDENTIAL_METADATA = 'reg_admin_credential_version'

export function employeeNumber(metadata?: Record<string, unknown>): string | null {
    const value = metadata?.[EMPLOYEE_METADATA]
    return typeof value === 'string' && /^[0-9]{6}$/.test(value) ? value : null
}

export function credentialVersionMatches(token: string, metadata?: Record<string, unknown>) {
    const current = metadata?.[CREDENTIAL_METADATA]
    if (current === undefined) return true // Existing accounts migrate after a verified change.
    if (typeof current !== 'string' || !current) return false
    try {
        const parts = token.split('.')
        if (parts.length !== 3) return false
        // The caller has already verified this access token with Supabase getUser.
        const payload = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'))
        return payload.app_metadata?.[CREDENTIAL_METADATA] === current
    } catch { return false }
}
