import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react'
const { replace, refresh } = vi.hoisted(() => ({ replace: vi.fn(), refresh: vi.fn() }))
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace, refresh }) }))
import Login from '@/app/admin/login/page'
import Account from '@/app/admin/account/page'
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks() })

describe('administrator account forms', () => {
    it('submits an employee number and opens the settings home after authentication', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response('{"ok":true}'))
        vi.stubGlobal('fetch', fetchMock)
        render(<Login />)
        fireEvent.change(screen.getByLabelText('관리자 직원번호'), { target: { value: '123456' } })
        fireEvent.change(screen.getByLabelText('관리자 비밀번호'), { target: { value: 'fixture-password' } })
        fireEvent.submit(screen.getByRole('button', { name: '로그인' }).closest('form')!)
        await waitFor(() => expect(replace).toHaveBeenCalledWith('/admin'))
        expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ employee_no: '123456', password: 'fixture-password' })
    })
    it('keeps existing email login available for initial account linking', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response('{"ok":true}'))
        vi.stubGlobal('fetch', fetchMock)
        render(<Login />)
        fireEvent.click(screen.getByRole('button', { name: /기존 이메일 로그인/ }))
        fireEvent.change(screen.getByLabelText('기존 관리자 이메일'), { target: { value: 'admin@example.test' } })
        fireEvent.change(screen.getByLabelText('관리자 비밀번호'), { target: { value: 'fixture-password' } })
        fireEvent.submit(screen.getByRole('button', { name: '로그인' }).closest('form')!)
        await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
        expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ email: 'admin@example.test', password: 'fixture-password' })
    })
    it('does not submit mismatched passwords or expose password data from the account read', async () => {
        const fetchMock = vi.fn().mockResolvedValue(new Response('{"employee_no":"123456"}'))
        vi.stubGlobal('fetch', fetchMock)
        render(<Account />)
        await screen.findByDisplayValue('123456')
        fireEvent.change(screen.getByLabelText(/새 비밀번호 ·/), { target: { value: 'updated-fixture-password' } })
        fireEvent.change(screen.getByLabelText('새 비밀번호 확인'), { target: { value: 'mismatched-fixture' } })
        fireEvent.submit(screen.getByRole('button', { name: '계정 설정 저장' }).closest('form')!)
        expect(await screen.findByRole('alert')).toHaveTextContent('일치하지 않습니다')
        expect(fetchMock).toHaveBeenCalledTimes(1)
        expect(screen.getByLabelText('현재 인터넷 관리자 비밀번호')).toHaveValue('')
    })
})
