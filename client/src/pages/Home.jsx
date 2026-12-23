import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, FileSearch, Globe, ShieldAlert } from 'lucide-react';
import DropzoneUpload from '../components/upload/DropzoneUpload';
import {
  extractImageOcr,
  startAnalysis,
  uploadAndAnalyzeBatch,
  uploadOfferLetter,
} from '../services/api';

const CAPABILITIES = [
  {
    icon: FileSearch,
    title: 'Document & OCR Forensics',
    desc: 'Extracts salary, CIN, GSTIN, and recruiter details from PDF, DOCX, or scanned images while inspecting PDF metadata and QR payloads.',
  },
  {
    icon: Globe,
    title: 'Live Domain, DNS & Website Checks',
    desc: 'Queries RDAP/WHOIS domain age, TLS certificates, MX/SPF/DKIM/DMARC records, and official company website consistency.',
  },
  {
    icon: ShieldAlert,
    title: 'Fraud Pattern & Cross-Verification',
    desc: 'Flags advance-fee demands, personal UPI transfers, lookalike domains, and contradictions without inventing unverified claims.',
  },
];

export default function Home() {
  const navigate = useNavigate();
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [errorMessage, setErrorMessage] = useState('');
  const [ocrScanId, setOcrScanId] = useState(null);
  const [ocrFilename, setOcrFilename] = useState('');
  const [ocrText, setOcrText] = useState('');
  const [ocrExtracted, setOcrExtracted] = useState(false);
  const [ocrMeta, setOcrMeta] = useState(null);
  const [isExtractingOcr, setIsExtractingOcr] = useState(false);
  const [isVerifyingOcr, setIsVerifyingOcr] = useState(false);

  const selectedFile = selectedFiles.length === 1 ? selectedFiles[0] : null;

  const resetOcrState = () => {
    setOcrScanId(null);
    setOcrFilename('');
    setOcrText('');
    setOcrExtracted(false);
    setOcrMeta(null);
    setIsExtractingOcr(false);
    setIsVerifyingOcr(false);
  };

  const handleSelectFiles = (incomingFiles) => {
    const incoming = Array.isArray(incomingFiles) ? incomingFiles : [incomingFiles];
    setSelectedFiles((prev) => {
      const merged = [...prev];
      incoming.forEach((f) => {
        const exists = merged.some(
          (m) => m.name === f.name && m.size === f.size && m.lastModified === f.lastModified
        );
        if (!exists && merged.length < 15) {
          merged.push(f);
        }
      });
      return merged;
    });
    resetOcrState();
  };

  const handleRemoveFile = (index) => {
    if (typeof index === 'number') {
      setSelectedFiles((prev) => prev.filter((_, idx) => idx !== index));
    } else {
      setSelectedFiles([]);
    }
    setErrorMessage('');
    resetOcrState();
  };

  const handleClearFiles = () => {
    setSelectedFiles([]);
    setErrorMessage('');
    resetOcrState();
  };

  const handleBatchAnalyze = async () => {
    if (selectedFiles.length < 2) return;
    setErrorMessage('');
    setIsUploading(true);
    setUploadProgress(0);

    try {
      const batchRes = await uploadAndAnalyzeBatch(selectedFiles, setUploadProgress);
      navigate(`/compare/${batchRes.batch_id}`);
    } catch (err) {
      const detail =
        err.response?.data?.detail ||
        err.message ||
        'Failed to upload offer letters for batch comparison.';
      setErrorMessage(detail);
      setIsUploading(false);
    }
  };

  const handleAnalyze = async () => {
    if (!selectedFile) return;
    setErrorMessage('');
    setIsUploading(true);
    setUploadProgress(0);

    try {
      const uploadRes = await uploadOfferLetter(selectedFile, setUploadProgress);
      await startAnalysis(uploadRes.scan_id);
      navigate(`/analyze/${uploadRes.scan_id}`, {
        state: { filename: uploadRes.filename },
      });
    } catch (err) {
      const detail =
        err.response?.data?.detail ||
        err.message ||
        'Failed to upload offer letter for verification.';
      setErrorMessage(detail);
      setIsUploading(false);
    }
  };

  const handleExtractOcr = async () => {
    if (!selectedFile) return;
    setErrorMessage('');
    setIsExtractingOcr(true);

    try {
      let scanId = ocrScanId;
      let filename = ocrFilename;
      if (!scanId) {
        setIsUploading(true);
        setUploadProgress(0);
        const uploadRes = await uploadOfferLetter(selectedFile, setUploadProgress);
        scanId = uploadRes.scan_id;
        filename = uploadRes.filename;
        setOcrScanId(scanId);
        setOcrFilename(filename);
        setIsUploading(false);
      }

      const ocrRes = await extractImageOcr(scanId);
      setOcrText(ocrRes.text || '');
      setOcrExtracted(true);
      setOcrMeta({
        method: ocrRes.method || 'ocr',
        rotationCorrectedDeg: ocrRes.rotation_corrected_deg || 0,
      });
    } catch (err) {
      const detail =
        err.response?.data?.detail ||
        err.message ||
        'Could not extract readable text from the image. Please try a clearer image.';
      setErrorMessage(detail);
      setOcrExtracted(false);
    } finally {
      setIsUploading(false);
      setIsExtractingOcr(false);
    }
  };

  const handleVerifyOcr = async () => {
    if (!ocrScanId) return;
    if (!ocrText.trim()) {
      setErrorMessage('Extracted text cannot be empty. Please review or re-extract the image text.');
      return;
    }

    setErrorMessage('');
    setIsVerifyingOcr(true);

    try {
      await startAnalysis(ocrScanId, ocrText);
      navigate(`/analyze/${ocrScanId}`, {
        state: { filename: ocrFilename || selectedFile?.name },
      });
    } catch (err) {
      const detail =
        err.response?.data?.detail ||
        err.message ||
        'Failed to verify extracted offer letter text.';
      setErrorMessage(detail);
      setIsVerifyingOcr(false);
    }
  };

  return (
    <div className="app-container py-10 sm:py-12">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-start">
        {/* Left narrative column */}
        <div className="lg:col-span-5 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-navy-850 border border-slateborder text-xs font-mono text-cyanaccent-400">
            <CheckCircle2 className="w-3.5 h-3.5" />
            Real-Time Evidence-Driven Verification
          </div>

          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-white leading-tight">
            Verify Before You Trust.
          </h1>

          <p className="text-sm sm:text-base text-slate-300 leading-relaxed">
            Upload an employment offer letter to perform live forensic document checks,
            corporate registration validation, domain and email authentication audits, and
            recruitment fraud detection with an explainable authenticity report.
          </p>

          <div className="space-y-3 pt-2">
            {CAPABILITIES.map((cap) => {
              const Icon = cap.icon;
              return (
                <div key={cap.title} className="cyber-card p-4 flex items-start gap-3.5">
                  <div className="w-9 h-9 rounded-md bg-navy-800 border border-slateborder flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4 text-electric-400" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-white">{cap.title}</h3>
                    <p className="text-xs text-slate-400 mt-1 leading-relaxed">{cap.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right upload interface */}
        <div className="lg:col-span-7">
          <DropzoneUpload
            selectedFiles={selectedFiles}
            onSelectFiles={handleSelectFiles}
            onRemoveFile={handleRemoveFile}
            onClearFiles={handleClearFiles}
            onAnalyze={handleAnalyze}
            onBatchAnalyze={handleBatchAnalyze}
            onExtractOcr={handleExtractOcr}
            onVerifyOcr={handleVerifyOcr}
            ocrText={ocrText}
            onOcrTextChange={setOcrText}
            ocrExtracted={ocrExtracted}
            ocrMeta={ocrMeta}
            isUploading={isUploading}
            isExtractingOcr={isExtractingOcr}
            isVerifyingOcr={isVerifyingOcr}
            uploadProgress={uploadProgress}
            errorMessage={errorMessage}
            onValidationError={setErrorMessage}
          />
        </div>
      </div>
    </div>
  );
}
