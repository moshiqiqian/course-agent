import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 120000 })
http.interceptors.response.use(
  (r) => r.data,
  (e) => Promise.reject(new Error(e.response?.data?.detail || e.message)),
)

export const api = {
  health: () => http.get('/health'),
  programs: () => http.get('/programs'),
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
}
