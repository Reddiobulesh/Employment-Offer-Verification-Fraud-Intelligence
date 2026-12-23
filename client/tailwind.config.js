/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: '#060A13',
        navy: {
          950: '#080E1C',
          900: '#0B1324',
          850: '#101A30',
          800: '#16223D',
          700: '#1E2E52',
        },
        slateborder: '#22314F',
        electric: {
          400: '#60A5FA',
          500: '#3B82F6',
          600: '#2563EB',
        },
        cyanaccent: {
          400: '#22D3EE',
          500: '#06B6D4',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['Roboto Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      boxShadow: {
        panel: '0 4px 24px -4px rgba(0, 0, 0, 0.45)',
        card: '0 2px 12px -2px rgba(0, 0, 0, 0.35)',
      },
    },
  },
  plugins: [],
};
