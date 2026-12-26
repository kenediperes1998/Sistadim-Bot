/** @type {import('tailwindcss').Config} */
module.exports = {
  // Dark mode dikendalikan oleh atribut data-theme pada <html>,
  // sesuai mekanisme di app.js (applyTheme → documentElement.dataset.theme).
  darkMode: ['class', '[data-theme="dark"]'],

  // Content scan: file yang benar-benar di-serve ke browser.
  // File `tailwind.input.css` sendiri di-scan untuk class di @apply.
  content: [
    './index.html',
    './app.js',
    './data.js',
    './tailwind.input.css',
  ],

  // Safelist: class yang dibentuk dinamis via template literal
  // (mis. `toast-${type}`) supaya tidak ter-purge saat minify.
  safelist: [
    'toast-success',
    'toast-error',
    'toast-info',
    'stat-icon-indigo',
    'stat-icon-violet',
    'stat-icon-emerald',
    'notice-error',
    'open',
    'active',
    'leaving',
  ],

  theme: {
    extend: {
      colors: {
        brand: {
          50:  '#eef2ff',
          100: '#e0e7ff',
          200: '#c7d2fe',
          300: '#a5b4fc',
          400: '#818cf8',
          500: '#6366f1',
          600: '#4f46e5',
          700: '#4338ca',
          800: '#3730a3',
          900: '#312e81',
        },
        surface: {
          DEFAULT: '#ffffff',
          2: '#f8fafc',
          3: '#f1f5f9',
        },
        ink: {
          900: '#0f172a',
          500: '#64748b',
          400: '#94a3b8',
        },
        line: {
          DEFAULT: '#e6eaf3',
          strong: '#cbd5e1',
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          'system-ui',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'sans-serif',
        ],
      },
      boxShadow: {
        xs:   '0 1px 2px rgba(15,23,42,.04)',
        sm:   '0 1px 3px rgba(15,23,42,.06), 0 1px 2px rgba(15,23,42,.04)',
        md:   '0 6px 16px rgba(15,23,42,.07), 0 2px 4px rgba(15,23,42,.04)',
        lg:   '0 14px 34px rgba(15,23,42,.10), 0 6px 12px rgba(15,23,42,.05)',
        xl:   '0 28px 56px rgba(15,23,42,.16), 0 10px 20px rgba(15,23,42,.08)',
        glow: '0 10px 28px rgba(99,102,241,.22)',
      },
      backgroundImage: {
        'gradient-brand':      'linear-gradient(135deg,#6366f1 0%,#8b5cf6 50%,#06b6d4 100%)',
        'gradient-brand-soft': 'linear-gradient(135deg,#eef2ff 0%,#f5f3ff 55%,#ecfeff 100%)',
      },
      borderRadius: {
        xs: '6px',
        sm: '8px',
        md: '12px',
        lg: '16px',
        xl: '22px',
      },
      spacing: {
        4.5: '1.125rem',
        5.5: '1.375rem',
        6.5: '1.625rem',
        14:  '3.5rem',
      },
      keyframes: {
        screenIn: {
          from: { opacity: '0', transform: 'translateY(4px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        fadeUp: {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        fadeIn: {
          from: { opacity: '0' },
          to:   { opacity: '1' },
        },
        cardIn: {
          from: { opacity: '0', transform: 'translateY(16px) scale(.97)' },
          to:   { opacity: '1', transform: 'translateY(0) scale(1)' },
        },
        modalIn: {
          from: { opacity: '0', transform: 'translateY(20px) scale(.94)' },
          to:   { opacity: '1', transform: 'translateY(0) scale(1)' },
        },
        toastIn: {
          from: { opacity: '0', transform: 'translateY(-8px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        toastOut: {
          to: { opacity: '0', transform: 'translateY(-8px)' },
        },
        shimmer: {
          '0%':   { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
        spin: {
          to: { transform: 'rotate(360deg)' },
        },
        pulse: {
          '0%,100%': { boxShadow: '0 0 0 0 rgba(16,185,129,.55)' },
          '50%':     { boxShadow: '0 0 0 6px rgba(16,185,129,0)' },
        },
        navGlow: {
          '0%,100%': { boxShadow: '0 0 0 0 rgba(99,102,241,.22)' },
          '50%':     { boxShadow: '0 0 0 4px rgba(99,102,241,.22)' },
        },
        orbFloat: {
          '0%,100%': { transform: 'translate(0,0) scale(1)' },
          '50%':     { transform: 'translate(30px,-40px) scale(1.08)' },
        },
      },
      animation: {
        'screen-in': 'screenIn 360ms cubic-bezier(.16,1,.3,1)',
        'fade-up':   'fadeUp 280ms cubic-bezier(.4,0,.2,1)',
        'fade-in':   'fadeIn 220ms',
        'card-in':   'cardIn 360ms cubic-bezier(.16,1,.3,1)',
        'modal-in':  'modalIn 480ms cubic-bezier(.34,1.56,.64,1)',
        'toast-in':  'toastIn 480ms cubic-bezier(.34,1.56,.64,1)',
        'toast-out': 'toastOut 220ms forwards',
        shimmer:     'shimmer 1.4s linear infinite',
        spin:        'spin .9s linear infinite',
        pulse:       'pulse 1.8s ease-in-out infinite',
        'nav-glow':  'navGlow 1.8s ease-in-out infinite',
        'orb-float': 'orbFloat 22s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};