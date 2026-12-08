export const ADMIN_SECTIONS = [
    { href: '/admin/ai-connection', name: 'AI 연결 설정', description: '분석에 사용할 서버·모델·API 키 연결' },
    { href: '/admin/documents', name: '내부 문서 관리', description: '기준문서 등록·검토·버전 관리' },
    { href: '/admin/inspections', name: '제재공시 분석 관리', description: '새 분석 실행·검토본 편집·게시 관리' },
    { href: '/board', name: '게시판 관리', description: '공지·상단 고정·비공개 글 관리' },
    { href: '/admin/account', name: '계정 설정', description: '관리자 직원번호·비밀번호 설정' },
] as const
