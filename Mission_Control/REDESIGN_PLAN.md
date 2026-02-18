# Mission Control Dashboard - Redesign Plan

## Executive Summary

This document outlines a comprehensive redesign of the Alfred Operations Center (Mission Control) dashboard. The current dashboard provides a solid foundation with its dark theme and cyberpunk aesthetic, but lacks critical financial trading features, real-time data visualization, and professional-grade monitoring capabilities.

**Goals:**
- Transform from a static admin panel to a real-time trading command center
- Add professional financial data visualization
- Implement comprehensive P&L and risk monitoring
- Create a scalable component architecture
- Maintain the dark theme while elevating visual polish

**Key Improvements:**
- Real-time market data with sparklines and mini-charts
- Professional P&L tracking with time-series visualization
- Risk metrics dashboard with heatmaps and gauges
- Open positions monitor with real-time updates
- Signal/workflow pipeline visualization
- Responsive grid system optimized for monitoring
- WebSocket integration for live data

---

## Current State Analysis

### What's Working ✅

| Aspect | Assessment |
|--------|------------|
| **Visual Foundation** | Strong dark theme with good contrast; cyberpunk aesthetic fits trading domain |
| **Color System** | Established severity colors (critical=red, warning=orange, success=green, info=blue) |
| **Card Layout** | Grid-based KPI cards with hover effects provide good information hierarchy |
| **Navigation** | Tab-based sidebar navigation is intuitive |
| **Status Indicators** | Pulsing status dots effectively communicate system state |
| **Terminal Logs** | Monospace log output fits technical operations aesthetic |
| **Badge System** | Color-coded severity badges are clear and consistent |
| **Animations** | Subtle hover transforms and glow effects add polish without distraction |

### What's Not Working ❌

| Issue | Impact | Priority |
|-------|--------|----------|
| **No Data Visualization** | Zero charts, graphs, or trend indicators | CRITICAL |
| **Static Mock Data** | No real-time updates or WebSocket integration | CRITICAL |
| **Missing Trading Features** | No P&L tracking, positions, or market data | CRITICAL |
| **No Risk Dashboard** | No risk metrics, exposure visualization, or limits | HIGH |
| **Limited Data Density** | Excessive whitespace, poor screen utilization | HIGH |
| **No Signal Pipeline** | No workflow/signal status visualization | HIGH |
| **No Sparklines** | Missing trend indicators in KPI cards | MEDIUM |
| **Fixed Sidebar** | Wastes space on smaller screens | MEDIUM |
| **No Time-Series Data** | No historical context for metrics | MEDIUM |
| **No Alert System** | No visual/audio alerts for critical events | MEDIUM |
| **Hardcoded Values** | All data is static JavaScript objects | HIGH |

### Technical Debt
- Inline styles mixed with CSS classes
- No separation of data layer from presentation
- No error handling for failed data fetches
- No loading states or skeleton screens
- JavaScript tightly coupled to DOM structure

---

## Research: Best Practices for Financial Dashboards

### Real-Time Data Visualization Patterns

**1. Progressive Data Loading**
- Show skeleton screens immediately
- Stream in data as it arrives
- Use optimistic UI updates for user actions
- Implement request deduplication

**2. Update Strategies**
| Strategy | Use Case | Implementation |
|----------|----------|----------------|
| **WebSocket** | Real-time ticks, order updates | Native WebSocket or Socket.io |
| **SSE (Server-Sent Events)** | One-way server pushes | EventSource API |
| **Polling** | Fallback for legacy systems | setInterval with backoff |
| **Request Animation Frame** | Smooth animations | rAF for visual updates |

**3. Performance Optimization**
- Virtual scrolling for large tables (>100 rows)
- Canvas-based charts for high-frequency updates
- Debounce rapid data streams (e.g., price ticks)
- Object pooling for DOM elements
- Use CSS transforms instead of layout properties

### Financial/Trading Dashboard UX Patterns

**1. Information Hierarchy**
```
Level 1: P&L, Account Value, Open P&L (always visible)
Level 2: Positions, Orders, Market Data (primary tabs)
Level 3: Risk Metrics, System Status (secondary)
Level 4: Logs, Configuration (accessible but hidden)
```

**2. Color Semantics in Trading**
- **Green/Red**: Universal buy/sell, profit/loss indicators
- **Amber/Yellow**: Warnings, pending orders
- **Blue**: Information, neutral states
- **Gray**: Disabled, historical, closed positions

**3. Data Formatting Standards**
| Data Type | Format | Example |
|-----------|--------|---------|
| Currency | ₹XX,XX,XXX.XX | ₹1,50,250.50 |
| Percentage | X.XX% | 12.45% |
| Large Numbers | X.XX Cr/L | 1.25 Cr |
| Time | HH:MM:SS | 09:15:30 |
| Date | DD MMM YYYY | 19 Feb 2026 |

**4. Critical Alerts Pattern**
- Audio alert for critical thresholds
- Visual banner that persists until acknowledged
- Log entry with timestamp
- Optional: Browser notification

### Dark Theme Design Systems

**Reference: Professional Trading Platforms**

| Platform | Background | Surface | Accent | Notes |
|----------|------------|---------|--------|-------|
| **Bloomberg Terminal** | #000000 | #1a1a1a | #ff6b00 | Ultra-high contrast |
| **TradingView** | #131722 | #1e222d | #2962FF | Balanced, modern |
| **ThinkorSwim** | #0a0a0a | #151515 | #00d084 | Deep blacks |
| **Interactive Brokers** | #1a1a1a | #252525 | #0078d4 | Corporate feel |

**Key Principles:**
1. **True black sparingly** - Use for main background only
2. **Layered surfaces** - 3-4 levels of elevation (bg, card, hover, active)
3. **High contrast text** - WCAG AAA compliance (7:1 ratio minimum)
4. **Accent colors for action** - Limit to 1-2 accent colors
5. **Semantic colors for data** - Green/red for financial data

### Component Architecture Best Practices

**1. Atomic Design Structure**
```
atoms/       → Buttons, inputs, badges, icons
molecules/   → Cards, table rows, form groups
organisms/   → Charts, tables, navigation
templates/   → Page layouts
pages/       → Full dashboard views
```

**2. Component API Design**
```javascript
// Consistent props pattern
{
  data: Object|Array,      // Primary data
  loading: Boolean,        // Loading state
  error: Error|null,       // Error state
  onAction: Function,      // Event handlers
  config: Object           // Presentation config
}
```

**3. State Management**
- Global state: WebSocket connection, auth, theme
- Component state: UI interactions, local filters
- Derived state: Computed metrics, aggregations

### Responsive Design for Monitoring

**Viewport Priorities:**
```
Desktop (1440px+): Full dashboard, all panels visible
Laptop (1024-1439px): Collapsible sidebar, optimized grids
Tablet (768-1023px): Tab-based layout, touch-friendly
Mobile (<768px): Critical KPIs only, drill-down navigation
```

**Monitoring-Specific Considerations:**
- **Auto-refresh indicators** - Show last update time prominently
- **Connection status** - Always visible, subtle when healthy
- **Alert persistence** - Don't auto-dismiss critical alerts
- **Keyboard shortcuts** - Essential for power users
- **Fullscreen mode** - Remove chrome for focused monitoring

---

## Proposed Architecture

### System Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    Mission Control Dashboard                  │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐  │
│  │   Header    │  │  Data Layer │  │   WebSocket Mgr     │  │
│  │  (Status)   │  │  (State)    │  │  (Real-time)        │  │
│  └─────────────┘  └─────────────┘  └─────────────────────┘  │
├─────────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────────────────────────────────────┐  │
│  │ Sidebar  │  │           Main Content Area              │  │
│  │(Navigation│  │  ┌────────┐ ┌────────┐ ┌────────┐      │  │
│  │  Collapsible  │  │ KPI 1  │ │ KPI 2  │ │ KPI 3  │      │  │
│  │   on small    │  │Sparkln │ │Sparkln │ │Sparkln │      │  │
│  │   screens)    │  └────────┘ └────────┘ └────────┘      │  │
│  │                 ┌──────────────────────────────────┐   │  │
│  │                 │     Positions Monitor Table      │   │  │
│  │                 │   (Real-time updates, sorting)   │   │  │
│  │                 └──────────────────────────────────┘   │  │
│  │                 ┌──────────────┐ ┌──────────────────┐  │  │
│  │                 │  P&L Chart   │ │ Risk Dashboard   │  │  │
│  │                 │ (Time-series)│ │ (Gauges/Heatmap) │  │  │
│  │                 └──────────────┘ └──────────────────┘  │  │
│  └──────────┘  └──────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐  │
│  │ Market Ticker│  │ System Logs │  │  Alert Banner       │  │
│  │ (Scrolling)  │  │ (Terminal)  │  │  (Sticky)           │  │
│  └─────────────┘  └─────────────┘  └─────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### Component Hierarchy

```
MissionControl (Root)
├── ConnectionManager (WebSocket state)
├── DataStore (Global state management)
├── Layout
│   ├── Header
│   │   ├── StatusIndicator
│   │   ├── LastUpdateTime
│   │   └── RefreshControl
│   ├── Sidebar (Collapsible)
│   │   └── NavigationItems
│   └── MainContent
│       ├── DashboardView (Default)
│       │   ├── KPICardsGrid
│       │   │   └── KPICard (with Sparkline)
│       │   ├── PositionsTable
│       │   ├── PnLChart
│       │   ├── RiskMetricsPanel
│       │   └── MarketOverview
│       ├── TradingView
│       ├── SignalsView
│       ├── SecurityView
│       └── LogsView
├── MarketTicker (Floating/Fixed)
├── AlertBanner (Conditional)
└── ToastNotifications
```

### Data Flow Architecture

```
┌──────────────┐     WebSocket      ┌──────────────┐
│   Backend    │◄──────────────────►│   Client     │
│   Services   │                    │   WS Manager │
└──────────────┘                    └──────┬───────┘
                                           │
                    ┌──────────────────────┼──────────────────────┐
                    ▼                      ▼                      ▼
            ┌──────────────┐      ┌──────────────┐      ┌──────────────┐
            │  Market Data │      │   Positions  │      │ System Events│
            │   Channel    │      │   Channel    │      │   Channel    │
            └──────┬───────┘      └──────┬───────┘      └──────┬───────┘
                   │                      │                      │
                   ▼                      ▼                      ▼
            ┌──────────────┐      ┌──────────────┐      ┌──────────────┐
            │  DataStore   │◄────►│  DataStore   │◄────►│  DataStore   │
            │  (Prices)    │      │ (Positions)  │      │   (Alerts)   │
            └──────┬───────┘      └──────┬───────┘      └──────┬───────┘
                   │                      │                      │
                   ▼                      ▼                      ▼
            ┌──────────────┐      ┌──────────────┐      ┌──────────────┐
            │   Chart      │      │    Table     │      │   Banner     │
            │ Components   │      │ Components   │      │ Components   │
            └──────────────┘      └──────────────┘      └──────────────┘
```

### State Management Strategy

**Global State (Single Source of Truth):**
```javascript
state = {
  connection: {
    status: 'connected' | 'connecting' | 'disconnected',
    lastPing: timestamp,
    latency: number
  },
  market: {
    nifty: { price, change, changePercent, sparklineData[] },
    banknifty: { price, change, changePercent, sparklineData[] },
    lastUpdate: timestamp
  },
  portfolio: {
    totalPnl: number,
    dayPnl: number,
    openPnl: number,
    usedMargin: number,
    availableMargin: number,
    positions: Position[],
    pnlHistory: DataPoint[] // for charts
  },
  signals: {
    pending: Signal[],
    approved: Signal[],
    rejected: Signal[],
    executed: Signal[]
  },
  system: {
    agents: Agent[],
    cronJobs: CronJob[],
    securityIssues: Issue[],
    alerts: Alert[]
  },
  ui: {
    activeTab: string,
    sidebarCollapsed: boolean,
    selectedPosition: string|null,
    timeRange: '1D' | '1W' | '1M' | '1Y'
  }
}
```

---

## Design System Specifications

### Color Palette

**Primary Colors (Dark Theme Base):**
```css
/* Background Hierarchy */
--bg-primary: #0a0b0f;        /* Main background - near black */
--bg-secondary: #111318;       /* Cards, panels */
--bg-tertiary: #1a1d24;        /* Elevated surfaces, hover states */
--bg-quaternary: #232730;      /* Active states, inputs */

/* Surface Colors */
--surface-default: #161922;
--surface-hover: #1e222c;
--surface-active: #262a36;
--surface-elevated: #1f232d;

/* Border Colors */
--border-subtle: #2a2f3a;
--border-default: #363b47;
--border-strong: #4a5060;
```

**Semantic Colors (Financial):**
```css
/* Profit/Loss - Industry Standard */
--profit: #00d084;             /* Bright green */
--profit-dim: #0a5c3e;         /* Muted for backgrounds */
--profit-glow: rgba(0, 208, 132, 0.3);

--loss: #ff4757;               /* Bright red */
--loss-dim: #5c1a1a;           /* Muted for backgrounds */
--loss-glow: rgba(255, 71, 87, 0.3);

/* Status Indicators */
--status-success: #00d084;
--status-warning: #ffa502;
--status-error: #ff4757;
--status-info: #2e86de;
--status-neutral: #747d8c;

/* Severity Levels (Security/Alerts) */
--severity-critical: #ff0040;
--severity-high: #ff6b35;
--severity-medium: #ffa502;
--severity-low: #2ed573;
```

**Accent Colors (Brand/Interactive):**
```css
/* Primary Accent - Electric Blue */
--accent-primary: #00d4ff;
--accent-primary-dim: #008fb3;
--accent-primary-glow: rgba(0, 212, 255, 0.4);

/* Secondary Accent - Purple */
--accent-secondary: #a855f7;
--accent-secondary-dim: #7c3aed;
--accent-secondary-glow: rgba(168, 85, 247, 0.4);

/* Tertiary Accent - Amber */
--accent-tertiary: #f59e0b;
```

**Text Colors:**
```css
/* Text Hierarchy */
--text-primary: #f1f2f6;       /* Headings, important data */
--text-secondary: #ced6e0;     /* Body text, labels */
--text-tertiary: #a4b0be;      /* Metadata, timestamps */
--text-muted: #747d8c;         /* Disabled, placeholders */
--text-inverse: #0a0b0f;       /* On colored backgrounds */

/* Data-Specific Text */
--text-profit: #00d084;
--text-loss: #ff4757;
--text-price-up: #00d084;
--text-price-down: #ff4757;
--text-price-neutral: #ced6e0;
```

### Typography

**Font Families:**
```css
/* Primary - Clean Sans-Serif for UI */
--font-ui: 'Inter', 'SF Pro Display', -apple-system, sans-serif;

/* Monospace - Numbers, Code, Data */
--font-mono: 'JetBrains Mono', 'SF Mono', 'Consolas', monospace;

/* Display - Large Numbers, Headings */
--font-display: 'Inter', sans-serif; /* Same as UI but different weights */
```

**Type Scale:**
```css
/* Display - Large Metrics */
--text-display-xl: 48px;  /* Total P&L */
--text-display-lg: 36px;  /* KPI values */
--text-display-md: 28px;  /* Section headers */
--text-display-sm: 24px;  /* Card headers */

/* Body */
--text-xl: 20px;
--text-lg: 18px;
--text-base: 16px;
--text-sm: 14px;
--text-xs: 12px;
--text-2xs: 11px;

/* Font Weights */
--font-normal: 400;
--font-medium: 500;
--font-semibold: 600;
--font-bold: 700;

/* Line Heights */
--leading-tight: 1.25;
--leading-normal: 1.5;
--leading-relaxed: 1.75;
```

**Typography Patterns:**
```css
/* Numbers/Prices - Always monospace, tabular */
.price {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-feature-settings: 'tnum';
}

/* Percentages - Smaller, muted */
.change-percent {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--text-tertiary);
}

/* Labels - Uppercase, tracked */
.label {
  font-family: var(--font-ui);
  font-size: var(--text-2xs);
  text-transform: uppercase;
  letter-spacing: 0.1em;
  color: var(--text-muted);
}
```

### Spacing System

```css
/* Base Unit: 4px */
--space-1: 4px;
--space-2: 8px;
--space-3: 12px;
--space-4: 16px;
--space-5: 20px;
--space-6: 24px;
--space-8: 32px;
--space-10: 40px;
--space-12: 48px;
--space-16: 64px;

/* Layout */
--header-height: 64px;
--sidebar-width: 280px;
--sidebar-collapsed: 64px;
--content-max-width: 1920px;

/* Component Spacing */
--card-padding: 20px;
--card-gap: 16px;
--section-gap: 24px;
```

### Component Specifications

#### 1. KPI Card with Sparkline

```
┌─────────────────────────────────────────┐
│ [ICON] LABEL                    BADGE  │  ← 12px padding
│                                         │
│ ₹1,25,340.50                   +12.5%  │  ← Monospace, 32px
│                                         │
│ ┌─────────────────────────────────────┐ │  ← Sparkline
│ │    ╱╲        ╱╲    ╱╲              │ │     (40px height)
│ │   ╱  ╲  ╱╲  ╱  ╲  ╱  ╲  ╱╲        │ │
│ │──╱────╲╱  ╲╱────╲╱────╲╱  ╲───────│ │
│ └─────────────────────────────────────┘ │
│ Last updated: 09:15:32                  │  ← 11px muted
└─────────────────────────────────────────┘
   280px min-width, auto-fit grid
```

**Specs:**
- Background: `var(--bg-secondary)`
- Border: 1px `var(--border-subtle)`
- Border-radius: 12px
- Hover: translateY(-2px), box-shadow
- Sparkline: SVG path, stroke-width 2, no fill

#### 2. Positions Table

```
┌──────────┬─────────┬───────────┬──────────┬─────────┬──────────┐
│ SYMBOL   │  QTY    │   AVG     │   LTP    │  P&L    │  ACTION  │
├──────────┼─────────┼───────────┼──────────┼─────────┼──────────┤
│ NIFTY    │  +50    │ 22,450.00 │22,465.00 │ +750.00 │   [×]    │
│ 25FEB26  │         │           │          │         │          │
│ CE22400  │         │           │          │         │          │
├──────────┼─────────┼───────────┼──────────┼─────────┼──────────┤
│ BANKNIFTY│  -25    │ 48,200.00 │48,180.00 │ +500.00 │   [×]    │
│ 25FEB26  │         │           │          │         │          │
│ PE48200  │         │           │          │         │          │
└──────────┴─────────┴───────────┴──────────┴─────────┴──────────┘
```

**Specs:**
- Header: `var(--bg-tertiary)`, uppercase labels
- Row height: 56px
- Alternating row backgrounds (subtle)
- P&L column: color-coded, monospace
- Sortable columns with indicators
- Real-time flash on price change (green/red background flash)

#### 3. P&L Chart (Time Series)

```
┌─────────────────────────────────────────────────────────────┐
│ P&L Over Time                          [1D] [1W] [1M] [1Y] │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│   +50K ┤                              ╭──╮                 │
│        │                         ╭────╯  ╰──╮              │
│        │                    ╭────╯          ╰──╮           │
│      0 ┼──────────────────╯────────────────────╰────       │
│        │         ╭────╮                                    │
│   -50K ┤    ╭────╯    ╰────╮                               │
│        │────╯               ╰──╮                           │
│  -100K ┤                        ╰────                       │
│        └┬────┬────┬────┬────┬────┬────┬────┬────┬────┬     │
│        09:15  10:00  11:00  12:00  13:00  14:00  15:00     │
└─────────────────────────────────────────────────────────────┘
```

**Specs:**
- Chart.js or custom Canvas implementation
- Line chart with gradient fill
- Interactive tooltips on hover
- Crosshair on hover
- Zoom/pan capability

#### 4. Risk Gauge

```
┌─────────────────────┐
│     Risk Score      │
│                     │
│        ╭───╮        │
│      ╱   72   ╲     │  ← Gauge arc 0-100
│     │   HIGH   │    │
│      ╲        ╱     │
│        ╰───╯        │
│                     │
│ Margin Used: 65%    │
└─────────────────────┘
```

**Specs:**
- Semi-circular gauge (0-180°)
- Color gradient: green → yellow → red
- Animated needle on value change
- Secondary metrics below

#### 5. Signal Pipeline

```
┌────────┐    ┌────────┐    ┌────────┐    ┌────────┐
│ NEW    │───►│PENDING │───►│APPROVED│───►│EXECUTED│
│   3    │    │   2    │    │   1    │    │  15    │
└────────┘    └────────┘    └────────┘    └────────┘
     │             │             │             │
     ▼             ▼             ▼             ▼
  [View All]   [Review]     [Monitor]    [History]
```

**Specs:**
- Horizontal pipeline visualization
- Active stage highlighted
- Count badges on each stage
- Click to drill down

#### 6. Alert Banner

```
┌─────────────────────────────────────────────────────────────┐
│ ⚠️  CRITICAL: Margin utilization at 85% - Close positions?  │
│                                    [Dismiss]  [View Details]│
└─────────────────────────────────────────────────────────────┘
```

**Specs:**
- Sticky at top (below header)
- Color-coded by severity
- Auto-dismiss for info, manual for critical
- Animation: slide down on appear

#### 7. Market Ticker

```
┌─────────────────────────────────────────────────────────────┐
│ NIFTY  22,465.30 ▲ +125.50 (+0.56%)  │  BANKNIFTY  48,234.00 ▲ +340.20 (+0.71%)  │  ... │
└─────────────────────────────────────────────────────────────┘
```

**Specs:**
- Horizontal scrolling marquee
- Pause on hover
- Color-coded changes
- Update animation (flash)

### Animation Specifications

**Micro-interactions:**
```css
/* Card Hover */
.card {
  transition: transform 150ms ease-out, box-shadow 150ms ease-out;
}
.card:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
}

/* Price Change Flash */
@keyframes flashGreen {
  0% { background-color: rgba(0, 208, 132, 0.3); }
  100% { background-color: transparent; }
}
@keyframes flashRed {
  0% { background-color: rgba(255, 71, 87, 0.3); }
  100% { background-color: transparent; }
}
.price-up { animation: flashGreen 500ms ease-out; }
.price-down { animation: flashRed 500ms ease-out; }

/* Number Count-up */
.number-change {
  transition: color 200ms;
}

/* Loading Skeleton */
@keyframes shimmer {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}
.skeleton {
  background: linear-gradient(90deg, var(--bg-tertiary) 25%, var(--bg-quaternary) 50%, var(--bg-tertiary) 75%);
  background-size: 200% 100%;
  animation: shimmer 1.5s infinite;
}

/* Pulse for Live Indicator */
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}
.live-indicator {
  animation: pulse 2s infinite;
}
```

**Performance Rules:**
- Use `transform` and `opacity` only for animations
- Apply `will-change` sparingly
- Use CSS animations over JS when possible
- Respect `prefers-reduced-motion`

---

## Layout Mockups

### Dashboard Overview Layout

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│  🤵 Mission Control                    [● LIVE] Last update: 09:15:32    [↻]    │
├──────────┬───────────────────────────────────────────────────────────────────────┤
│          │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ │
│ 📊 Dash  │  │  TOTAL P&L   │ │  DAY P&L     │ │  OPEN P&L    │ │  MARGIN USED │ │
│          │  │              │  │              │ │              │ │              │ │
│ 🔒 Sec   │  │  +₹12,450    │  │  +₹8,230     │  │  +₹4,220     │  │    65%       │ │
│          │  │   [spark]    │  │   [spark]    │  │   [spark]    │  │  [gauge]     │ │
│ 🤖 Agnts │  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘ │
│          │                                                                         │
│ 📈 Trdng │  ┌─────────────────────────────────────┐  ┌─────────────────────────┐  │
│          │  │      MARKET OVERVIEW                │  │     SIGNAL PIPELINE     │  │
│ 📜 Logs  │  │  ┌─────────┐  ┌─────────┐          │  │                         │  │
│          │  │  │ NIFTY   │  │BANKNIFTY│          │  │  NEW → PENDING → APPROVED│  │
│ ───────  │  │  │22,465.30│  │48,234.00│          │  │   3      2         1    │  │
│          │  │  │ ▲+0.56% │  │ ▲+0.71% │          │  │                         │  │
│ ⚡ Actns │  │  │[mini-cht]│  │[mini-cht]│         │  │  [View All Signals]     │  │
│          │  │  └─────────┘  └─────────┘          │  │                         │  │
│          │  └─────────────────────────────────────┘  └─────────────────────────┘  │
│          │                                                                         │
│          │  ┌─────────────────────────────────────────────────────────────────┐   │
│          │  │              OPEN POSITIONS                                     │   │
│          │  │  ┌──────────┬─────┬───────────┬──────────┬──────────┬────────┐  │   │
│          │  │  │ SYMBOL   │ QTY │   AVG     │   LTP    │   P&L    │ ACTION │  │   │
│          │  │  ├──────────┼─────┼───────────┼──────────┼──────────┼────────┤  │   │
│          │  │  │ NIFTY... │ +50 │ 22,450.00│22,465.00 │ +750.00  │  [×]   │  │   │
│          │  │  │ BANKNIF..│ -25 │ 48,200.00│48,180.00 │ +500.00  │  [×]   │  │   │
│          │  │  └──────────┴─────┴───────────┴──────────┴──────────┴────────┘  │   │
│          │  └─────────────────────────────────────────────────────────────────┘   │
│          │                                                                         │
│          │  ┌─────────────────────────────────┐  ┌─────────────────────────────┐   │
│          │  │      P&L CHART (1D)             │  │      RISK METRICS           │   │
│          │  │                                 │  │  ┌─────────────────────┐    │   │
│          │  │    ╭──╮                         │  │  │   Risk Score: 72    │    │   │
│          │  │   ╱   ╲    ╭──╮                 │  │  │      [GAUGE]        │    │   │
│          │  │──╱─────╲──╱   ╲────              │  │  │       HIGH          │    │   │
│          │  │                        ╭──╮      │  │  └─────────────────────┘    │   │
│          │  │  ╭────────────────────╯   ╲     │  │  • Max Drawdown: 2.3%       │   │
│          │  │ ╱                           ╲   │  │  • VaR (95%): ₹15,000       │   │
│          │  └─────────────────────────────────┘  │  • Beta: 0.85               │   │
│          │                                       │                             │   │
│          │                                       └─────────────────────────────┘   │
└──────────┴─────────────────────────────────────────────────────────────────────────┘
│ NIFTY 22,465.30 ▲+0.56%  │  BANKNIFTY 48,234.00 ▲+0.71%  │  ... scrolling ...     │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### Trading Detail View Layout

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│  📈 Trading Status                                                      [↻]    │
├──────────┬───────────────────────────────────────────────────────────────────────┤
│          │  ┌─────────────────────────────────────────────────────────────────┐  │
│          │  │           ORDER BOOK & TRADE HISTORY                            │  │
│          │  │  ┌─────────────────────────────┐  ┌───────────────────────────┐  │  │
│          │  │  │      PENDING ORDERS         │  │     EXECUTED TRADES       │  │  │
│          │  │  │  ┌──────┬─────┬─────┬────┐  │  │  ┌──────┬─────┬─────┬────┐│  │  │
│          │  │  │  │Symbol│Type │Qty  │Status│ │  │  │Symbol│Qty  │Price│Time││  │  │
│          │  │  │  ├──────┼─────┼─────┼────┤  │  │  ├──────┼─────┼─────┼────┤│  │  │
│          │  │  │  │NIFTY │ BUY │  50 │PEND │  │  │  │NIFTY │ +50 │22450│09:15││  │  │
│          │  │  │  │BANKNF│SELL │ -25 │OPEN │  │  │  │BANKNF│ -25 │48200│09:16││  │  │
│          │  │  │  └──────┴─────┴─────┴────┘  │  │  └──────┴─────┴─────┴────┘│  │  │
│          │  │  └─────────────────────────────┘  └───────────────────────────┘  │  │
│          │  └─────────────────────────────────────────────────────────────────┘  │
│          │                                                                         │
│          │  ┌─────────────────────────────────────────────────────────────────┐  │
│          │  │                    CRON JOB MONITORING                          │  │
│          │  │  ┌─────────────┬───────────┬──────────┬───────────┬───────────┐  │  │
│          │  │  │ Job Name    │ Schedule  │ Last Run │  Status   │ Next Run  │  │  │
│          │  │  ├─────────────┼───────────┼──────────┼───────────┼───────────┤  │  │
│          │  │  │market-daily │ 9:00 AM   │ 09:00:00 │  ✓ Success│ Tomorrow  │  │  │
│          │  │  │exec-trades  │ 5 min     │ 09:15:00 │  ✓ Success│ 09:20:00  │  │  │
│          │  │  │auto-approve │ Hourly    │ 09:00:00 │  ⚠ Timeout│ 10:00:00  │  │  │
│          │  │  └─────────────┴───────────┴──────────┴───────────┴───────────┘  │  │
│          │  └─────────────────────────────────────────────────────────────────┘  │
└──────────┴─────────────────────────────────────────────────────────────────────────┘
```

### Signals View Layout

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│  🎯 Signal Management                                                   [↻]    │
├──────────┬───────────────────────────────────────────────────────────────────────┤
│          │  [All] [New] [Pending] [Approved] [Rejected] [Executed] [Search...]   │
│          │                                                                         │
│          │  ┌─────────────────────────────────────────────────────────────────┐  │
│          │  │ ⚡ NEW SIGNAL - NIFTY 22500 CE                                 │  │
│          │  │   Generated: 09:15:32  │  Confidence: 78%  │  R:R = 1:2.5      │  │
│          │  │   Entry: 22500  │  Target: 22700  │  Stop: 22400                │  │
│          │  │                                          [✓ Approve] [✗ Reject] │  │
│          │  ├─────────────────────────────────────────────────────────────────┤  │
│          │  │ ⏳ PENDING - BANKNIFTY 48200 PE                                │  │
│          │  │   Generated: 09:12:15  │  Confidence: 65%  │  R:R = 1:1.8      │  │
│          │  │   Waiting for manual approval...                                │  │
│          │  │                                          [View Details] [Cancel]│  │
│          │  ├─────────────────────────────────────────────────────────────────┤  │
│          │  │ ✅ EXECUTED - NIFTY 22400 CE                                   │  │
│          │  │   Entry: 22400 @ ₹125.50  │  Current: ₹145.20  │  P&L: +₹1,970  │  │
│          │  │   Executed: 09:10:00  │  Duration: 5m 23s                   │  │
│          │  │                                          [View Trade]           │  │
│          │  └─────────────────────────────────────────────────────────────────┘  │
└──────────┴─────────────────────────────────────────────────────────────────────────┘
```

### Responsive Behavior

**Desktop (1440px+):**
- Full sidebar visible
- 4-column KPI grid
- Side-by-side charts
- Full position table with all columns

**Laptop (1024-1439px):**
- Collapsible sidebar (icons only)
- 3-column KPI grid
- Stacked charts
- Condensed position table

**Tablet (768-1023px):**
- Hidden sidebar (hamburger menu)
- 2-column KPI grid
- Full-width cards
- Horizontal scroll for tables

**Mobile (<768px):**
- Bottom navigation
- Single column layout
- Critical KPIs only
- Drill-down navigation

---

## Technology Stack

### Core Technologies

| Category | Technology | Reason |
|----------|------------|--------|
| **Structure** | HTML5 | Semantic markup, accessibility |
| **Styling** | CSS3 (Custom Properties) | Theme consistency, no build step |
| **Logic** | Vanilla JavaScript (ES2022) | Performance, no dependencies |
| **Charts** | Chart.js 4.x | Mature, Canvas-based, performant |
| **Real-time** | Native WebSocket | Low latency, standard protocol |
| **Icons** | Inline SVG | Scalable, styleable, no HTTP requests |

### Browser Support

| Browser | Minimum Version | Notes |
|---------|-----------------|-------|
| Chrome | 90+ | Full support |
| Firefox | 88+ | Full support |
| Safari | 14+ | Full support |
| Edge | 90+ | Full support |

### Performance Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| First Contentful Paint | < 1.5s | Lighthouse |
| Time to Interactive | < 3s | Lighthouse |
| Cumulative Layout Shift | < 0.1 | Lighthouse |
| WebSocket latency | < 100ms | Custom metric |
| Frame rate | 60fps | Chrome DevTools |
| Memory usage | < 100MB | Chrome DevTools |

### Polyfills/Shims

```javascript
// Only if needed for older browsers
// - IntersectionObserver (for lazy loading)
// - ResizeObserver (for responsive charts)
// - WebSocket (for IE11 if needed)
```

### CDN Dependencies

```html
<!-- Chart.js -->
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>

<!-- Optional: Chart.js date adapter for time series -->
<script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3.0.0/dist/chartjs-adapter-date-fns.bundle.min.js"></script>

<!-- Google Fonts (Inter + JetBrains Mono) -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
```

### File Structure

```
Mission_Control/
├── index.html              # Main entry point
├── REDESIGN_PLAN.md        # This document
├── css/
│   ├── variables.css       # CSS custom properties (colors, spacing)
│   ├── base.css            # Reset, typography, utilities
│   ├── components.css      # Card, table, badge, etc.
│   ├── layout.css          # Grid, sidebar, responsive
│   ├── charts.css          # Chart-specific styles
│   └── animations.css      # Keyframes, transitions
├── js/
│   ├── app.js              # Main application entry
│   ├── state.js            # Global state management
│   ├── websocket.js        # WebSocket connection manager
│   ├── api.js              # HTTP API client
│   ├── components/         # Reusable component modules
│   │   ├── KPIGrid.js
│   │   ├── PositionsTable.js
│   │   ├── PnLChart.js
│   │   ├── RiskPanel.js
│   │   ├── SignalPipeline.js
│   │   └── AlertBanner.js
│   ├── utils/
│   │   ├── formatters.js   # Number/date formatting
│   │   ├── dom.js          # DOM helpers
│   │   └── animations.js   # Animation utilities
│   └── data/
│       ├── mockData.js     # Development data
│       └── transformers.js # Data transformation
└── assets/
    └── icons/              # SVG icons (if not inline)
```

---

## Implementation Phases

### Phase 1: Foundation (Week 1)

**Goals:**
- Set up project structure
- Implement design system (CSS variables, base styles)
- Create static layout shell

**Tasks:**
1. Create file structure
2. Set up CSS custom properties for all design tokens
3. Implement base typography and spacing
4. Build responsive layout shell (header, sidebar, main)
5. Create placeholder components

**Deliverables:**
- Static HTML with all sections
- CSS with complete design system
- Responsive layout working

**Success Criteria:**
- Layout renders correctly on all screen sizes
- Design tokens are consistent
- No functionality yet, just structure

### Phase 2: Core Components (Week 2)

**Goals:**
- Build all UI components
- Implement static data rendering
- Add animations and interactions

**Tasks:**
1. Build KPI Card component with sparkline placeholder
2. Build Positions Table component
3. Build P&L Chart component (with Chart.js)
4. Build Risk Panel with gauge
5. Build Signal Pipeline component
6. Build Alert Banner component
7. Build Market Ticker
8. Implement all hover states and animations

**Deliverables:**
- All components rendering with mock data
- Animations working smoothly
- Component documentation

**Success Criteria:**
- All components from design spec are built
- Animations run at 60fps
- Components are reusable and configurable

### Phase 3: Data Integration (Week 3)

**Goals:**
- Connect to real data sources
- Implement state management
- Add loading and error states

**Tasks:**
1. Create state management module
2. Implement WebSocket connection manager
3. Create API client for HTTP endpoints
4. Wire up data fetching for all components
5. Implement loading skeletons
6. Add error handling and retry logic
7. Add last-updated timestamps

**Deliverables:**
- Dashboard connected to live data
- Loading states working
- Error handling in place

**Success Criteria:**
- Data flows from backend to UI
- Loading states are smooth
- Errors are handled gracefully

### Phase 4: Real-Time Features (Week 4)

**Goals:**
- Implement real-time updates
- Add price change animations
- Optimize performance

**Tasks:**
1. Implement WebSocket message handlers
2. Add price flash animations
3. Optimize table rendering for large datasets
4. Implement virtual scrolling if needed
5. Add connection status indicator
6. Implement auto-reconnect logic
7. Add request deduplication

**Deliverables:**
- Real-time price updates
- Smooth animations on data changes
- Connection status visible

**Success Criteria:**
- Price updates render without jank
- Connection status is accurate
- Memory usage stays under target

### Phase 5: Polish & Optimization (Week 5)

**Goals:**
- Performance optimization
- Accessibility improvements
- Cross-browser testing

**Tasks:**
1. Run Lighthouse audit and fix issues
2. Optimize CSS (remove unused, minify)
3. Optimize JavaScript (tree-shake, minify)
4. Add keyboard navigation
5. Add ARIA labels
6. Test on target browsers
7. Add PWA capabilities (optional)

**Deliverables:**
- Optimized production build
- Accessibility audit pass
- Browser compatibility verified

**Success Criteria:**
- Lighthouse score > 90
- All accessibility checks pass
- Works on all target browsers

### Phase 6: Advanced Features (Week 6+)

**Goals:**
- Advanced features and customization
- User preferences
- Historical data

**Tasks:**
1. Add time range selector for charts
2. Implement table sorting and filtering
3. Add export functionality (CSV, PDF)
4. Add user preferences (theme, layout)
5. Implement historical data view
6. Add alert configuration UI
7. Add keyboard shortcuts help

**Deliverables:**
- Feature-complete dashboard
- User customization options
- Documentation

**Success Criteria:**
- All features from requirements implemented
- Users can customize experience
- Documentation is complete

---

## WebSocket Protocol Specification

### Connection

```javascript
// Connection URL
const WS_URL = 'wss://api.alfred.local/ws/dashboard';

// Connection with authentication
const ws = new WebSocket(`${WS_URL}?token=${authToken}`);
```

### Message Types

**Client → Server:**
```javascript
// Subscribe to channels
{
  type: 'subscribe',
  channels: ['market', 'portfolio', 'signals', 'system']
}

// Unsubscribe
{
  type: 'unsubscribe',
  channels: ['market']
}

// Request historical data
{
  type: 'request',
  id: 'req-123',
  data: {
    channel: 'portfolio',
    action: 'getPnlHistory',
    params: { range: '1D' }
  }
}

// Ping (keep-alive)
{
  type: 'ping',
  timestamp: 1708320000000
}
```

**Server → Client:**
```javascript
// Market data update
{
  type: 'update',
  channel: 'market',
  data: {
    symbol: 'NIFTY',
    price: 22465.30,
    change: 125.50,
    changePercent: 0.56,
    timestamp: '2026-02-19T09:15:32.000Z'
  }
}

// Portfolio snapshot
{
  type: 'snapshot',
  channel: 'portfolio',
  data: {
    totalPnl: 12450.50,
    dayPnl: 8230.25,
    openPnl: 4220.25,
    marginUsed: 65.2,
    positions: [...]
  }
}

// Position update
{
  type: 'update',
  channel: 'portfolio',
  data: {
    type: 'position',
    position: {
      symbol: 'NIFTY25FEB22400CE',
      quantity: 50,
      avgPrice: 22450.00,
      ltp: 22465.00,
      pnl: 750.00
    }
  }
}

// Signal event
{
  type: 'update',
  channel: 'signals',
  data: {
    type: 'new_signal',
    signal: {
      id: 'sig-456',
      symbol: 'NIFTY',
      strike: 22500,
      type: 'CE',
      action: 'BUY',
      confidence: 78,
      entry: 22500,
      target: 22700,
      stopLoss: 22400
    }
  }
}

// System alert
{
  type: 'alert',
  data: {
    severity: 'critical',
    title: 'Margin Utilization High',
    message: 'Current margin utilization is 85%',
    timestamp: '2026-02-19T09:15:32.000Z'
  }
}

// Pong (keep-alive response)
{
  type: 'pong',
  timestamp: 1708320000000,
  serverTime: 1708320000100
}

// Error
{
  type: 'error',
  code: 'AUTH_FAILED',
  message: 'Authentication token expired'
}
```

### Reconnection Strategy

```javascript
const RECONNECT_STRATEGY = {
  maxAttempts: 10,
  baseDelay: 1000,      // 1 second
  maxDelay: 30000,      // 30 seconds
  backoffMultiplier: 2, // Exponential backoff
  jitter: 0.1           // 10% random jitter
};

// Formula: delay = min(baseDelay * (2 ^ attempt), maxDelay) * (1 + random(-jitter, jitter))
```

---

## API Endpoints (HTTP Fallback)

### Portfolio

```
GET /api/portfolio/summary
Response: {
  totalPnl: number,
  dayPnl: number,
  openPnl: number,
  usedMargin: number,
  availableMargin: number,
  positions: Position[]
}

GET /api/portfolio/pnl-history?range=1D|1W|1M|1Y
Response: {
  data: [{ timestamp: string, pnl: number }]
}
```

### Market

```
GET /api/market/indices
Response: {
  indices: [
    { symbol: 'NIFTY', price: number, change: number, changePercent: number },
    { symbol: 'BANKNIFTY', price: number, change: number, changePercent: number }
  ]
}
```

### Signals

```
GET /api/signals?status=new|pending|approved|rejected|executed
Response: {
  signals: Signal[]
}

POST /api/signals/:id/approve
POST /api/signals/:id/reject
```

### System

```
GET /api/system/agents
GET /api/system/cron-jobs
GET /api/system/security-issues
GET /api/system/logs?limit=100
```

---

## Risk Metrics Calculation

### Risk Score Algorithm

```javascript
function calculateRiskScore(metrics) {
  const weights = {
    marginUtilization: 0.30,  // 0-100%
    concentration: 0.25,      // 0-100%
    volatility: 0.20,         // 0-100%
    drawdown: 0.15,           // 0-100%
    correlation: 0.10         // 0-100%
  };
  
  // Normalize each metric to 0-100 scale
  const normalized = {
    marginUtilization: metrics.marginUsed,
    concentration: calculateConcentration(metrics.positions),
    volatility: metrics.portfolioVolatility * 100,
    drawdown: metrics.maxDrawdown * 100,
    correlation: calculateCorrelation(metrics.positions)
  };
  
  // Weighted sum
  let score = 0;
  for (const [key, weight] of Object.entries(weights)) {
    score += normalized[key] * weight;
  }
  
  return Math.round(score);
}

// Risk levels
// 0-30: LOW (green)
// 31-60: MEDIUM (yellow)
// 61-80: HIGH (orange)
// 81-100: CRITICAL (red)
```

### Value at Risk (VaR)

```javascript
// Historical VaR (95% confidence)
function calculateVaR(returns, confidence = 0.95) {
  const sorted = returns.sort((a, b) => a - b);
  const index = Math.floor((1 - confidence) * sorted.length);
  return sorted[index];
}
```

---

## Testing Strategy

### Unit Tests

```javascript
// Test formatters
// Test state transformations
// Test utility functions
```

### Integration Tests

```javascript
// Test WebSocket connection
// Test API client
// Test component rendering with data
```

### Performance Tests

```javascript
// Measure render times
// Measure memory usage
// Test with large datasets
```

### Manual Testing Checklist

- [ ] Layout responsive on all breakpoints
- [ ] All animations smooth at 60fps
- [ ] Price updates flash correctly
- [ ] WebSocket reconnects on disconnect
- [ ] Table sorting works
- [ ] Charts render correctly
- [ ] Alerts display and dismiss
- [ ] Keyboard navigation works
- [ ] Screen reader compatible

---

## Deployment Checklist

### Pre-deployment

- [ ] All features implemented
- [ ] Code reviewed
- [ ] Tests passing
- [ ] Performance audited
- [ ] Accessibility checked
- [ ] Browser compatibility verified
- [ ] Documentation complete

### Deployment

- [ ] Build production assets
- [ ] Deploy to staging
- [ ] Smoke tests on staging
- [ ] Deploy to production
- [ ] Monitor error rates
- [ ] Monitor performance metrics

### Post-deployment

- [ ] Verify all data sources connected
- [ ] Check WebSocket connections stable
- [ ] Monitor user feedback
- [ ] Prepare rollback plan

---

## Appendix A: Icon Set

```
📊 Dashboard
📈 Trading / Charts
📉 Loss / Down
💰 Profit / Money
⚡ Action / Fast
🔒 Security
🛡️ Protection
🤖 Agent / Bot
⏰ Time / Clock
✓ Success / Check
✗ Error / Close
⚠️ Warning
ℹ️ Info
👁️ View / Eye
📝 Edit
🗑️ Delete
⚙️ Settings
🔍 Search
📥 Download
📤 Upload
🔄 Refresh
📜 Logs
🎯 Target
📋 List
🔗 Link
💾 Save
🏠 Home
← → ↑ ↓ Arrows
```

---

## Appendix B: Accessibility Requirements

### WCAG 2.1 Level AA Compliance

1. **Color Contrast**
   - Text on background: 4.5:1 minimum
   - Large text: 3:1 minimum
   - UI components: 3:1 minimum

2. **Keyboard Navigation**
   - All interactive elements focusable
   - Visible focus indicators
   - Logical tab order

3. **Screen Reader Support**
   - ARIA labels on all icons
   - Table headers marked
   - Live regions for updates

4. **Motion**
   - Respect `prefers-reduced-motion`
   - No auto-playing animations

---

## Appendix C: Performance Budget

| Resource | Budget | Notes |
|----------|--------|-------|
| HTML | 50KB | Initial payload |
| CSS | 30KB | Minified + gzipped |
| JavaScript | 100KB | Minified + gzipped (excluding Chart.js) |
| Chart.js | 60KB | CDN cached |
| Images | 0KB | Use SVG only |
| Total | < 250KB | First load |
| WebSocket messages | < 1KB each | Keep payloads small |

---

*Document Version: 1.0*
*Created: 2026-02-19*
*Status: Planning Phase - Ready for Implementation*
