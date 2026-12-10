import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 120000 })
http.interceptors.response.use(
  (r) => r.data,
  (e) => Promise.reject(new Error(e.response?.data?.detail || e.message)),
)

export const api = {
  health: () => http.get('/health'),
  programs: () => http.get('/programs'),
  programDetail: (grade, name) => http.get(`/program/${grade}/${encodeURIComponent(name)}`),
  electives: (program, grade) => http.get('/elective-options', { params: { program, grade } }),
  upload: (file, program) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('program', program)
    return http.post('/transcript', fd)
  },
  audit: (profile) => http.post('/audit', { profile }),
  plan: (body) => http.post('/plan', body),
  chat: (body) => http.post('/chat', body),
  changes: (program, grade) => http.get('/changes', { params: { program, grade } }),
  previewChange: (body) => http.post('/changes/preview', body),
  commitChange: (body) => http.post('/changes/commit', body),
  revokeChange: (body) => http.post('/changes/revoke', body),
  importLedger: (file, program, grade) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('program', program)
    fd.append('grade', grade)
    return http.post('/ledger/import', fd)
  },
  exportLedgerUrl: '/api/ledger/export',
}
