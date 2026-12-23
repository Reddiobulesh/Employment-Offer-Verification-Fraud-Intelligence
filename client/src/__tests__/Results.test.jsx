import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import Results from '../pages/Results';
import * as api from '../services/api';

vi.mock('../services/api', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    getScanResults: vi.fn(),
  };
});

describe('Results dashboard', () => {
  it('renders Fake Offer Letter with point contributions out of 100%', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_1', original_filename: 'sample_offer.pdf' },
      summary: {
        scan_id: 'scan_1',
        document_name: 'sample_offer.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 42.0,
        authenticity_classification: 'Suspicious',
        fraud_risk_score: 74.0,
        fraud_risk_classification: 'High risk',
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING THE OFFICIAL WEBSITE',
            category: 'website_domain',
            evidence_reliability: 'High',
            verified_external_information: 'HTTP 200 | HTTPS: True',
            explanation: 'Website responded over HTTPS.',
          },
        ],
        suspicious: [
          {
            id: 's1',
            title: 'REGISTRATION FEE REQUEST',
            category: 'fraud_indicators',
            severity: 'Critical',
            actual_extracted_value: 'registration fee of Rs 2500',
            why_suspicious: 'Employers do not charge upfront fees.',
          },
        ],
        unverified: [],
      },
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_1']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('sample_offer.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Fake Offer Letter')).toBeInTheDocument();
    expect(screen.getByLabelText('Overall Score (Out of 100%): 42.5%')).toBeInTheDocument();
    expect(screen.getByText('Verified Points Total: 42.5% / 100%')).toBeInTheDocument();
    expect(screen.getByText('Verified Points')).toBeInTheDocument();
    expect(screen.getByText('+42.5%')).toBeInTheDocument();
    expect(screen.getByText('Suspicious Points')).toBeInTheDocument();
    expect(screen.getByText('1 · -57.5% / 100%')).toBeInTheDocument();
    expect(screen.getByText('Critical · -57.5%')).toBeInTheDocument();
    expect(screen.getByText('Employers do not charge upfront fees.')).toBeInTheDocument();
    expect(screen.getByText('Download PDF Report')).toBeInTheDocument();
  });

  it('renders Genuine Offer Letter with weighted point contributions summing to score', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_2', original_filename: 'genuine_offer.pdf' },
      summary: {
        scan_id: 'scan_2',
        document_name: 'genuine_offer.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 78.5,
        authenticity_classification: 'Likely genuine',
        fraud_risk_score: 5.0,
        fraud_risk_classification: 'Low risk',
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING THE OFFICIAL WEBSITE',
            category: 'website_domain',
            evidence_reliability: 'High',
            verified_external_information: 'HTTP 200 | HTTPS: True',
            explanation: 'Website responded over HTTPS.',
          },
          {
            id: 't2',
            title: 'CHECKING SALARY CONSISTENCY',
            category: 'salary_consistency',
            evidence_reliability: 'High',
            verified_external_information: 'Consistent with market range',
            explanation: 'Salary matches role benchmark.',
          },
        ],
        suspicious: [],
        unverified: [],
      },
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_2']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('genuine_offer.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Genuine Offer Letter')).toBeInTheDocument();
    expect(screen.getByText('2 · +78.5% / 100%')).toBeInTheDocument();
    expect(screen.getByText('+52.3%')).toBeInTheDocument();
    expect(screen.getByText('+26.2%')).toBeInTheDocument();
    expect(screen.getByText('No suspicious indicators or fraud patterns were detected.')).toBeInTheDocument();
  });

  it('renders suspicious points and total -% when Fake Offer Letter has failed/unverified checks only', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_3', original_filename: 'unreadable_fake.pdf' },
      summary: {
        scan_id: 'scan_3',
        document_name: 'unreadable_fake.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 35.0,
        authenticity_classification: 'Low authenticity confidence',
        fraud_risk_score: 16.0,
        fraud_risk_classification: 'Low risk',
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING DOCUMENT INTEGRITY',
            category: 'document_forensics',
            evidence_reliability: 'Medium',
            verified_external_information: 'Font check passed',
            explanation: 'Clean fonts.',
          },
        ],
        suspicious: [],
        unverified: [
          {
            id: 'u1',
            title: 'CHECKING COMPANY REGISTRATION',
            category: 'company_registration',
            explanation: 'No registration details could be verified.',
          },
        ],
      },
      verification_steps: [
        {
          check_id: 'official_website',
          check_name: 'Checking the official website',
          category: 'website_domain',
          status: 'Failed',
          explanation: 'Website failed to open.',
        },
      ],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_3']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('unreadable_fake.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Fake Offer Letter')).toBeInTheDocument();
    expect(screen.getByText('1 · +35.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('1 · -65.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('Medium · -65.0%')).toBeInTheDocument();
    expect(screen.getByText('Website failed to open.')).toBeInTheDocument();
  });

  it('renders 0% and This Is Not an Offer Letter when uploaded file is a resume or non-offer document', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_4', original_filename: 'my_resume.pdf' },
      summary: {
        scan_id: 'scan_4',
        document_name: 'my_resume.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 0.0,
        authenticity_classification: 'Not an Offer Letter',
        fraud_risk_score: 0.0,
        is_offer_letter: false,
        document_type_note: 'This document appears to be a Resume / CV rather than an employment offer letter.',
      },
      findings: {
        trusted: [],
        suspicious: [
          {
            id: 'not_offer_letter',
            title: 'NOT AN OFFER LETTER',
            severity: 'Critical',
            why_suspicious: 'This document appears to be a Resume / CV rather than an employment offer letter.',
          },
        ],
        unverified: [],
      },
      verification_steps: [],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_4']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('my_resume.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('This Is Not an Offer Letter')).toBeInTheDocument();
    expect(screen.getByLabelText('Overall Score (Out of 100%): 0%')).toBeInTheDocument();
    expect(screen.getByText('0 · +0.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('1 · -100.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('Critical · -100.0%')).toBeInTheDocument();
  });

  it('uses backend per-point score_percentage so verified + suspicious combine to 100%', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_5', original_filename: 'weighted_fake.pdf' },
      summary: {
        scan_id: 'scan_5',
        document_name: 'weighted_fake.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 28.0,
        authenticity_classification: 'Low authenticity confidence',
        fraud_risk_score: 68.0,
        category_breakdown: [{ key: 'fraud_indicators', max_points: 10, earned_points: 0, available_points: 10 }],
      },
      findings: {
        trusted: [
          {
            id: 'trusted_recruiter_mail',
            title: 'RECRUITER MAIL CHECK',
            category: 'email_authenticity',
            evidence_reliability: 'High',
            verified_external_information: 'MX verified',
            explanation: 'MX active.',
            score_percentage: 18.0,
          },
          {
            id: 'trusted_terms_conditions',
            title: 'TERMS & CONDITIONS CHECK',
            category: 'document_forensics',
            evidence_reliability: 'Medium',
            verified_external_information: '3 clauses found',
            explanation: 'T&C clauses found.',
            score_percentage: 10.0,
          },
        ],
        suspicious: [
          {
            id: 'suspicious_fee',
            title: 'ADVANCE PAYMENT DEMAND',
            category: 'fraud_indicators',
            severity: 'Critical',
            actual_extracted_value: 'Rs 3500 deposit',
            why_suspicious: 'Advance fee demand detected.',
            score_percentage: 72.0,
          },
        ],
        unverified: [],
      },
      verification_steps: [],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_5']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('weighted_fake.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Fake Offer Letter')).toBeInTheDocument();
    expect(screen.getByText('2 · +28.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('+18.0%')).toBeInTheDocument();
    expect(screen.getByText('+10.0%')).toBeInTheDocument();
    expect(screen.getByText('1 · -72.0% / 100%')).toBeInTheDocument();
    expect(screen.getByText('Critical · -72.0%')).toBeInTheDocument();
  });

  it('classifies 58.0% as Fake Offer Letter under the 60% threshold', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_6', original_filename: 'borderline_fake.pdf' },
      summary: {
        scan_id: 'scan_6',
        document_name: 'borderline_fake.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 58.0,
        authenticity_classification: 'Suspicious',
        fraud_risk_score: 25.0,
        category_breakdown: [{ key: 'email_authenticity', max_points: 15, earned_points: 0, available_points: 15 }],
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING SALARY CONSISTENCY',
            category: 'salary_consistency',
            evidence_reliability: 'Medium',
            verified_external_information: 'Within range',
            explanation: 'Plausible salary.',
            score_percentage: 58.0,
          },
        ],
        suspicious: [
          {
            id: 's1',
            title: 'HR EMAIL DOMAIN DIFFERS FROM WEBSITE',
            category: 'cross_verification',
            severity: 'High',
            actual_extracted_value: 'hr@gmail.com',
            why_suspicious: 'Free webmail used instead of corporate domain.',
            score_percentage: 42.0,
          },
        ],
        unverified: [],
      },
      verification_steps: [],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_6']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('borderline_fake.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Fake Offer Letter')).toBeInTheDocument();
    expect(screen.getByLabelText('Overall Score (Out of 100%): 58%')).toBeInTheDocument();
  });

  it('classifies 63.0% as Fake Offer Letter under the 65% threshold', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_7', original_filename: 'strict_threshold_fake.pdf' },
      summary: {
        scan_id: 'scan_7',
        document_name: 'strict_threshold_fake.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 63.0,
        authenticity_classification: 'Suspicious',
        fraud_risk_score: 30.0,
        category_breakdown: [{ key: 'website_domain', max_points: 20, earned_points: 0, available_points: 20 }],
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING SALARY CONSISTENCY',
            category: 'salary_consistency',
            evidence_reliability: 'High',
            verified_external_information: 'Within range',
            explanation: 'Plausible salary.',
            score_percentage: 63.0,
          },
        ],
        suspicious: [
          {
            id: 's1',
            title: 'CHECKING THE OFFICIAL WEBSITE — ANOMALY DETECTED',
            category: 'website_domain',
            severity: 'High',
            actual_extracted_value: 'Website not found',
            why_suspicious: 'Official company website could not be verified online.',
            score_percentage: 37.0,
          },
        ],
        unverified: [],
      },
      verification_steps: [],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_7']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('strict_threshold_fake.pdf')).toBeInTheDocument();
    });

    expect(screen.getByText('Fake Offer Letter')).toBeInTheDocument();
    expect(screen.getByLabelText('Overall Score (Out of 100%): 63%')).toBeInTheDocument();
  });

  it('opens and closes the inline View Report preview modal', async () => {
    api.getScanResults.mockResolvedValueOnce({
      scan: { scan_id: 'scan_view', original_filename: 'view_offer.pdf' },
      summary: {
        scan_id: 'scan_view',
        document_name: 'view_offer.pdf',
        analysis_date: '2026-12-22T09:00:00Z',
        authenticity_score: 82.0,
        authenticity_classification: 'Likely genuine',
        fraud_risk_score: 5.0,
      },
      findings: {
        trusted: [
          {
            id: 't1',
            title: 'CHECKING THE OFFICIAL WEBSITE',
            category: 'website_domain',
            evidence_reliability: 'High',
            verified_external_information: 'HTTP 200',
            explanation: 'Website verified.',
            score_percentage: 82.0,
          },
        ],
        suspicious: [],
        unverified: [],
      },
      verification_steps: [],
    });

    render(
      <MemoryRouter initialEntries={['/results/scan_view']}>
        <Routes>
          <Route path="/results/:scanId" element={<Results />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('view_offer.pdf')).toBeInTheDocument();
    });

    const viewBtn = screen.getByRole('button', { name: /View Report/i });
    fireEvent.click(viewBtn);

    const expectedUrl = api.getPdfReportUrl('scan_view', { inline: true });
    const frame = screen.getByTitle('Verification Report Preview');
    expect(frame).toBeInTheDocument();
    expect(frame).toHaveAttribute('src', expectedUrl);
    expect(screen.getByRole('link', { name: /Open in New Tab/i })).toHaveAttribute(
      'href',
      expectedUrl
    );

    fireEvent.click(screen.getByRole('button', { name: /Close report preview/i }));
    expect(screen.queryByTitle('Verification Report Preview')).not.toBeInTheDocument();
  });
});
