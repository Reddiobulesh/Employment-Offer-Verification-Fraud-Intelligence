import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  FileCheck2,
  FileText,
  Image as ImageIcon,
  Layers,
  Loader2,
  Lock,
  Plus,
  RotateCcw,
  ScanText,
  Shield,
  ShieldCheck,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { formatFileSize } from '../../utils/formatters';

const ALLOWED_EXTENSIONS = ['pdf', 'docx', 'jpg', 'jpeg', 'png'];
const MAX_SIZE_BYTES = 10 * 1024 * 1024; // 10 MB
const MAX_BATCH_FILES = 15;

export default function DropzoneUpload({
  selectedFiles = [],
  onSelectFiles,
  onRemoveFile,
  onClearFiles,
  onAnalyze,
  onBatchAnalyze,
  onExtractOcr,
  onVerifyOcr,
  ocrText = '',
  onOcrTextChange,
  ocrExtracted = false,
  ocrMeta = null,
  isUploading = false,
  isExtractingOcr = false,
  isVerifyingOcr = false,
  uploadProgress = 0,
  errorMessage,
  onValidationError,
}) {
  const inputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState(null);

  const selectedFile = selectedFiles.length === 1 ? selectedFiles[0] : null;
  const isBatchMode = selectedFiles.length > 1;
  const fileExt = selectedFile?.name.split('.').pop()?.toLowerCase();
  const isImage = ['jpg', 'jpeg', 'png'].includes(fileExt);
  const isBusy = isUploading || isExtractingOcr || isVerifyingOcr;
  const ocrLineCount = ocrText.trim() ? ocrText.trim().split(/\r?\n/).length : 0;

  useEffect(() => {
    if (selectedFile && ['jpg', 'jpeg', 'png'].includes(selectedFile.name.split('.').pop()?.toLowerCase())) {
      const url = URL.createObjectURL(selectedFile);
      setPreviewUrl(url);
      return () => URL.revokeObjectURL(url);
    }
    setPreviewUrl(null);
    return undefined;
  }, [selectedFile]);

  const handleFileCandidates = (fileList) => {
    const candidates = Array.from(fileList || []);
    if (!candidates.length) return;

    const valid = [];
    const errors = [];

    for (const file of candidates) {
      const ext = file.name.split('.').pop()?.toLowerCase() || '';
      if (!ALLOWED_EXTENSIONS.includes(ext)) {
        errors.push(`Unsupported file format '.${ext}' (${file.name}). Please upload PDF, DOCX, JPG, or PNG files.`);
        continue;
      }
      if (file.size === 0) {
        errors.push(`The selected file '${file.name}' is empty.`);
        continue;
      }
      if (file.size > MAX_SIZE_BYTES) {
        errors.push(`'${file.name}' (${formatFileSize(file.size)}) exceeds the 10 MB maximum limit.`);
        continue;
      }
      valid.push(file);
    }

    if (selectedFiles.length + valid.length > MAX_BATCH_FILES) {
      errors.push(`You can compare up to ${MAX_BATCH_FILES} files in a single batch.`);
    }

    onValidationError(errors[0] || '');
    if (valid.length > 0) {
      onSelectFiles?.(valid);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    handleFileCandidates(e.dataTransfer.files);
  };

  const handleRemoveSingle = () => {
    if (inputRef.current) {
      inputRef.current.value = '';
    }
    onRemoveFile?.(0);
  };

  return (
    <div className="cyber-panel p-6 sm:p-8">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
          Offer Letter Submission
        </h2>
        <span className="text-xs font-mono text-slate-400">
          PDF · DOCX · JPG · PNG (Max 10 MB each)
        </span>
      </div>

      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".pdf,.docx,.jpg,.jpeg,.png"
        className="hidden"
        data-testid="file-input"
        onChange={(e) => {
          handleFileCandidates(e.target.files);
          if (e.target) e.target.value = '';
        }}
      />

      {selectedFiles.length === 0 ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`border-2 border-dashed rounded-lg p-8 sm:p-10 text-center transition-colors ${
            isDragging
              ? 'border-electric-400 bg-electric-500/10'
              : 'border-slateborder bg-navy-950/60 hover:border-electric-500/60'
          }`}
        >
          <div className="w-12 h-12 rounded-lg bg-navy-800 border border-slateborder flex items-center justify-center mx-auto mb-4">
            <UploadCloud className="w-6 h-6 text-electric-400" />
          </div>
          <p className="text-sm font-medium text-white mb-1">
            Drag and drop one or multiple offer letters here
          </p>
          <p className="text-xs text-slate-400 mb-5">
            Upload a single PDF/image or select multiple PDFs &amp; images to verify, score, and compare side-by-side
          </p>
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="px-4 py-2.5 rounded-md text-xs font-semibold bg-electric-600 hover:bg-electric-500 text-white transition-colors"
          >
            Browse Files
          </button>
        </div>
      ) : isBatchMode ? (
        <div className="cyber-card p-5 space-y-4" data-testid="multi-file-queue">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slateborder/70 pb-3">
            <div className="flex items-center gap-2 text-cyanaccent-400">
              <Layers className="w-4 h-4 shrink-0" />
              <span className="text-xs font-semibold uppercase tracking-wider">
                {selectedFiles.length} Offer Letters Selected · Comparison Mode
              </span>
            </div>
            {!isBusy && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => inputRef.current?.click()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs text-slate-200 hover:bg-navy-800 border border-slateborder transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" /> Add More
                </button>
                <button
                  type="button"
                  onClick={onClearFiles}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs text-slate-300 hover:text-red-400 border border-slateborder transition-colors"
                >
                  Clear All
                </button>
              </div>
            )}
          </div>

          <ul className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {selectedFiles.map((file, idx) => {
              const ext = file.name.split('.').pop()?.toLowerCase() || '';
              const fileIsImg = ['jpg', 'jpeg', 'png'].includes(ext);
              return (
                <li
                  key={`${file.name}-${file.size}-${idx}`}
                  className="flex items-center justify-between gap-3 rounded-md border border-slateborder bg-navy-950/70 px-3 py-2.5"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {fileIsImg ? (
                      <ImageIcon className="w-4 h-4 text-cyanaccent-400 shrink-0" />
                    ) : (
                      <FileText className="w-4 h-4 text-electric-400 shrink-0" />
                    )}
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-white truncate" title={file.name}>
                        {file.name}
                      </p>
                      <p className="text-[11px] font-mono text-slate-400">
                        {formatFileSize(file.size)} · {ext.toUpperCase()}
                      </p>
                    </div>
                  </div>
                  {!isBusy && (
                    <button
                      type="button"
                      onClick={() => onRemoveFile?.(idx)}
                      aria-label={`Remove ${file.name}`}
                      className="p-1.5 rounded text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition-colors shrink-0"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </li>
              );
            })}
          </ul>

          {isUploading && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-xs font-mono text-slate-300">
                <span className="inline-flex items-center gap-2">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-cyanaccent-400" />
                  Uploading {selectedFiles.length} offer letters for analysis...
                </span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="h-2 bg-navy-950 rounded-full overflow-hidden border border-slateborder">
                <div
                  className="h-full bg-electric-500 transition-all duration-200"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}

          <button
            type="button"
            disabled={isBusy}
            onClick={onBatchAnalyze}
            className="w-full py-3 px-4 rounded-md text-sm font-semibold bg-electric-600 hover:bg-electric-500 disabled:opacity-60 disabled:cursor-not-allowed text-white transition-colors inline-flex items-center justify-center gap-2"
          >
            {isUploading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Uploading &amp; Analyzing {selectedFiles.length} Files...
              </>
            ) : (
              <>
                <Layers className="w-4 h-4" />
                Analyze &amp; Compare {selectedFiles.length} Offer Letters
              </>
            )}
          </button>
        </div>
      ) : (
        <div className="cyber-card p-5 space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3.5 min-w-0">
              <div className="w-11 h-11 rounded-md bg-navy-800 border border-slateborder flex items-center justify-center shrink-0">
                {isImage ? (
                  <ImageIcon className="w-5 h-5 text-cyanaccent-400" />
                ) : (
                  <FileText className="w-5 h-5 text-electric-400" />
                )}
              </div>
              <div className="min-w-0">
                <p className="text-sm font-medium text-white truncate" title={selectedFile.name}>
                  {selectedFile.name}
                </p>
                <div className="flex items-center gap-3 mt-1 text-xs text-slate-400 font-mono">
                  <span>{formatFileSize(selectedFile.size)}</span>
                  <span className="uppercase">{fileExt}</span>
                  <span className="inline-flex items-center gap-1 text-emerald-400">
                    <FileCheck2 className="w-3.5 h-3.5" /> Validated
                  </span>
                </div>
              </div>
            </div>

            {!isBusy && (
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => inputRef.current?.click()}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded text-xs text-slate-200 hover:bg-navy-800 border border-slateborder transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add More
                </button>
                <button
                  type="button"
                  onClick={handleRemoveSingle}
                  aria-label="Remove selected file"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded text-xs text-slate-300 hover:text-red-400 hover:bg-red-500/10 border border-slateborder transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Remove
                </button>
              </div>
            )}
          </div>

          {previewUrl && (
            <div className="rounded-md overflow-hidden border border-slateborder bg-navy-950 max-h-56 flex items-center justify-center">
              <img
                src={previewUrl}
                alt="Selected offer letter preview"
                className="max-h-56 object-contain"
              />
            </div>
          )}

          {(isUploading || isExtractingOcr) && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-xs font-mono text-slate-300">
                <span className="inline-flex items-center gap-2">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-cyanaccent-400" />
                  {isUploading
                    ? 'Uploading securely...'
                    : 'Running OCR & image preprocessing...'}
                </span>
                {isUploading && <span>{uploadProgress}%</span>}
              </div>
              {isUploading && (
                <div className="h-2 bg-navy-950 rounded-full overflow-hidden border border-slateborder">
                  <div
                    className="h-full bg-electric-500 transition-all duration-200"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              )}
            </div>
          )}

          {!isImage && !ocrExtracted ? (
            <div className="flex flex-col sm:flex-row gap-2.5">
              <button
                type="button"
                disabled={isBusy}
                onClick={onAnalyze}
                className="flex-1 py-3 px-4 rounded-md text-sm font-semibold bg-electric-600 hover:bg-electric-500 disabled:opacity-60 disabled:cursor-not-allowed text-white transition-colors"
              >
                {isUploading ? 'Uploading & Initializing Verification...' : 'Analyze Offer Letter'}
              </button>
              <button
                type="button"
                disabled={isBusy}
                onClick={onExtractOcr}
                className="py-3 px-4 rounded-md text-xs font-semibold border border-slateborder bg-navy-900 hover:bg-navy-800 disabled:opacity-60 disabled:cursor-not-allowed text-slate-200 transition-colors inline-flex items-center justify-center gap-1.5"
              >
                <ScanText className="w-3.5 h-3.5" />
                Convert &amp; Preview Text
              </button>
            </div>
          ) : !ocrExtracted ? (
            <button
              type="button"
              disabled={isBusy}
              onClick={onExtractOcr}
              className="w-full py-3 px-4 rounded-md text-sm font-semibold bg-electric-600 hover:bg-electric-500 disabled:opacity-60 disabled:cursor-not-allowed text-white transition-colors inline-flex items-center justify-center gap-2"
            >
              {isBusy ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Extracting Text via OCR...
                </>
              ) : (
                <>
                  <ScanText className="w-4 h-4" />
                  Extract Text (OCR)
                </>
              )}
            </button>
          ) : (
            <div className="space-y-3 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label
                  htmlFor="ocr-extracted-text"
                  className="text-xs font-semibold uppercase tracking-wider text-cyanaccent-400"
                >
                  Extracted Text (Review &amp; Edit Before Verification)
                </label>
                <div className="flex items-center gap-2 text-xs font-mono text-slate-400">
                  <span>{ocrText.length} chars</span>
                  <span>·</span>
                  <span>{ocrLineCount} lines</span>
                  {ocrMeta && Math.abs(ocrMeta.rotationCorrectedDeg || 0) >= 0.5 && (
                    <>
                      <span>·</span>
                      <span className="text-emerald-400">
                        Deskewed {ocrMeta.rotationCorrectedDeg}&deg;
                      </span>
                    </>
                  )}
                </div>
              </div>

              <textarea
                id="ocr-extracted-text"
                data-testid="ocr-textarea"
                rows={9}
                value={ocrText}
                disabled={isBusy}
                onChange={(e) => onOcrTextChange?.(e.target.value)}
                placeholder="Extracted offer letter text will appear here..."
                className="w-full rounded-md border border-slateborder bg-navy-950 p-3 text-xs font-mono text-slate-100 leading-relaxed focus:outline-none focus:border-electric-500 disabled:opacity-60 resize-y"
              />

              <p className="text-xs text-slate-400">
                Review and correct any OCR misreads (company name, website, domain, or salary) above before verifying.
              </p>

              <div className="flex flex-col sm:flex-row gap-2.5">
                <button
                  type="button"
                  disabled={isBusy || !ocrText.trim()}
                  onClick={onVerifyOcr}
                  className="flex-1 py-3 px-4 rounded-md text-sm font-semibold bg-electric-600 hover:bg-electric-500 disabled:opacity-60 disabled:cursor-not-allowed text-white transition-colors inline-flex items-center justify-center gap-2"
                >
                  {isVerifyingOcr ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Verifying Offer Letter...
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="w-4 h-4" />
                      Verify Offer Letter
                    </>
                  )}
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={onExtractOcr}
                  className="py-3 px-4 rounded-md text-xs font-semibold border border-slateborder bg-navy-900 hover:bg-navy-800 disabled:opacity-60 disabled:cursor-not-allowed text-slate-200 transition-colors inline-flex items-center justify-center gap-1.5"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Re-Extract Text
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {errorMessage && (
        <div
          role="alert"
          className="mt-4 p-3 rounded-md bg-red-500/10 border border-red-500/30 flex items-start gap-2.5 text-xs text-red-300"
        >
          <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
          <span>{errorMessage}</span>
        </div>
      )}

      <div className="mt-5 pt-4 border-t border-slateborder/70 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-slate-400">
        <div className="flex items-start gap-2">
          <Lock className="w-4 h-4 text-cyanaccent-400 shrink-0 mt-0.5" />
          <span>
            Strict MIME &amp; header validation; documents are never exposed publicly and auto-delete after processing.
          </span>
        </div>
        <div className="flex items-start gap-2">
          <Shield className="w-4 h-4 text-electric-400 shrink-0 mt-0.5" />
          <span>
            No registration required. Analysis runs across 18 real-time forensic, DNS, domain, and registry checks.
          </span>
        </div>
      </div>
    </div>
  );
}
