export type MaterialKind = 'image' | 'video'
export type MaterialFilter = 'all' | MaterialKind
export type MaterialAnalysisStatus = 'not_requested' | 'pending' | 'processing' | 'succeeded' | 'failed'

export type MaterialAnalysisDetails = {
  details: string
  key_points: string[]
  limitations: string[]
}

export type Material = {
  id: number
  title: string
  memo: string | null
  original_filename: string
  media_type: 'image/png' | 'image/jpeg' | 'video/mp4'
  media_kind: MaterialKind
  size_bytes: number
  created_at: string
  file_url: string
  analysis_status: MaterialAnalysisStatus
  ai_summary: string | null
  ai_details: MaterialAnalysisDetails | null
  analysis_model: string | null
  analysis_prompt_version: string | null
  analysis_started_at: string | null
  analysis_completed_at: string | null
}

export type MaterialCounts = Record<MaterialFilter, number>

export type MaterialListResponse = {
  items: Material[]
  counts: MaterialCounts
}
