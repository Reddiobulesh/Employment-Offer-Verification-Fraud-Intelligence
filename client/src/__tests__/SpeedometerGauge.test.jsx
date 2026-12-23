import React from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import SpeedometerGauge from '../components/gauges/SpeedometerGauge';
import { AUTHENTICITY_ZONES } from '../utils/formatters';

describe('SpeedometerGauge', () => {
  it('renders authenticity score, verdict label, and speedometer gauge', () => {
    render(
      <SpeedometerGauge
        title="Authenticity Score"
        verdictLabel="Genuine Offer Letter"
        isGenuine={true}
        score={78.5}
        classification="Likely genuine"
        zones={AUTHENTICITY_ZONES}
      />
    );
    expect(screen.getByText('Authenticity Score')).toBeInTheDocument();
    expect(screen.getByText('Genuine Offer Letter')).toBeInTheDocument();
    expect(screen.getByText('Likely genuine')).toBeInTheDocument();
    const svg = screen.getByLabelText('Authenticity Score: 78.5%');
    expect(svg).toBeInTheDocument();
    // 5 scale labels + 1 speedometer percentage label inside SVG
    expect(svg.querySelectorAll('text')).toHaveLength(6);
  });
});
