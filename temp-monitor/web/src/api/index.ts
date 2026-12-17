import http from './http'

export interface LoginResult {
  access_token: string
  token_type: string
  username: string
  real_name: string
  role: string
}

export const authApi = {
  login: (username: string, password: string) =>
    http.post<LoginResult>('/auth/login', { username, password }),
  me: () => http.get('/auth/me'),
}

export const pointsApi = {
  list: () => http.get('/points'),
  create: (payload: { point_no: string; floor: string; location: string; point_type: string }) =>
    http.post('/points', payload),
  update: (id: number, payload: { point_no: string; floor: string; location: string; point_type: string }) =>
    http.put(`/points/${id}`, payload),
  remove: (id: number) => http.delete(`/points/${id}`),
}

export const readingsApi = {
  list: (assessId?: number) =>
    http.get('/readings', { params: assessId ? { assess_id: assessId } : {} }),
  create: (payload: Record<string, unknown>) => http.post('/readings', payload),
  update: (id: number, payload: Record<string, unknown>) => http.put(`/readings/${id}`, payload),
  remove: (id: number) => http.delete(`/readings/${id}`),
  batch: (payload: { assess_id: number; readings: Record<string, unknown>[] }) =>
    http.post('/readings/batch', payload),
  import: (assessId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post(`/readings/import?assess_id=${assessId}`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  templateUrl: () => '/api/v1/readings/template',
}

export const assessmentsApi = {
  listTasks: () => http.get('/assessments/tasks'),
  createTask: (payload: { month: string; measure_dates: string[]; season: string; service_start: string; service_end: string }) =>
    http.post('/assessments/tasks', payload),
  removeTask: (id: number) => http.delete(`/assessments/tasks/${id}`),
  getTask: (id: number) => http.get(`/assessments/tasks/${id}`),
  items: (id: number) => http.get(`/assessments/tasks/${id}/items`),
  progress: (id: number) => http.get(`/assessments/tasks/${id}/progress`),
  summarize: (id: number) => http.post(`/assessments/tasks/${id}/summarize`),
  lock: (id: number, signFileId?: number | null) =>
    http.post(`/assessments/tasks/${id}/lock`, { sign_file_id: signFileId ?? null }),
  unseal: (id: number, reason: string) =>
    http.post(`/assessments/tasks/${id}/unseal`, { reason }),
  deductions: (id: number) => http.get(`/assessments/tasks/${id}/deductions`),
  deductionSummary: (id: number) => http.get(`/assessments/tasks/${id}/deductions/summary`),
  addDeduction: (id: number, payload: { subject: string; amount: string; note: string; file: File }) => {
    const form = new FormData()
    form.append('subject', payload.subject)
    form.append('amount', payload.amount)
    form.append('note', payload.note)
    form.append('file', payload.file)
    return http.post(`/assessments/tasks/${id}/deductions`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  updateDeduction: (id: number, deductionId: number, payload: { subject: string; amount: string; note: string }) => {
    const form = new FormData()
    form.append('subject', payload.subject)
    form.append('amount', payload.amount)
    form.append('note', payload.note)
    return http.put(`/assessments/tasks/${id}/deductions/${deductionId}`, form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  removeDeduction: (id: number, deductionId: number) =>
    http.delete(`/assessments/tasks/${id}/deductions/${deductionId}`),
  evidence: (id: number) => http.get(`/assessments/tasks/${id}/evidence`),
  exportEvidence: (id: number) =>
    http.get<Blob>(`/assessments/tasks/${id}/evidence/export/xlsx`, { responseType: 'blob' }),
  exportEvidencePdf: (id: number) =>
    http.get<Blob>(`/assessments/tasks/${id}/evidence/export/pdf`, { responseType: 'blob' }),
  exportEvidenceDocx: (id: number) =>
    http.get<Blob>(`/assessments/tasks/${id}/evidence/export/docx`, { responseType: 'blob' }),
}

export const calculationApi = {
  assessment: (qualifiedCount: number, otherDeductAmount = '0') =>
    http.post('/calculation/assessment', {
      qualified_count: qualifiedCount,
      other_deduct_amount: otherDeductAmount,
    }),
  powerFee: (payload: {
    party_a_price: string
    start_reading: string
    end_reading: string
    multiplier?: string
  }) => http.post('/calculation/power-fee', payload),
}

export const settlementsApi = {
  listService: () => http.get('/settlements/service'),
  genService: (payload: { month: string; other_deduct_amount?: string; other_deduct_note?: string }) =>
    http.post('/settlements/service', payload),
  listPower: () => http.get('/settlements/power'),
  genPower: (payload: {
    month: string
    party_a_price: string
    bill_no: string
    start_reading: string
    end_reading: string
    multiplier?: string
  }) => http.post('/settlements/power', payload),
  transitionService: (id: number, payload: { action: string; sign_file_id?: number }) =>
    http.post(`/settlements/service/${id}/transition`, payload),
  transitionPower: (id: number, payload: { action: string; sign_file_id?: number }) =>
    http.post(`/settlements/power/${id}/transition`, payload),
  serviceSummary: (id: number) => http.get(`/settlements/service/${id}/summary`),
  exportServiceExcel: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/export/xlsx`, { responseType: 'blob' }),
  exportServicePdf: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/export/pdf`, { responseType: 'blob' }),
  exportServiceDocx: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/export/docx`, { responseType: 'blob' }),
  exportPowerExcel: (id: number) =>
    http.get<Blob>(`/settlements/power/${id}/export/xlsx`, { responseType: 'blob' }),
  exportPowerPdf: (id: number) =>
    http.get<Blob>(`/settlements/power/${id}/export/pdf`, { responseType: 'blob' }),
  exportPowerDocx: (id: number) =>
    http.get<Blob>(`/settlements/power/${id}/export/docx`, { responseType: 'blob' }),
  serviceEvidence: (id: number) => http.get(`/settlements/service/${id}/evidence`),
  exportServiceEvidence: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/evidence/export/xlsx`, { responseType: 'blob' }),
  exportServiceEvidencePdf: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/evidence/export/pdf`, { responseType: 'blob' }),
  exportServiceEvidenceDocx: (id: number) =>
    http.get<Blob>(`/settlements/service/${id}/evidence/export/docx`, { responseType: 'blob' }),
  changeUnlockService: (id: number, reason: string) =>
    http.post(`/settlements/service/${id}/change/unlock`, { reason }),
  changeUnlockPower: (id: number, reason: string) =>
    http.post(`/settlements/power/${id}/change/unlock`, { reason }),
  serviceChanges: (id: number) => http.get(`/settlements/service/${id}/changes`),
}

export const configApi = {
  document: () => http.get('/config/document'),
  update: (key: string, value: string, remark?: string) =>
    http.put(`/config/document/${key}`, { value, remark }),
}

export const reportsApi = {
  assessments: () => http.get('/reports/assessments'),
  settlements: () => http.get('/reports/settlements'),
  pointVersions: () => http.get('/reports/point-versions'),
  auditLogs: (operator?: string) =>
    http.get('/reports/audit-logs', { params: operator ? { operator } : {} }),
  summary: () => http.get('/reports/summary'),
  exportUrl: () => '/api/v1/reports/export/assessments.csv',
}

export interface MonitorTrendPoint {
  bucket_time: string
  bucket_end: string
  avg_temp: string
  min_temp: string
  max_temp: string
  sample_count: number
}

export interface MonitorTrendResult {
  point_no: string
  bucket_minutes: number
  range_start: string | null
  range_end: string | null
  total_rows: number
  points: MonitorTrendPoint[]
}

export const monitoringApi = {
  batches: (origin?: 'file' | 'online') =>
    http.get('/monitoring/batches', { params: origin ? { origin } : {} }),
  readings: (params?: {
    point_no?: string
    start_date?: string
    end_date?: string
    keyword?: string
    batch_id?: number
    mapped?: boolean
    limit?: number
    page?: number
    page_size?: number
  }) => http.get('/monitoring/readings', { params: params || {} }),
  trend: (params: {
    point_no: string
    bucket_minutes: number
    batch_id: number
    start_date?: string
    end_date?: string
    keyword?: string
  }) => http.get<MonitorTrendResult>('/monitoring/readings/trend', { params }),
  unmapped: () => http.get('/monitoring/unmapped'),
  mappings: () => http.get('/monitoring/mappings'),
  removeBatch: (id: number) => http.delete(`/monitoring/batches/${id}`),
  upsertMapping: (payload: { match_key: string; point_no: string; enabled: boolean }) =>
    http.post('/monitoring/mappings', payload),
  removeMapping: (id: number) => http.delete(`/monitoring/mappings/${id}`),
  mapReading: (id: number, point_no: string) =>
    http.post(`/monitoring/readings/${id}/map`, { point_no }),
  import: (file: File, mode: 'skip' | 'overwrite', force: boolean) => {
    const form = new FormData()
    form.append('file', file)
    return http.post('/monitoring/import', form, {
      params: { mode, force },
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  compare: (point_no: string, day: string) =>
    http.get('/monitoring/compare', { params: { point_no, day } }),
  templateUrl: () => '/api/v1/monitoring/template',
}

export const platformCheckApi = {
  importCheck: (batchId: number, season?: string) =>
    http.post(`/monitoring/platform/import-check/${batchId}`, { season: season || undefined }),
  slots: (batchId: number) => http.get<PlatformSlot[]>(`/monitoring/platform/slots/${batchId}`),
  createFromImport: (payload: {
    source_batch_id: number
    slot_times: string[]
    season?: string
    note?: string
    allow_conflict?: boolean
  }) => http.post<PlatformCheckSheet>('/monitoring/platform/check-sheets', payload),
  credentials: () => http.get<PlatformCredential | null>('/monitoring/platform/credentials'),
  saveCredentials: (payload: { username: string; password: string }) =>
    http.post<PlatformCredential>('/monitoring/platform/credentials', payload),
  onlineCapture: (payload: {
    requested_time: string
    season?: string
    captcha?: string
  }) => http.post<PlatformCaptureResult>('/monitoring/platform/online/capture', payload),
  onlineCaptures: () => http.get<PlatformCapture[]>('/monitoring/platform/online/captures'),
  createFromOnline: (payload: {
    capture_ids: number[]
    season?: string
    note?: string
    allow_conflict?: boolean
  }) => http.post<PlatformCheckSheet>('/monitoring/platform/online/check-sheets', payload),
  checkSheets: () => http.get<PlatformCheckSheet[]>('/monitoring/platform/check-sheets'),
  checkSheet: (id: number) => http.get<PlatformCheckSheetDetail>(`/monitoring/platform/check-sheets/${id}`),
  removeCheckSheet: (id: number) => http.delete(`/monitoring/platform/check-sheets/${id}`),
  removeCapture: (id: number) => http.delete(`/monitoring/platform/online/captures/${id}`),
}

export interface PlatformSlot {
  slot_time: string
  point_count: number
  is_complete: boolean
  source_file: string | null
}

export interface PlatformCheckSheet {
  id: number
  source: string
  season: string
  business_start: string
  business_end: string
  slot_count: number
  total_count: number
  qualified_count: number
  pass_rate: string
  deduct_rate: string
  needs_rectification: boolean
  is_formal: boolean
  status: string
  note?: string | null
  reused?: boolean
  created_at: string
}

export interface PlatformCheckPoint {
  id: number
  slot_id: number
  point_no: string
  point_type: string
  room_name: string | null
  collect_time: string
  temp_value: string | null
  is_qualified: boolean
  evidence_source: string
  evidence_note: string | null
}

export interface PlatformCheckSheetDetail extends PlatformCheckSheet {
  slots: Array<{
    id: number
    slot_time: string
    is_complete: boolean
    points: PlatformCheckPoint[]
  }>
}

export interface PlatformCredential {
  id: number
  username: string
  is_enabled: boolean
  last_verified_at: string | null
}

export interface PlatformCapture {
  id: number
  requested_time: string
  actual_time: string | null
  status: string
  message: string | null
  sheet_id: number | null
  captcha_mode: string
  created_at: string
}

export interface PlatformCaptureResult {
  capture_id: number
  status: string
  message: string
  sheet_id: number | null
  actual_time: string | null
  captcha_image: string | null
}

export const attachmentsApi = {
  upload: (bizType: string, bizId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post(
      `/attachments/upload?biz_type=${encodeURIComponent(bizType)}&biz_id=${bizId}`,
      form,
      { headers: { 'Content-Type': 'multipart/form-data' } },
    )
  },
  downloadUrl: (id: number) => `/api/v1/attachments/${id}/download`,
  verify: (id: number) => http.get(`/attachments/${id}/verify`),
}
