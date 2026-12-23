import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Home from '../pages/Home';
import * as api from '../services/api';

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

vi.mock('../services/api', () => ({
  uploadOfferLetter: vi.fn(),
  extractImageOcr: vi.fn(),
  startAnalysis: vi.fn(),
  uploadAndAnalyzeBatch: vi.fn(),
}));

describe('Home upload interface', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    if (!globalThis.URL.createObjectURL) {
      globalThis.URL.createObjectURL = vi.fn(() => 'blob:preview');
    }
    if (!globalThis.URL.revokeObjectURL) {
      globalThis.URL.revokeObjectURL = vi.fn();
    }
  });

  it('renders main heading and upload controls', () => {
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    );
    expect(screen.getByText('Verify Before You Trust.')).toBeInTheDocument();
    expect(screen.getByText('Browse Files')).toBeInTheDocument();
  });

  it('rejects unsupported file extensions and accepts valid PDF', () => {
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    );
    const input = screen.getByTestId('file-input');

    const badFile = new File(['abc'], 'script.txt', { type: 'text/plain' });
    fireEvent.change(input, { target: { files: [badFile] } });
    expect(screen.getByRole('alert')).toHaveTextContent('Unsupported file format');

    const goodFile = new File(['%PDF-1.4 sample'], 'offer.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [goodFile] } });
    expect(screen.getByText('offer.pdf')).toBeInTheDocument();
    expect(screen.getByText('Analyze Offer Letter')).toBeInTheDocument();
  });

  it('extracts OCR text for uploaded image, lets user edit text, and submits edited text for verification', async () => {
    api.uploadOfferLetter.mockResolvedValue({
      scan_id: 'scan-img-1',
      filename: 'offer-scan.png',
    });
    api.extractImageOcr.mockResolvedValue({
      scan_id: 'scan-img-1',
      filename: 'offer-scan.png',
      text: 'Offer of Employment at Acme Corp',
      method: 'ocr',
      rotation_corrected_deg: 2.4,
    });
    api.startAnalysis.mockResolvedValue({
      scan_id: 'scan-img-1',
      status: 'queued',
    });

    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    );

    const input = screen.getByTestId('file-input');
    const imgFile = new File(['fake-png'], 'offer-scan.png', { type: 'image/png' });
    fireEvent.change(input, { target: { files: [imgFile] } });

    expect(screen.getByText('offer-scan.png')).toBeInTheDocument();
    const extractBtn = screen.getByRole('button', { name: /Extract Text \(OCR\)/i });
    fireEvent.click(extractBtn);

    const textarea = await screen.findByTestId('ocr-textarea');
    expect(textarea).toHaveValue('Offer of Employment at Acme Corp');
    expect(screen.getByText(/Deskewed 2\.4/i)).toBeInTheDocument();

    fireEvent.change(textarea, {
      target: { value: 'Offer of Employment at Acme Corp - Verified CTC 12 LPA' },
    });

    const verifyBtn = screen.getByRole('button', { name: /Verify Offer Letter/i });
    fireEvent.click(verifyBtn);

    await waitFor(() => {
      expect(api.startAnalysis).toHaveBeenCalledWith(
        'scan-img-1',
        'Offer of Employment at Acme Corp - Verified CTC 12 LPA'
      );
      expect(mockNavigate).toHaveBeenCalledWith('/analyze/scan-img-1', {
        state: { filename: 'offer-scan.png' },
      });
    });
  });

  it('displays error message when uploaded image is unclear or yields no OCR text', async () => {
    api.uploadOfferLetter.mockResolvedValue({
      scan_id: 'scan-blur-1',
      filename: 'blurry.jpg',
    });
    api.extractImageOcr.mockRejectedValue({
      response: {
        data: {
          detail: 'No readable text was detected in the image. Please upload a clearer image.',
        },
      },
    });

    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    );

    const input = screen.getByTestId('file-input');
    const imgFile = new File(['fake-jpg'], 'blurry.jpg', { type: 'image/jpeg' });
    fireEvent.change(input, { target: { files: [imgFile] } });

    fireEvent.click(screen.getByRole('button', { name: /Extract Text \(OCR\)/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        'No readable text was detected in the image'
      );
    });
    expect(screen.queryByTestId('ocr-textarea')).not.toBeInTheDocument();
  });

  it('supports selecting multiple mixed PDF & image files, removing one, and launching batch comparison', async () => {
    api.uploadAndAnalyzeBatch.mockResolvedValue({
      batch_id: 'batch_abc123',
      total_documents: 2,
    });

    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    );

    const input = screen.getByTestId('file-input');
    const pdf1 = new File(['%PDF-1.4 offer1'], 'offer_acme.pdf', { type: 'application/pdf' });
    const pdf2 = new File(['%PDF-1.4 offer2'], 'offer_beta.pdf', { type: 'application/pdf' });
    const img1 = new File(['fake-png'], 'offer_scan.png', { type: 'image/png' });

    fireEvent.change(input, { target: { files: [pdf1, pdf2, img1] } });

    expect(screen.getByTestId('multi-file-queue')).toBeInTheDocument();
    expect(screen.getByText('offer_acme.pdf')).toBeInTheDocument();
    expect(screen.getByText('offer_beta.pdf')).toBeInTheDocument();
    expect(screen.getByText('offer_scan.png')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Remove offer_beta.pdf' }));
    expect(screen.queryByText('offer_beta.pdf')).not.toBeInTheDocument();

    const compareBtn = screen.getByRole('button', { name: /Analyze & Compare 2 Offer Letters/i });
    fireEvent.click(compareBtn);

    await waitFor(() => {
      expect(api.uploadAndAnalyzeBatch).toHaveBeenCalledTimes(1);
      expect(mockNavigate).toHaveBeenCalledWith('/compare/batch_abc123');
    });
  });
});
