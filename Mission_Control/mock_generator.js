/**
 * Mission Control Mock Data Generator
 * Generates sample data for development and testing
 * 
 * Includes:
 * - Sample trade generation with realistic Indian stocks
 * - P&L curve simulation with various market conditions
 * - Agent status scenarios
 * - Security issues
 * - Cron job configurations
 */

const { EventEmitter } = require('./api.js');

/**
 * Configuration for mock data generation
 */
const MOCK_CONFIG = {
    currency: '₹',
    symbols: ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL', 'ITC'],
    strategies: ['momentum', 'breakout', 'mean_reversion', 'scalping', 'trend_following'],
    sides: ['BUY', 'SELL'],
    agentNames: [
        'Security Fixer #1', 'Security Fixer #2', 'Performance Optimizer', 
        'Test Coverage Agent', 'Data Cleaner', 'Code Reviewer', 'Deploy Bot'
    ],
    agentTasks: [
        'Critical security fixes (trade execution)',
        'SQL injection prevention',
        'Cache eviction optimization',
        'Add comprehensive tests',
        'Database migration cleanup',
        'Static analysis review',
        'Production deployment'
    ],
    securitySeverities: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'],
    securityStatuses: ['Pending', 'In Progress', 'Fixed'],
    cronJobNames: [
        'market-daily',
        'execute-approved-trades',
        'paper-trading-auto-approve',
        'daily-backtest',
        'risk-calculation',
        'cleanup-old-data',
        'generate-reports'
    ]
};

/**
 * Utility functions
 */
const Utils = {
    /**
     * Generate random number between min and max
     */
    random: (min, max) => Math.random() * (max - min) + min,
    
    /**
     * Generate random integer between min and max (inclusive)
     */
    randomInt: (min, max) => Math.floor(Math.random() * (max - min + 1)) + min,
    
    /**
     * Pick random element from array
     */
    randomPick: (arr) => arr[Math.floor(Math.random() * arr.length)],
    
    /**
     * Generate random date within range
     */
    randomDate: (daysBack = 30) => {
        const now = new Date();
        const past = new Date(now.getTime() - (daysBack * 24 * 60 * 60 * 1000));
        return new Date(past.getTime() + Math.random() * (now.getTime() - past.getTime()));
    },
    
    /**
     * Format currency
     */
    formatCurrency: (amount) => {
        return new Intl.NumberFormat('en-IN', {
            style: 'currency',
            currency: 'INR',
            maximumFractionDigits: 0
        }).format(amount);
    },
    
    /**
     * Generate UUID-like ID
     */
    generateId: (prefix = '') => {
        const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
        let id = prefix;
        for (let i = 0; i < 6; i++) {
            id += chars.charAt(Math.floor(Math.random() * chars.length));
        }
        return id;
    },
    
    /**
     * Format relative time
     */
    timeAgo: (date) => {
        const seconds = Math.floor((new Date() - date) / 1000);
        if (seconds < 60) return 'Just now';
        const minutes = Math.floor(seconds / 60);
        if (minutes < 60) return `${minutes}m ago`;
        const hours = Math.floor(minutes / 60);
        if (hours < 24) return `${hours}h ago`;
        const days = Math.floor(hours / 24);
        if (days === 1) return 'Yesterday';
        return `${days} days ago`;
    }
};

/**
 * Mock Data Generator Class
 */
class MockDataGenerator extends EventEmitter {
    constructor(config = {}) {
        super();
        this.config = { ...MOCK_CONFIG, ...config };
        this.trades = [];
        this.agents = [];
        this.securityIssues = [];
        this.cronJobs = [];
    }

    // ============== TRADE GENERATION ==============

    /**
     * Generate sample stock price based on symbol
     */
    generateBasePrice(symbol) {
        const prices = {
            'RELIANCE': 2450,
            'TCS': 3450,
            'INFY': 1450,
            'HDFCBANK': 1620,
            'ICICIBANK': 940,
            'SBIN': 620,
            'BHARTIARTL': 960,
            'ITC': 420
        };
        return prices[symbol] || 1000;
    }

    /**
     * Generate a single trade
     */
    generateTrade(overrides = {}) {
        const symbol = overrides.symbol || Utils.randomPick(this.config.symbols);
        const basePrice = this.generateBasePrice(symbol);
        const entryPrice = basePrice + Utils.random(-50, 50);
        const isClosed = overrides.status === 'closed' || 
                        (overrides.status !== 'open' && Math.random() > 0.3);
        
        const entryTime = overrides.entryTime || Utils.randomDate(30);
        
        let exitPrice = null;
        let exitTime = null;
        let status = 'open';
        
        if (isClosed) {
            status = 'closed';
            // Random exit between 1-5 days after entry
            exitTime = new Date(entryTime.getTime() + Utils.randomInt(1, 5) * 24 * 60 * 60 * 1000);
            if (exitTime > new Date()) {
                exitTime = new Date();
            }
            // 60% win rate
            const isWin = Math.random() < 0.6;
            const pnlPercent = isWin ? Utils.random(0.5, 5) : Utils.random(-5, -0.5);
            exitPrice = entryPrice * (1 + pnlPercent / 100);
        }

        return {
            id: overrides.id || Utils.generateId('TRADE-'),
            symbol,
            entryPrice: parseFloat(entryPrice.toFixed(2)),
            quantity: overrides.quantity || Utils.randomInt(10, 500),
            entryTime: entryTime.toISOString(),
            exitPrice: exitPrice ? parseFloat(exitPrice.toFixed(2)) : null,
            exitTime: exitTime ? exitTime.toISOString() : null,
            strategy: overrides.strategy || Utils.randomPick(this.config.strategies),
            side: overrides.side || Utils.randomPick(this.config.sides),
            status,
            // Calculated fields
            get realizedPnL() {
                if (this.status !== 'closed' || !this.exitPrice) return 0;
                return (this.exitPrice - this.entryPrice) * this.quantity * 
                       (this.side === 'BUY' ? 1 : -1);
            },
            get unrealizedPnL() {
                if (this.status !== 'open') return 0;
                // Simulate current price movement
                const currentPrice = this.entryPrice * (1 + Utils.random(-0.02, 0.02));
                return (currentPrice - this.entryPrice) * this.quantity * 
                       (this.side === 'BUY' ? 1 : -1);
            }
        };
    }

    /**
     * Generate multiple trades
     */
    generateTrades(count = 50, options = {}) {
        const trades = [];
        const openCount = options.openCount || Math.floor(count * 0.3);
        
        // Generate open trades
        for (let i = 0; i < openCount; i++) {
            trades.push(this.generateTrade({ status: 'open' }));
        }
        
        // Generate closed trades
        for (let i = openCount; i < count; i++) {
            trades.push(this.generateTrade({ status: 'closed' }));
        }
        
        this.trades = trades;
        this.emit('tradesGenerated', trades);
        return trades;
    }

    /**
     * Get trading data summary
     */
    getTradingDataSummary() {
        const openTrades = this.trades.filter(t => t.status === 'open');
        const closedTrades = this.trades.filter(t => t.status === 'closed');
        
        const totalOpenValue = openTrades.reduce((sum, t) => sum + (t.entryPrice * t.quantity), 0);
        const totalUnrealized = openTrades.reduce((sum, t) => sum + t.unrealizedPnL, 0);
        
        return {
            openTrades: openTrades.map(t => ({
                ...t,
                unrealizedPnL: parseFloat(t.unrealizedPnL.toFixed(2))
            })),
            closedTrades: closedTrades.map(t => ({
                ...t,
                realizedPnL: parseFloat(t.realizedPnL.toFixed(2))
            })),
            totalOpen: openTrades.length,
            totalClosed: closedTrades.length,
            summary: {
                totalOpenValue: parseFloat(totalOpenValue.toFixed(2)),
                totalUnrealizedPnL: parseFloat(totalUnrealized.toFixed(2)),
                avgPositionSize: Math.round(
                    openTrades.reduce((sum, t) => sum + t.quantity, 0) / openTrades.length || 0
                )
            }
        };
    }

    // ============== P&L CURVE SIMULATION ==============

    /**
     * Generate P&L curve with different market conditions
     * @param {string} scenario - 'bull', 'bear', 'sideways', 'volatile'
     * @param {number} days - Number of days to simulate
     */
    generatePNLCurve(scenario = 'bull', days = 90) {
        const curve = [];
        let currentPnL = 0;
        let winRate, volatility;

        switch (scenario) {
            case 'bull':
                winRate = 0.7;
                volatility = 1000;
                break;
            case 'bear':
                winRate = 0.4;
                volatility = 1500;
                break;
            case 'sideways':
                winRate = 0.52;
                volatility = 500;
                break;
            case 'volatile':
                winRate = 0.5;
                volatility = 2500;
                break;
            default:
                winRate = 0.6;
                volatility = 1000;
        }

        const startDate = new Date();
        startDate.setDate(startDate.getDate() - days);

        for (let i = 0; i < days; i++) {
            const date = new Date(startDate);
            date.setDate(date.getDate() + i);
            
            // Generate daily P&L based on scenario
            const trades = Utils.randomInt(0, 5);
            let dailyPnL = 0;
            
            for (let j = 0; j < trades; j++) {
                const isWin = Math.random() < winRate;
                const pnl = isWin 
                    ? Utils.random(0, volatility) 
                    : Utils.random(-volatility, 0);
                dailyPnL += pnl;
            }

            currentPnL += dailyPnL;
            
            curve.push({
                date: date.toISOString().split('T')[0],
                dailyPnL: parseFloat(dailyPnL.toFixed(2)),
                cumulativePnL: parseFloat(currentPnL.toFixed(2)),
                tradeCount: trades
            });
        }

        this.emit('pnlCurveGenerated', { scenario, curve });
        return curve;
    }

    /**
     * Generate P&L metrics for different periods
     */
    generatePNLMetrics() {
        const scenarios = ['daily', 'weekly', 'monthly', 'yearly', 'all'];
        const metrics = {};

        scenarios.forEach(scenario => {
            const days = scenario === 'daily' ? 1 : 
                        scenario === 'weekly' ? 7 : 
                        scenario === 'monthly' ? 30 : 
                        scenario === 'yearly' ? 365 : 500;
            
            const curve = this.generatePNLCurve('bull', days);
            const finalPnL = curve[curve.length - 1]?.cumulativePnL || 0;
            const winningDays = curve.filter(d => d.dailyPnL > 0).length;
            
            metrics[scenario] = {
                realized: parseFloat(finalPnL.toFixed(2)),
                unrealized: parseFloat((finalPnL * 0.1).toFixed(2)),
                total: parseFloat((finalPnL * 1.1).toFixed(2)),
                percentage: parseFloat(((finalPnL / 100000) * 100).toFixed(2)),
                tradeCount: curve.reduce((sum, d) => sum + d.tradeCount, 0),
                winningTrades: Math.floor(winningDays * 1.5),
                losingTrades: Math.floor((days - winningDays) * 1.5),
                winRate: parseFloat(((winningDays / days) * 100).toFixed(1)),
                currency: this.config.currency,
                period: scenario,
                history: curve
            };
        });

        return metrics;
    }

    /**
     * Get real-time P&L snapshot
     */
    getRealTimePNL() {
        const daily = this.generatePNLCurve('bull', 1);
        const weekly = this.generatePNLCurve('bull', 7);
        const monthly = this.generatePNLCurve('bull', 30);
        
        return {
            daily: daily[0]?.cumulativePnL || 0,
            weekly: weekly[weekly.length - 1]?.cumulativePnL || 0,
            monthly: monthly[monthly.length - 1]?.cumulativePnL || 0,
            allTime: 137000 + Utils.random(-5000, 5000),
            todayTrades: Utils.randomInt(0, 10),
            openPositions: this.trades.filter(t => t.status === 'open').length,
            currency: this.config.currency,
            lastUpdated: new Date().toISOString()
        };
    }

    // ============== AGENT STATUS GENERATION ==============

    /**
     * Generate agent status scenario
     * @param {string} scenario - 'normal', 'busy', 'recovery', 'idle'
     */
    generateAgentStatus(scenario = 'normal') {
        const configs = {
            normal: { running: 2, completed: 5, failed: 1, pending: 2 },
            busy: { running: 8, completed: 3, failed: 2, pending: 5 },
            recovery: { running: 1, completed: 2, failed: 8, pending: 1 },
            idle: { running: 0, completed: 10, failed: 0, pending: 0 }
        };

        const config = configs[scenario] || configs.normal;
        const agents = [];
        let agentId = 1;

        // Generate running agents
        for (let i = 0; i < config.running; i++) {
            const startTime = new Date(Date.now() - Utils.randomInt(1000, 3600000));
            agents.push({
                id: `agent-${agentId++}`,
                name: Utils.randomPick(this.config.agentNames),
                task: Utils.randomPick(this.config.agentTasks),
                status: 'running',
                emoji: this.getAgentEmoji('running'),
                startTime: startTime.toISOString(),
                progress: Utils.randomInt(10, 90)
            });
        }

        // Generate completed agents
        for (let i = 0; i < config.completed; i++) {
            const endTime = new Date(Date.now() - Utils.randomInt(3600000, 86400000));
            const startTime = new Date(endTime.getTime() - Utils.randomInt(600000, 7200000));
            agents.push({
                id: `agent-${agentId++}`,
                name: Utils.randomPick(this.config.agentNames),
                task: Utils.randomPick(this.config.agentTasks),
                status: 'completed',
                emoji: this.getAgentEmoji('completed'),
                startTime: startTime.toISOString(),
                endTime: endTime.toISOString(),
                progress: 100
            });
        }

        // Generate failed agents
        for (let i = 0; i < config.failed; i++) {
            const endTime = new Date(Date.now() - Utils.randomInt(1800000, 43200000));
            const startTime = new Date(endTime.getTime() - Utils.randomInt(300000, 3600000));
            agents.push({
                id: `agent-${agentId++}`,
                name: Utils.randomPick(this.config.agentNames),
                task: Utils.randomPick(this.config.agentTasks),
                status: 'failed',
                emoji: this.getAgentEmoji('failed'),
                startTime: startTime.toISOString(),
                endTime: endTime.toISOString(),
                progress: Utils.randomInt(20, 80),
                error: 'Task exceeded timeout limit'
            });
        }

        // Generate pending agents
        for (let i = 0; i < config.pending; i++) {
            agents.push({
                id: `agent-${agentId++}`,
                name: Utils.randomPick(this.config.agentNames),
                task: Utils.randomPick(this.config.agentTasks),
                status: 'pending',
                emoji: this.getAgentEmoji('pending'),
                progress: 0
            });
        }

        this.agents = agents;
        this.emit('agentsGenerated', agents);
        return this.getAgentSummary();
    }

    /**
     * Get emoji for agent status
     */
    getAgentEmoji(status) {
        const emojis = {
            running: '⚡',
            completed: '✅',
            failed: '❌',
            pending: '⏳'
        };
        return emojis[status] || '🤖';
    }

    /**
     * Get agent status summary
     */
    getAgentSummary() {
        return {
            agents: this.agents,
            running: this.agents.filter(a => a.status === 'running').length,
            completed: this.agents.filter(a => a.status === 'completed').length,
            failed: this.agents.filter(a => a.status === 'failed').length,
            pending: this.agents.filter(a => a.status === 'pending').length,
            total: this.agents.length
        };
    }

    // ============== SECURITY ISSUES GENERATION ==============

    /**
     * Generate security issues
     */
    generateSecurityIssues(count = 22) {
        const issues = [];
        const issueTypes = [
            { issue: 'Hardcoded Telegram Chat ID', file: 'execute_approved_trades.py', severity: 'CRITICAL' },
            { issue: 'SQL Injection Risk', file: 'repository.py', severity: 'CRITICAL' },
            { issue: 'Unbounded Memory Growth', file: 'messaging.py', severity: 'CRITICAL' },
            { issue: 'No Rate Limiting', file: 'execute_approved_trades.py', severity: 'HIGH' },
            { issue: 'Mock Prices in Production', file: 'execute_approved_trades.py', severity: 'HIGH' },
            { issue: 'Missing Input Validation', file: 'execute_approved_trades.py', severity: 'HIGH' },
            { issue: 'No Authentication', file: 'execute_approved_trades.py', severity: 'HIGH' },
            { issue: 'Race Condition in Lock Creation', file: 'messaging.py', severity: 'HIGH' },
            { issue: 'Inefficient Cache Eviction', file: 'groww_connector.py', severity: 'HIGH' },
            { issue: 'No Response Size Limits', file: 'zai_client.py', severity: 'HIGH' },
            { issue: 'Weak Password Policy', file: 'auth.py', severity: 'MEDIUM' },
            { issue: 'Missing CORS Headers', file: 'api.py', severity: 'MEDIUM' },
            { issue: 'Verbose Error Messages', file: 'error_handler.py', severity: 'MEDIUM' },
            { issue: 'Unvalidated Redirects', file: 'auth.py', severity: 'MEDIUM' },
            { issue: 'Session Timeout Too Long', file: 'session.py', severity: 'LOW' },
            { issue: 'Missing Security Headers', file: 'middleware.py', severity: 'LOW' }
        ];

        // Calculate distribution
        const criticalCount = Math.floor(count * 0.15);
        const highCount = Math.floor(count * 0.35);
        const mediumCount = Math.floor(count * 0.35);
        const lowCount = count - criticalCount - highCount - mediumCount;

        const severityCounts = {
            'CRITICAL': criticalCount,
            'HIGH': highCount,
            'MEDIUM': mediumCount,
            'LOW': lowCount
        };

        let issueId = 1;
        Object.entries(severityCounts).forEach(([severity, numIssues]) => {
            const severityIssues = issueTypes.filter(i => i.severity === severity);
            
            for (let i = 0; i < numIssues; i++) {
                const template = severityIssues[i % severityIssues.length];
                
                // Determine status based on issue number
                let status;
                if (issueId <= Math.floor(count * 0.3)) {
                    status = 'Fixed';
                } else if (issueId <= Math.floor(count * 0.5)) {
                    status = 'In Progress';
                } else {
                    status = 'Pending';
                }

                const agent = status === 'Fixed' || status === 'In Progress' 
                    ? 'Security Fixer #' + Utils.randomInt(1, 3)
                    : 'Unassigned';

                issues.push({
                    id: `SEC-${String(issueId).padStart(3, '0')}`,
                    severity: template.severity,
                    issue: template.issue + (i > 0 ? ` (${i + 1})` : ''),
                    file: template.file,
                    status,
                    agent,
                    discoveredAt: Utils.randomDate(30).toISOString()
                });
                
                issueId++;
            }
        });

        this.securityIssues = issues;
        this.emit('securityIssuesGenerated', issues);
        return this.getSecuritySummary();
    }

    /**
     * Get security status summary
     */
    getSecuritySummary() {
        return {
            issues: this.securityIssues,
            total: this.securityIssues.length,
            critical: this.securityIssues.filter(i => i.severity === 'CRITICAL').length,
            high: this.securityIssues.filter(i => i.severity === 'HIGH').length,
            medium: this.securityIssues.filter(i => i.severity === 'MEDIUM').length,
            low: this.securityIssues.filter(i => i.severity === 'LOW').length,
            fixed: this.securityIssues.filter(i => i.status === 'Fixed').length,
            inProgress: this.securityIssues.filter(i => i.status === 'In Progress').length,
            pending: this.securityIssues.filter(i => i.status === 'Pending').length,
            lastScan: new Date().toISOString(),
            scanStatus: 'completed'
        };
    }

    // ============== CRON JOBS GENERATION ==============

    /**
     * Generate cron job status
     */
    generateCronJobs() {
        const jobs = [
            {
                name: 'market-daily',
                schedule: '9:00 AM',
                status: 'Success',
                enabled: true,
                description: 'Daily market data refresh'
            },
            {
                name: 'execute-approved-trades',
                schedule: 'Every 5 min (9-16)',
                status: 'Success',
                enabled: true,
                description: 'Execute approved trading orders'
            },
            {
                name: 'paper-trading-auto-approve',
                schedule: 'Hourly (10-15)',
                status: Math.random() > 0.7 ? 'Timeout' : 'Success',
                enabled: true,
                description: 'Auto-approve paper trades'
            },
            {
                name: 'daily-backtest',
                schedule: '4:00 PM',
                status: Math.random() > 0.5 ? 'Timeout' : 'Success',
                enabled: true,
                description: 'Daily strategy backtest'
            },
            {
                name: 'risk-calculation',
                schedule: 'Every 15 min',
                status: 'Success',
                enabled: true,
                description: 'Real-time risk calculation'
            },
            {
                name: 'cleanup-old-data',
                schedule: '2:00 AM',
                status: 'Success',
                enabled: true,
                description: 'Clean up old session data'
            },
            {
                name: 'generate-reports',
                schedule: '6:00 PM',
                status: 'Success',
                enabled: true,
                description: 'Generate daily trading reports'
            }
        ];

        this.cronJobs = jobs.map(job => {
            const now = new Date();
            const lastRun = new Date(now.getTime() - Utils.randomInt(300000, 14400000));
            const nextRun = new Date(lastRun.getTime() + Utils.randomInt(3600000, 86400000));
            
            return {
                ...job,
                lastRun: lastRun.toISOString(),
                lastRunDisplay: Utils.timeAgo(lastRun),
                nextRun: nextRun.toISOString(),
                nextRunDisplay: this.formatNextRun(nextRun),
                executionTime: job.status === 'Timeout' ? 300 : Utils.random(5, 60)
            };
        });

        this.emit('cronJobsGenerated', this.cronJobs);
        return this.cronJobs;
    }

    /**
     * Format next run time
     */
    formatNextRun(date) {
        const now = new Date();
        const diff = date - now;
        const hours = Math.floor(diff / (1000 * 60 * 60));
        
        if (hours < 24) {
            return `Today ${date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}`;
        } else if (hours < 48) {
            return `Tomorrow ${date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}`;
        }
        return date.toLocaleDateString('en-US', { weekday: 'short', hour: '2-digit', minute: '2-digit' });
    }

    // ============== SYSTEM STATUS ==============

    /**
     * Generate system status
     */
    generateSystemStatus() {
        const statuses = ['operational', 'degraded', 'critical'];
        const status = Math.random() > 0.8 ? 
                      (Math.random() > 0.5 ? 'degraded' : 'critical') : 
                      'operational';

        return {
            status,
            gateway: {
                online: status !== 'critical',
                url: 'localhost:8000',
                lastCheck: new Date().toISOString()
            },
            database: {
                connected: true,
                latency: Utils.randomInt(5, 50)
            },
            timestamp: new Date().toISOString(),
            version: '1.0.0'
        };
    }

    // ============== COMPLETE DATASET ==============

    /**
     * Generate complete mock dataset for dashboard
     */
    generateCompleteDataset() {
        this.generateTrades(50);
        const pnlMetrics = this.generatePNLMetrics();
        this.generateAgentStatus('normal');
        this.generateSecurityIssues();
        this.generateCronJobs();
        const systemStatus = this.generateSystemStatus();

        return {
            trading: this.getTradingDataSummary(),
            pnl: pnlMetrics,
            agents: this.getAgentSummary(),
            security: this.getSecuritySummary(),
            cronJobs: this.cronJobs,
            system: systemStatus
        };
    }

    /**
     * Simulate real-time updates
     */
    startSimulation(intervalMs = 5000) {
        console.log(`Starting mock data simulation (interval: ${intervalMs}ms)`);
        
        const simulate = () => {
            // Randomly update P&L
            if (Math.random() > 0.7) {
                const pnlUpdate = this.getRealTimePNL();
                this.emit('pnlUpdate', pnlUpdate);
            }

            // Randomly update agent progress
            if (Math.random() > 0.8) {
                const runningAgents = this.agents.filter(a => a.status === 'running');
                runningAgents.forEach(agent => {
                    agent.progress = Math.min(100, agent.progress + Utils.randomInt(1, 5));
                    if (agent.progress >= 100) {
                        agent.status = 'completed';
                        agent.endTime = new Date().toISOString();
                    }
                });
                this.emit('agentUpdate', this.getAgentSummary());
            }

            // Randomly complete a pending agent
            if (Math.random() > 0.9) {
                const pendingAgents = this.agents.filter(a => a.status === 'pending');
                if (pendingAgents.length > 0) {
                    const agent = Utils.randomPick(pendingAgents);
                    agent.status = 'running';
                    agent.startTime = new Date().toISOString();
                    this.emit('agentUpdate', this.getAgentSummary());
                }
            }
        };

        return setInterval(simulate, intervalMs);
    }
}

// ============== EXPORT ==============

// Export for ES modules and CommonJS
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        MockDataGenerator,
        Utils,
        MOCK_CONFIG
    };
}

// Browser global
if (typeof window !== 'undefined') {
    window.MockDataGenerator = MockDataGenerator;
    window.Utils = Utils;
    window.MOCK_CONFIG = MOCK_CONFIG;
    
    // Create default instance
    window.mockGenerator = new MockDataGenerator();
}

// ============== CLI TEST ==============

if (require.main === module) {
    console.log('🎲 Mission Control Mock Generator Test\n');
    
    const generator = new MockDataGenerator();
    
    // Generate trades
    console.log('📊 Generating trades...');
    const trades = generator.generateTrades(50);
    console.log(`✓ Generated ${trades.length} trades`);
    
    // Get trading summary
    const tradingSummary = generator.getTradingDataSummary();
    console.log(`  - Open: ${tradingSummary.totalOpen}, Closed: ${tradingSummary.totalClosed}`);
    console.log(`  - Open Value: ₹${tradingSummary.summary.totalOpenValue.toLocaleString()}`);
    
    // Generate P&L
    console.log('\n📈 Generating P&L curves...');
    const pnlMetrics = generator.generatePNLMetrics();
    Object.entries(pnlMetrics).forEach(([period, metrics]) => {
        console.log(`  - ${period}: ₹${metrics.total.toLocaleString()} (${metrics.winRate}% win rate)`);
    });
    
    // Generate agents
    console.log('\n🤖 Generating agent statuses...');
    const agentSummary = generator.generateAgentStatus('normal');
    console.log(`  - Running: ${agentSummary.running}, Completed: ${agentSummary.completed}`);
    console.log(`  - Failed: ${agentSummary.failed}, Pending: ${agentSummary.pending}`);
    
    // Generate security issues
    console.log('\n🔒 Generating security issues...');
    const securitySummary = generator.generateSecurityIssues();
    console.log(`  - Total: ${securitySummary.total}`);
    console.log(`  - Critical: ${securitySummary.critical}, High: ${securitySummary.high}`);
    console.log(`  - Fixed: ${securitySummary.fixed}, In Progress: ${securitySummary.inProgress}`);
    
    // Generate cron jobs
    console.log('\n⏰ Generating cron jobs...');
    const cronJobs = generator.generateCronJobs();
    console.log(`  - Total jobs: ${cronJobs.length}`);
    
    // System status
    console.log('\n🖥️  System status:', generator.generateSystemStatus().status);
    
    console.log('\n✅ Mock generator test completed successfully!');
}
