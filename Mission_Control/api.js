/**
 * Mission Control API Client
 * Frontend API layer for real-time dashboard data
 * 
 * Provides methods to fetch trading data, P&L, agent status,
 * cron jobs, and security audit results with EventEmitter support
 * for real-time updates.
 */

// Simple EventEmitter implementation for browser (defined first)
class EventEmitter {
    constructor() {
        this.events = {};
    }

    on(event, listener) {
        if (!this.events[event]) {
            this.events[event] = [];
        }
        this.events[event].push(listener);
        return this;
    }

    off(event, listener) {
        if (!this.events[event]) return this;
        this.events[event] = this.events[event].filter(l => l !== listener);
        return this;
    }

    emit(event, ...args) {
        if (!this.events[event]) return this;
        this.events[event].forEach(listener => {
            try {
                listener.apply(this, args);
            } catch (error) {
                console.error(`Error in event listener for ${event}:`, error);
            }
        });
        return this;
    }

    once(event, listener) {
        const onceWrapper = (...args) => {
            this.off(event, onceWrapper);
            listener.apply(this, args);
        };
        this.on(event, onceWrapper);
        return this;
    }
}

// EventEmitter for real-time updates
class MissionControlEmitter extends EventEmitter {
    constructor() {
        super();
        this.isConnected = false;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.ws = null;
    }

    connect() {
        // Placeholder for WebSocket connection
        this.isConnected = true;
        this.emit('connected');
    }

    disconnect() {
        this.isConnected = false;
        if (this.ws) {
            this.ws.close();
        }
        this.emit('disconnected');
    }
}

// API Configuration
const API_CONFIG = {
    baseUrl: 'http://localhost:8080/api/v1',
    timeout: 30000,
    retries: 3,
    retryDelay: 1000
};

/**
 * Custom API Error class
 */
class APIError extends Error {
    constructor(message, status = null, code = null, details = null) {
        super(message);
        this.name = 'APIError';
        this.status = status;
        this.code = code;
        this.details = details;
        this.timestamp = new Date().toISOString();
    }

    toJSON() {
        return {
            error: this.name,
            message: this.message,
            status: this.status,
            code: this.code,
            details: this.details,
            timestamp: this.timestamp
        };
    }
}

/**
 * Utility function for making API requests with retry logic
 */
async function fetchWithRetry(url, options = {}, maxRetries = API_CONFIG.retries) {
    let lastError;

    for (let attempt = 0; attempt <= maxRetries; attempt++) {
        try {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), API_CONFIG.timeout);

            const response = await fetch(url, {
                ...options,
                signal: controller.signal,
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                    ...options.headers
                }
            });

            clearTimeout(timeoutId);

            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
                throw new APIError(
                    errorData.message || `HTTP Error: ${response.status}`,
                    response.status,
                    errorData.code || `HTTP_${response.status}`,
                    errorData.details
                );
            }

            const data = await response.json();
            return data;
        } catch (error) {
            lastError = error;

            if (error.name === 'AbortError') {
                lastError = new APIError('Request timeout', 408, 'TIMEOUT');
            }

            if (attempt < maxRetries) {
                await new Promise(resolve => setTimeout(resolve, API_CONFIG.retryDelay * (attempt + 1)));
                continue;
            }

            throw lastError;
        }
    }

    throw lastError;
}

/**
 * API Client for Mission Control Dashboard
 */
class MissionControlAPI extends EventEmitter {
    constructor(config = {}) {
        super();
        this.config = { ...API_CONFIG, ...config };
        this.cache = new Map();
        this.cacheTTL = 5000; // 5 seconds default cache
        this.autoRefreshInterval = null;
    }

    // ============== TRADING DATA ==============

    /**
     * Fetch open and closed trades from trading.db
     * @param {Object} options - Query options
     * @param {string} options.status - 'open', 'closed', or 'all'
     * @param {string} options.startDate - ISO date string
     * @param {string} options.endDate - ISO date string
     * @param {string} options.symbol - Filter by symbol
     * @returns {Promise<Object>} Trading data object
     */
    async fetchTradingData(options = {}) {
        const cacheKey = `trading_${JSON.stringify(options)}`;
        
        if (this.cache.has(cacheKey)) {
            const cached = this.cache.get(cacheKey);
            if (Date.now() - cached.timestamp < this.cacheTTL) {
                return cached.data;
            }
        }

        try {
            const queryParams = new URLSearchParams();
            if (options.status) queryParams.append('status', options.status);
            if (options.startDate) queryParams.append('startDate', options.startDate);
            if (options.endDate) queryParams.append('endDate', options.endDate);
            if (options.symbol) queryParams.append('symbol', options.symbol);

            const data = await fetchWithRetry(
                `${this.config.baseUrl}/trades?${queryParams.toString()}`
            );

            const result = {
                openTrades: data.openTrades || [],
                closedTrades: data.closedTrades || [],
                totalOpen: data.openTrades?.length || 0,
                totalClosed: data.closedTrades?.length || 0,
                summary: data.summary || {}
            };

            this.cache.set(cacheKey, { data: result, timestamp: Date.now() });
            this.emit('tradingDataUpdated', result);

            return result;
        } catch (error) {
            console.error('Failed to fetch trading data:', error);
            this.emit('error', { type: 'trading', error });
            throw error;
        }
    }

    /**
     * Fetch P&L calculations
     * @param {Object} options - P&L options
     * @param {string} options.period - 'daily', 'weekly', 'monthly', 'yearly', 'all'
     * @param {boolean} options.includeRealized - Include realized P&L
     * @param {boolean} options.includeUnrealized - Include unrealized P&L
     * @returns {Promise<Object>} P&L data
     */
    async fetchPNL(options = { period: 'daily' }) {
        try {
            const queryParams = new URLSearchParams();
            queryParams.append('period', options.period || 'daily');
            if (options.includeRealized !== undefined) {
                queryParams.append('realized', options.includeRealized);
            }
            if (options.includeUnrealized !== undefined) {
                queryParams.append('unrealized', options.includeUnrealized);
            }

            const data = await fetchWithRetry(
                `${this.config.baseUrl}/pnl?${queryParams.toString()}`
            );

            const result = {
                period: options.period,
                realized: data.realized || 0,
                unrealized: data.unrealized || 0,
                total: (data.realized || 0) + (data.unrealized || 0),
                currency: data.currency || '₹',
                percentage: data.percentage || 0,
                tradeCount: data.tradeCount || 0,
                winRate: data.winRate || 0,
                history: data.history || []
            };

            this.emit('pnlUpdated', result);
            return result;
        } catch (error) {
            console.error('Failed to fetch P&L:', error);
            this.emit('error', { type: 'pnl', error });
            throw error;
        }
    }

    /**
     * Fetch real-time P&L for dashboard display
     * @returns {Promise<Object>} Real-time P&L summary
     */
    async fetchRealTimePNL() {
        try {
            const data = await fetchWithRetry(`${this.config.baseUrl}/pnl/realtime`);
            
            return {
                daily: data.daily || 0,
                weekly: data.weekly || 0,
                monthly: data.monthly || 0,
                allTime: data.allTime || 0,
                todayTrades: data.todayTrades || 0,
                openPositions: data.openPositions || 0,
                currency: data.currency || '₹',
                lastUpdated: data.lastUpdated || new Date().toISOString()
            };
        } catch (error) {
            console.error('Failed to fetch real-time P&L:', error);
            throw error;
        }
    }

    // ============== AGENT STATUS ==============

    /**
     * Fetch agent health and status from sessions
     * @param {Object} options - Query options
     * @param {string} options.status - Filter by status: 'running', 'completed', 'failed', 'all'
     * @returns {Promise<Object>} Agent status data
     */
    async fetchAgentStatus(options = {}) {
        try {
            const queryParams = new URLSearchParams();
            if (options.status && options.status !== 'all') {
                queryParams.append('status', options.status);
            }

            const data = await fetchWithRetry(
                `${this.config.baseUrl}/agents?${queryParams.toString()}`
            );

            const result = {
                agents: data.agents || [],
                running: data.agents?.filter(a => a.status === 'running').length || 0,
                completed: data.agents?.filter(a => a.status === 'completed').length || 0,
                failed: data.agents?.filter(a => a.status === 'failed').length || 0,
                pending: data.agents?.filter(a => a.status === 'pending').length || 0,
                total: data.agents?.length || 0
            };

            this.emit('agentStatusUpdated', result);
            return result;
        } catch (error) {
            console.error('Failed to fetch agent status:', error);
            this.emit('error', { type: 'agents', error });
            throw error;
        }
    }

    /**
     * Fetch details for a specific agent
     * @param {string} agentId - Agent ID
     * @returns {Promise<Object>} Agent details
     */
    async fetchAgentDetails(agentId) {
        try {
            const data = await fetchWithRetry(
                `${this.config.baseUrl}/agents/${agentId}`
            );
            return {
                id: data.id,
                name: data.name,
                task: data.task,
                status: data.status,
                emoji: data.emoji,
                startTime: data.startTime,
                endTime: data.endTime,
                duration: data.duration,
                logs: data.logs || [],
                progress: data.progress || 0,
                assignedIssues: data.assignedIssues || []
            };
        } catch (error) {
            console.error(`Failed to fetch agent details for ${agentId}:`, error);
            throw error;
        }
    }

    // ============== CRON JOBS ==============

    /**
     * Fetch cron job status
     * @returns {Promise<Array>} Array of cron job objects
     */
    async fetchCronJobs() {
        try {
            const data = await fetchWithRetry(`${this.config.baseUrl}/cron-jobs`);

            const result = (data.jobs || []).map(job => ({
                name: job.name,
                schedule: job.schedule,
                lastRun: job.lastRun,
                lastRunTimestamp: job.lastRunTimestamp,
                status: job.status, // 'Success', 'Failed', 'Running', 'Timeout'
                nextRun: job.nextRun,
                nextRunTimestamp: job.nextRunTimestamp,
                enabled: job.enabled !== false,
                description: job.description || '',
                executionTime: job.executionTime || null
            }));

            this.emit('cronJobsUpdated', result);
            return result;
        } catch (error) {
            console.error('Failed to fetch cron jobs:', error);
            this.emit('error', { type: 'cron', error });
            throw error;
        }
    }

    /**
     * Trigger a cron job manually
     * @param {string} jobName - Name of the job to trigger
     * @returns {Promise<Object>} Trigger result
     */
    async triggerCronJob(jobName) {
        try {
            const data = await fetchWithRetry(
                `${this.config.baseUrl}/cron-jobs/${jobName}/trigger`,
                { method: 'POST' }
            );
            this.emit('cronJobTriggered', { jobName, result: data });
            return data;
        } catch (error) {
            console.error(`Failed to trigger cron job ${jobName}:`, error);
            throw error;
        }
    }

    // ============== SECURITY STATUS ==============

    /**
     * Fetch security audit results
     * @param {Object} options - Query options
     * @param {string} options.severity - Filter by severity: 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'
     * @param {string} options.status - Filter by status: 'Pending', 'In Progress', 'Fixed'
     * @returns {Promise<Object>} Security audit data
     */
    async fetchSecurityStatus(options = {}) {
        try {
            const queryParams = new URLSearchParams();
            if (options.severity) queryParams.append('severity', options.severity);
            if (options.status) queryParams.append('status', options.status);

            const data = await fetchWithRetry(
                `${this.config.baseUrl}/security?${queryParams.toString()}`
            );

            const issues = data.issues || [];
            const result = {
                issues: issues,
                total: issues.length,
                critical: issues.filter(i => i.severity === 'CRITICAL').length,
                high: issues.filter(i => i.severity === 'HIGH').length,
                medium: issues.filter(i => i.severity === 'MEDIUM').length,
                low: issues.filter(i => i.severity === 'LOW').length,
                fixed: issues.filter(i => i.status === 'Fixed').length,
                inProgress: issues.filter(i => i.status === 'In Progress').length,
                pending: issues.filter(i => i.status === 'Pending').length,
                lastScan: data.lastScan || new Date().toISOString(),
                scanStatus: data.scanStatus || 'completed'
            };

            this.emit('securityStatusUpdated', result);
            return result;
        } catch (error) {
            console.error('Failed to fetch security status:', error);
            this.emit('error', { type: 'security', error });
            throw error;
        }
    }

    /**
     * Run a new security scan
     * @returns {Promise<Object>} Scan initiation result
     */
    async runSecurityScan() {
        try {
            const data = await fetchWithRetry(
                `${this.config.baseUrl}/security/scan`,
                { method: 'POST' }
            );
            this.emit('securityScanStarted', data);
            return data;
        } catch (error) {
            console.error('Failed to start security scan:', error);
            throw error;
        }
    }

    // ============== SYSTEM STATUS ==============

    /**
     * Fetch overall system status
     * @returns {Promise<Object>} System status object
     */
    async fetchSystemStatus() {
        try {
            const data = await fetchWithRetry(`${this.config.baseUrl}/system/status`);

            return {
                status: data.status || 'operational', // operational, degraded, critical
                gateway: {
                    online: data.gateway?.online || false,
                    url: data.gateway?.url || 'localhost:8000',
                    lastCheck: data.gateway?.lastCheck || new Date().toISOString()
                },
                database: {
                    connected: data.database?.connected || false,
                    latency: data.database?.latency || 0
                },
                timestamp: data.timestamp || new Date().toISOString(),
                version: data.version || '1.0.0'
            };
        } catch (error) {
            console.error('Failed to fetch system status:', error);
            throw error;
        }
    }

    // ============== AUTO-REFRESH ==============

    /**
     * Start auto-refresh for dashboard data
     * @param {number} intervalMs - Refresh interval in milliseconds (default: 30000)
     */
    startAutoRefresh(intervalMs = 30000) {
        if (this.autoRefreshInterval) {
            this.stopAutoRefresh();
        }

        this.autoRefreshInterval = setInterval(async () => {
            try {
                await Promise.all([
                    this.fetchTradingData(),
                    this.fetchRealTimePNL(),
                    this.fetchAgentStatus(),
                    this.fetchCronJobs(),
                    this.fetchSecurityStatus()
                ]);
                this.emit('refreshComplete');
            } catch (error) {
                console.error('Auto-refresh failed:', error);
                this.emit('refreshError', error);
            }
        }, intervalMs);

        this.emit('autoRefreshStarted', { interval: intervalMs });
    }

    /**
     * Stop auto-refresh
     */
    stopAutoRefresh() {
        if (this.autoRefreshInterval) {
            clearInterval(this.autoRefreshInterval);
            this.autoRefreshInterval = null;
            this.emit('autoRefreshStopped');
        }
    }

    /**
     * Clear cache
     */
    clearCache() {
        this.cache.clear();
        this.emit('cacheCleared');
    }
}

// ============== MOCK API (for development) ==============

/**
 * Mock API client for development without backend
 */
class MockMissionControlAPI extends MissionControlAPI {
    constructor(config = {}) {
        super(config);
        this.mockEnabled = true;
    }

    async fetchTradingData(options = {}) {
        // Simulate network delay
        await new Promise(resolve => setTimeout(resolve, 200));

        const mockData = {
            openTrades: [
                {
                    id: 'TRADE-001',
                    symbol: 'RELIANCE',
                    entryPrice: 2450.50,
                    currentPrice: 2465.00,
                    quantity: 100,
                    unrealizedPnL: 1450.00,
                    entryTime: new Date(Date.now() - 3600000).toISOString(),
                    strategy: 'momentum'
                },
                {
                    id: 'TRADE-002',
                    symbol: 'TCS',
                    entryPrice: 3450.00,
                    currentPrice: 3440.50,
                    quantity: 50,
                    unrealizedPnL: -475.00,
                    entryTime: new Date(Date.now() - 7200000).toISOString(),
                    strategy: 'breakout'
                }
            ],
            closedTrades: [
                {
                    id: 'TRADE-000',
                    symbol: 'INFY',
                    entryPrice: 1450.00,
                    exitPrice: 1465.50,
                    quantity: 200,
                    realizedPnL: 3100.00,
                    entryTime: new Date(Date.now() - 86400000).toISOString(),
                    exitTime: new Date(Date.now() - 43200000).toISOString(),
                    strategy: 'mean_reversion'
                }
            ],
            summary: {
                totalOpenValue: 422750.00,
                totalUnrealizedPnL: 975.00,
                avgPositionSize: 175
            }
        };

        const result = {
            openTrades: mockData.openTrades,
            closedTrades: mockData.closedTrades,
            totalOpen: mockData.openTrades.length,
            totalClosed: mockData.closedTrades.length,
            summary: mockData.summary
        };

        this.emit('tradingDataUpdated', result);
        return result;
    }

    async fetchPNL(options = { period: 'daily' }) {
        await new Promise(resolve => setTimeout(resolve, 150));

        const mockData = {
            daily: { realized: 3100, unrealized: 975, total: 4075, percentage: 1.25 },
            weekly: { realized: 12500, unrealized: 2100, total: 14600, percentage: 3.2 },
            monthly: { realized: 45200, unrealized: 5400, total: 50600, percentage: 8.5 },
            allTime: { realized: 125000, unrealized: 12000, total: 137000, percentage: 22.5 }
        };

        const period = options.period || 'daily';
        const data = mockData[period] || mockData.daily;

        const result = {
            period: period,
            realized: data.realized,
            unrealized: data.unrealized,
            total: data.total,
            currency: '₹',
            percentage: data.percentage,
            tradeCount: Math.floor(Math.random() * 20) + 5,
            winRate: 68.5,
            history: Array.from({ length: 30 }, (_, i) => ({
                date: new Date(Date.now() - (29 - i) * 86400000).toISOString().split('T')[0],
                pnl: (Math.random() * 2000 - 500).toFixed(2)
            }))
        };

        this.emit('pnlUpdated', result);
        return result;
    }

    async fetchRealTimePNL() {
        await new Promise(resolve => setTimeout(resolve, 100));

        return {
            daily: 4075,
            weekly: 14600,
            monthly: 50600,
            allTime: 137000,
            todayTrades: 3,
            openPositions: 2,
            currency: '₹',
            lastUpdated: new Date().toISOString()
        };
    }

    async fetchAgentStatus(options = {}) {
        await new Promise(resolve => setTimeout(resolve, 180));

        const agents = [
            {
                id: 'agent-1',
                name: 'Security Fixer #1',
                task: 'Critical security fixes (trade execution)',
                status: 'completed',
                emoji: '🛡️',
                startTime: new Date(Date.now() - 86400000).toISOString(),
                endTime: new Date(Date.now() - 3600000).toISOString(),
                progress: 100
            },
            {
                id: 'agent-2',
                name: 'Security Fixer #2',
                task: 'SQL injection prevention',
                status: 'running',
                emoji: '🔐',
                startTime: new Date(Date.now() - 3600000).toISOString(),
                progress: 65
            },
            {
                id: 'agent-3',
                name: 'Performance Optimizer',
                task: 'Cache eviction optimization',
                status: 'pending',
                emoji: '⚡',
                progress: 0
            },
            {
                id: 'agent-4',
                name: 'Test Coverage Agent',
                task: 'Add comprehensive tests',
                status: 'running',
                emoji: '🧪',
                startTime: new Date(Date.now() - 7200000).toISOString(),
                progress: 42
            }
        ];

        const result = {
            agents: options.status && options.status !== 'all' 
                ? agents.filter(a => a.status === options.status)
                : agents,
            running: agents.filter(a => a.status === 'running').length,
            completed: agents.filter(a => a.status === 'completed').length,
            failed: agents.filter(a => a.status === 'failed').length,
            pending: agents.filter(a => a.status === 'pending').length,
            total: agents.length
        };

        this.emit('agentStatusUpdated', result);
        return result;
    }

    async fetchCronJobs() {
        await new Promise(resolve => setTimeout(resolve, 120));

        const jobs = [
            {
                name: 'market-daily',
                schedule: '9:00 AM',
                lastRun: 'Today 09:00',
                lastRunTimestamp: new Date().setHours(9, 0, 0, 0),
                status: 'Success',
                nextRun: 'Tomorrow 09:00',
                nextRunTimestamp: new Date(Date.now() + 86400000).setHours(9, 0, 0, 0),
                enabled: true,
                description: 'Daily market data refresh',
                executionTime: 45.2
            },
            {
                name: 'execute-approved-trades',
                schedule: 'Every 5 min (9-16)',
                lastRun: 'Today 16:35',
                lastRunTimestamp: new Date().setHours(16, 35, 0, 0),
                status: 'Success',
                nextRun: 'Tomorrow 09:00',
                nextRunTimestamp: new Date(Date.now() + 86400000).setHours(9, 0, 0, 0),
                enabled: true,
                description: 'Execute approved trading orders',
                executionTime: 12.5
            },
            {
                name: 'paper-trading-auto-approve',
                schedule: 'Hourly (10-15)',
                lastRun: 'Today 15:00',
                lastRunTimestamp: new Date().setHours(15, 0, 0, 0),
                status: 'Timeout',
                nextRun: 'Tomorrow 10:00',
                nextRunTimestamp: new Date(Date.now() + 86400000).setHours(10, 0, 0, 0),
                enabled: true,
                description: 'Auto-approve paper trades',
                executionTime: 300.0
            },
            {
                name: 'daily-backtest',
                schedule: '4:00 PM',
                lastRun: 'Yesterday 16:00',
                lastRunTimestamp: new Date(Date.now() - 86400000).setHours(16, 0, 0, 0),
                status: 'Timeout',
                nextRun: 'Today 16:00',
                nextRunTimestamp: new Date().setHours(16, 0, 0, 0),
                enabled: true,
                description: 'Daily strategy backtest',
                executionTime: 600.0
            }
        ];

        this.emit('cronJobsUpdated', jobs);
        return jobs;
    }

    async fetchSecurityStatus(options = {}) {
        await new Promise(resolve => setTimeout(resolve, 160));

        const issues = [
            { id: 'SEC-001', severity: 'CRITICAL', issue: 'Hardcoded Telegram Chat ID', file: 'execute_approved_trades.py', status: 'Fixed', agent: 'Security Fixer #1' },
            { id: 'SEC-002', severity: 'CRITICAL', issue: 'SQL Injection Risk', file: 'repository.py', status: 'In Progress', agent: 'Security Fixer #2' },
            { id: 'SEC-003', severity: 'CRITICAL', issue: 'Unbounded Memory Growth', file: 'messaging.py', status: 'Pending', agent: 'Unassigned' },
            { id: 'SEC-004', severity: 'HIGH', issue: 'No Rate Limiting', file: 'execute_approved_trades.py', status: 'Fixed', agent: 'Security Fixer #1' },
            { id: 'SEC-005', severity: 'HIGH', issue: 'Mock Prices in Production', file: 'execute_approved_trades.py', status: 'Fixed', agent: 'Security Fixer #1' },
            { id: 'SEC-006', severity: 'HIGH', issue: 'Missing Input Validation', file: 'execute_approved_trades.py', status: 'Fixed', agent: 'Security Fixer #1' },
            { id: 'SEC-007', severity: 'HIGH', issue: 'No Authentication', file: 'execute_approved_trades.py', status: 'Pending', agent: 'Unassigned' },
            { id: 'SEC-008', severity: 'HIGH', issue: 'Race Condition in Lock Creation', file: 'messaging.py', status: 'Pending', agent: 'Unassigned' },
            { id: 'SEC-009', severity: 'HIGH', issue: 'Inefficient Cache Eviction', file: 'groww_connector.py', status: 'Pending', agent: 'Unassigned' },
            { id: 'SEC-010', severity: 'HIGH', issue: 'No Response Size Limits', file: 'zai_client.py', status: 'Pending', agent: 'Unassigned' }
        ];

        let filtered = issues;
        if (options.severity) {
            filtered = filtered.filter(i => i.severity === options.severity);
        }
        if (options.status) {
            filtered = filtered.filter(i => i.status === options.status);
        }

        const result = {
            issues: filtered,
            total: filtered.length,
            critical: issues.filter(i => i.severity === 'CRITICAL').length,
            high: issues.filter(i => i.severity === 'HIGH').length,
            medium: issues.filter(i => i.severity === 'MEDIUM').length,
            low: issues.filter(i => i.severity === 'LOW').length,
            fixed: issues.filter(i => i.status === 'Fixed').length,
            inProgress: issues.filter(i => i.status === 'In Progress').length,
            pending: issues.filter(i => i.status === 'Pending').length,
            lastScan: new Date().toISOString(),
            scanStatus: 'completed'
        };

        this.emit('securityStatusUpdated', result);
        return result;
    }

    async fetchSystemStatus() {
        await new Promise(resolve => setTimeout(resolve, 100));

        return {
            status: 'operational',
            gateway: {
                online: true,
                url: 'localhost:8000',
                lastCheck: new Date().toISOString()
            },
            database: {
                connected: true,
                latency: 12
            },
            timestamp: new Date().toISOString(),
            version: '1.0.0'
        };
    }
}

// ============== EXPORTS ==============

// Export for ES modules
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        MissionControlAPI,
        MockMissionControlAPI,
        EventEmitter,
        APIError,
        MissionControlEmitter
    };
}

// Create global instance for browser
if (typeof window !== 'undefined') {
    window.MissionControlAPI = MissionControlAPI;
    window.MockMissionControlAPI = MockMissionControlAPI;
    window.EventEmitter = EventEmitter;
    window.APIError = APIError;

    // Auto-initialize mock API for development
    window.missionControlAPI = new MockMissionControlAPI();
}
