import { defineTheme } from '@astryxdesign/core/theme'

// Ciara "Sierra" theme. Source of truth for values: frontend/DESIGN.md. Every pair is [light, dark].
// Rebuild after a change: npx astryx theme build theme/ciara.ts --out src/theme/ciara.css
const indigo = ['#4338CA', '#8B87FF'] as [string, string]
const tealFill = ['#0F9D8A', '#2DD4BF'] as [string, string]
const tealText = ['#0B7A6B', '#2DD4BF'] as [string, string]
const emberFill = ['#F06A3C', '#FF8A5B'] as [string, string]
const emberText = ['#B23A08', '#FF8A5B'] as [string, string]
const ink = ['#14161C', '#E8EAF0'] as [string, string]
const onFill = ['#14161C', '#0E1014'] as [string, string] // teal and ember fills take ink, not white (white is 3.1-3.4:1)

export const ciaraTheme = defineTheme({
  name: 'ciara',
  typography: {
    scale: { base: 14, ratio: 1.2 },
    body: { family: 'system-ui', fallbacks: '"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif' },
    heading: { family: 'system-ui', fallbacks: '"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif' },
    code: { family: 'ui-monospace', fallbacks: '"Cascadia Mono", Consolas, "SF Mono", Menlo, monospace' },
  },
  radius: { base: 4, multiplier: 1 },
  motion: { fast: 120, medium: 200, ratio: 0.75 },
  tokens: {
    '--radius-element': '10px',
    '--radius-container': '18px',
    '--color-background-body': ['#F0F1F3', '#0E1014'],
    '--color-background-surface': ['#FFFFFF', '#161920'],
    '--color-background-card': ['#FFFFFF', '#161920'],
    '--color-background-muted': ['#EFF1F5', '#1C2029'],
    '--color-background-popover': ['#FFFFFF', '#1C2029'],
    '--color-text-primary': ink,
    '--color-text-secondary': ['#5A6070', '#9BA1AE'],
    '--color-icon-primary': ink,
    '--color-icon-secondary': ['#5A6070', '#9BA1AE'],
    '--color-border': ['#E3E6EC', '#262A33'],
    '--color-border-emphasized': ['#C9CDD6', '#363B46'],
    '--color-border-control': ['#7D8394', '#7D8394'],
    '--color-accent': indigo,
    '--color-accent-muted': ['#EEF0FF', '#1E1B3A'],
    '--color-on-accent': ['#FFFFFF', '#0E1014'],
    '--color-text-accent': indigo,
    '--color-icon-accent': indigo,
    '--focus-outline-color': indigo,
    '--color-success': tealFill,
    '--color-on-success': onFill,
    '--color-success-muted': ['#E6F5F2', '#0F2624'],
    '--color-on-success-muted': tealText,
    '--color-text-success': tealText,
    '--color-icon-success': tealText,
    '--color-border-success': tealFill,
    '--color-warning': emberFill,
    '--color-on-warning': onFill,
    '--color-warning-muted': ['#FDEEE8', '#2A1A14'],
    '--color-on-warning-muted': emberText,
    '--color-text-warning': emberText,
    '--color-icon-warning': emberText,
    '--color-border-warning': emberFill,
    '--color-error': emberFill,
    '--color-on-error': onFill,
    '--color-error-muted': ['#FDEEE8', '#2A1A14'],
    '--color-on-error-muted': emberText,
    '--color-text-error': emberText,
    '--color-icon-error': emberText,
    '--color-border-error': emberFill,
    '--color-info': indigo,
    '--color-on-info': ['#FFFFFF', '#0E1014'],
    '--color-info-muted': ['#EEF0FF', '#1E1B3A'],
    '--color-on-info-muted': indigo,
    '--color-text-info': indigo,
    '--color-icon-info': indigo,
    '--color-border-info': indigo,
  },
})

export const colorModes = ['light', 'dark']
