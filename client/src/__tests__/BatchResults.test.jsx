import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import BatchResults from '../pages/BatchResults';
import * as api from '../services/api';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getBatchComparison: vi.fn(),
  };
});

describe('BatchResults comparison dashboard', () => {
  it('renders comparison metrics, table, scores, and recommended best offer', async () => {
    api.getBatchComparison.mockResolvedValueOnce({
      batch_id: 'batch_100',
      status: 'completed',
      total_documents: 3,
      successfully_analysed: 2,
      failed_documents: 1,
      genuine_offers_count: 1,
      overall_progress: 100,
      comparison_ready: true,
      documents: [
        {
          scan_id: 'scan_a',
          filename: 'acme_offer.pdf',
          status: 'completed',
          is_offer_letter: true,
          verdict: 'Genuine Offer Letter',
          authenticity_score: 88.5,
          authenticity_classification: 'High authenticity confidence',
          offer_quality_score: 84.0,
          fraud_risk_score: 5.0,
          fraud_risk_classification: 'Low risk',
          company_name: 'Acme Technologies Pvt Ltd',
          job_role: 'Software Engineer',
          salary_package: 'INR 12,00,000',
          joining_date: '01 Dec 2026',
          positive_indicators: [{ title: 'OFFICIAL WEBSITE', detail: 'HTTP 200' }],
          suspicious_indicators: [],
          missing_details: [],
          score_factors: ['1 positive verification indicator(s): Official Website'],
        },
        {
          scan_id: 'scan_b',
          filename: 'scam_offer.png',
          status: 'completed',
          is_offer_letter: true,
          verdict: 'Fake Offer Letter',
          authenticity_score: 22.0,
          authenticity_classification: 'Low authenticity confidence',
          offer_quality_score: 30.0,
          fraud_risk_score: 75.0,
          fraud_risk_classification: 'High risk',
          company_name: 'Fake Corp',
          job_role: 'Data Entry',
          salary_package: 'INR 50,00,000',
          joining_date: null,
          positive_indicators: [],
          suspicious_indicators: [{ title: 'ADVANCE FEE', severity: 'Critical', detail: 'Deposit asked' }],
          missing_details: ['Joining Date'],
          score_factors: ['1 suspicious indicator(s): Advance Fee'],
        },
        {
          scan_id: null,
          filename: 'broken.jpg',
          status: 'failed',
          error: 'Invalid JPEG header',
        },
      ],
      recommendation: {
        has_recommendation: true,
        recommended_scan_id: 'scan_a',
        recommended_filename: 'acme_offer.pdf',
        headline: 'Recommended: acme_offer.pdf (Acme Technologies Pvt Ltd — 88.5% Authenticity)',
        reasons: ['Highest overall authenticity indicator score (88.5%).'],
        strengths: ['Official Website: HTTP 200'],
        remaining_concerns: ['Confirm Offer ID directly with HR.'],
      },
    });

    render(
      <MemoryRouter initialEntries={['/compare/batch_100']}>
        <Routes>
          <Route path="/compare/:batchId" element={<BatchResults />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Multi-Offer Verification & Comparison Report/i)).toBeInTheDocument();
    });

    expect(screen.getByText(/Recommended: acme_offer\.pdf/i)).toBeInTheDocument();
    expect(screen.getByText('Side-by-Side Offer Comparison Table')).toBeInTheDocument();
    expect(screen.getAllByText('Invalid JPEG header').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('View Detailed Analysis').length).toBe(2);
  });

  it('displays No sufficiently trustworthy offer found when all uploads fail credibility checks', async () => {
    api.getBatchComparison.mockResolvedValueOnce({
      batch_id: 'batch_200',
      status: 'completed',
      total_documents: 2,
      successfully_analysed: 2,
      failed_documents: 0,
      genuine_offers_count: 0,
      overall_progress: 100,
      comparison_ready: true,
      documents: [
        {
          scan_id: 'scan_x',
          filename: 'fake_x.pdf',
          status: 'completed',
          is_offer_letter: true,
          verdict: 'Fake Offer Letter',
          authenticity_score: 34.0,
          authenticity_classification: 'Low authenticity confidence',
          offer_quality_score: 40.0,
          fraud_risk_score: 65.0,
          fraud_risk_classification: 'High risk',
          positive_indicators: [],
          suspicious_indicators: [{ title: 'FREE WEBMAIL', severity: 'High' }],
          missing_details: ['Company Website'],
          score_factors: ['Low authenticity confidence'],
        },
        {
          scan_id: 'scan_y',
          filename: 'fake_y.png',
          status: 'completed',
          is_offer_letter: true,
          verdict: 'Fake Offer Letter',
          authenticity_score: 41.0,
          authenticity_classification: 'Low authenticity confidence',
          offer_quality_score: 45.0,
          fraud_risk_score: 50.0,
          fraud_risk_classification: 'Elevated risk',
          positive_indicators: [],
          suspicious_indicators: [],
          missing_details: ['Company Website'],
          score_factors: ['Below threshold'],
        },
      ],
      recommendation: {
        has_recommendation: false,
        recommended_scan_id: null,
        recommended_filename: null,
        headline: 'No sufficiently trustworthy offer found.',
        reasons: ['None of the uploaded offer letters met the minimum authenticity (>65%), safety, and evidence requirements.'],
        strengths: [],
        remaining_concerns: ['Verify company registration manually.'],
      },
    });

    render(
      <MemoryRouter initialEntries={['/compare/batch_200']}>
        <Routes>
          <Route path="/compare/:batchId" element={<BatchResults />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('No sufficiently trustworthy offer found.')).toBeInTheDocument();
    });
  });
});
