import { ApiError, apiBaseUrl } from './client'
import type { Material, MaterialFilter, MaterialListResponse } from '../types/materials'

async function materialRequest(path: string, options: RequestInit = {}) {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...options,
    credentials: 'include',
  })

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiError(response.status, body?.detail ?? body)
  }
  return response
}

export async function listMaterials(kind: MaterialFilter, signal?: AbortSignal): Promise<MaterialListResponse> {
  const response = await materialRequest(`/api/materials?kind=${encodeURIComponent(kind)}`, { signal })
  return response.json() as Promise<MaterialListResponse>
}

export async function createMaterial(input: { title: string; memo: string; file: File }): Promise<Material> {
  const formData = new FormData()
  formData.append('title', input.title)
  if (input.memo) formData.append('memo', input.memo)
  formData.append('file', input.file)

  const response = await materialRequest('/api/materials', { method: 'POST', body: formData })
  return response.json() as Promise<Material>
}

export async function deleteMaterial(materialId: number): Promise<void> {
  await materialRequest(`/api/materials/${materialId}`, { method: 'DELETE' })
}

export async function fetchMaterialFile(materialId: number): Promise<Blob> {
  const response = await materialRequest(`/api/materials/${materialId}/file`)
  return response.blob()
}

export async function requestMaterialAnalysis(materialId: number): Promise<Material> {
  const response = await materialRequest(`/api/materials/${materialId}/analysis`, { method: 'POST' })
  return response.json() as Promise<Material>
}
