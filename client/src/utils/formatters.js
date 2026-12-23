export function formatFileSize(bytes) {
  if (!bytes && bytes !== 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatTimestamp(isoString) {
  if (!isoString) return 'Pending';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export const AUTHENTICITY_ZONES = [
  { from: 0, to: 45, color: '#EF4444', label: 'Low authenticity confidence' },
  { from: 46, to: 65, color: '#F59E0B', label: 'Suspicious' },
  { from: 66, to: 84, color: '#3B82F6', label: 'Likely genuine' },
  { from: 85, to: 100, color: '#10B981', label: 'High authenticity confidence' },
];

export const FRAUD_RISK_ZONES = [
  { from: 0, to: 20, color: '#10B981', label: 'Low risk' },
  { from: 21, to: 40, color: '#22D3EE', label: 'Moderate risk' },
  { from: 41, to: 60, color: '#F59E0B', label: 'Elevated risk' },
  { from: 61, to: 80, color: '#F97316', label: 'High risk' },
  { from: 81, to: 100, color: '#EF4444', label: 'Critical risk' },
];
