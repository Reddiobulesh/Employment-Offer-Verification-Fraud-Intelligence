import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export const apiClient = axios.create({
  baseURL: API_BASE,
  timeout: 30000,
});

export async function uploadOfferLetter(file, onProgress) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await apiClient.post('/api/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (event) => {
      if (onProgress && event.total) {
        const pct = Math.round((event.loaded * 100) / event.total);
        onProgress(pct);
      }
    },
  });
  return response.data;
}

export async function extractImageOcr(scanId) {
  const response = await apiClient.post(`/api/scan/${encodeURIComponent(scanId)}/ocr`);
  return response.data;
}

export async function startAnalysis(scanId, extractedText = null) {
  const payload = extractedText !== null ? { extracted_text: extractedText } : undefined;
  const response = await apiClient.post(`/api/analyze/${encodeURIComponent(scanId)}`, payload);
  return response.data;
}

export async function getScanStatus(scanId) {
  const response = await apiClient.get(`/api/scan/${encodeURIComponent(scanId)}`);
  return response.data;
}

export async function getScanResults(scanId) {
  const response = await apiClient.get(`/api/scan/${encodeURIComponent(scanId)}/results`);
  return response.data;
}

export async function deleteScan(scanId) {
  const response = await apiClient.delete(`/api/scan/${encodeURIComponent(scanId)}`);
  return response.data;
}

export function getPdfReportUrl(scanId, { inline = false } = {}) {
  const base = `${API_BASE}/api/scan/${encodeURIComponent(scanId)}/report`;
  return inline ? `${base}?inline=true` : base;
}

export async function uploadAndAnalyzeBatch(files, onProgress) {
  const formData = new FormData();
  files.forEach((f) => formData.append('files', f));
  const response = await apiClient.post('/api/batch/upload-and-analyze', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (event) => {
      if (onProgress && event.total) {
        const pct = Math.round((event.loaded * 100) / event.total);
        onProgress(pct);
      }
    },
  });
  return response.data;
}

export async function getBatchComparison(batchId) {
  const response = await apiClient.get(`/api/batch/${encodeURIComponent(batchId)}`);
  return response.data;
}
