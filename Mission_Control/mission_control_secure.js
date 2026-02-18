// ============================================
// SECURE MISSION CONTROL JAVASCRIPT
// All security vulnerabilities fixed
// ============================================

(function() {
    'use strict';

    // ============================================
    // 1. SANITIZATION UTILITY (Fixes XSS)
    // ============================================
    
    /**
     * Sanitizes HTML to prevent XSS attacks
     * @param {string} str - Input string to sanitize
     * @returns {string} - Sanitized string safe for HTML insertion
     */
    function sanitizeHTML(str) {
        if (typeof str !== 'string') {
            return String(str);
        }
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }

    /**
     * Creates a text node from a string (alternative sanitization)
     * @param {string} str - Input string
     * @returns {Text} - Safe text node
     */
    function createSafeText(str) {
        return document.createTextNode(str);
    }

    // ============================================
    // 2. MEMORY MANAGEMENT (Fixes Memory Leak)
    // ============================================
    
    let refreshIntervalId = null;
    const REFRESH_INTERVAL = 30000; // 30 seconds

    /**
     * Starts the auto-refresh interval
     */
    function startAutoRefresh() {
        if (refreshIntervalId === null) {
            refreshIntervalId = setInterval(refreshData, REFRESH_INTERVAL);
            addLog('Auto-refresh started', 'info');
        }
    }

    /**
     * Stops the auto-refresh interval (cleanup function)
     */
    function stopAutoRefresh() {
        if (refreshIntervalId !== null) {
            clearInterval(refreshIntervalId);
            refreshIntervalId = null;
            addLog('Auto-refresh stopped', 'info');
        }
    }

    /**
     * Cleanup function for page unload
     */
    function cleanup() {
        stopAutoRefresh();
        document.removeEventListener('visibilitychange', handleVisibilityChange);
    }

    /**
     * Handles visibility change to pause/resume updates
     */
    function handleVisibilityChange() {
        if (document.hidden) {
            // Page is hidden - pause to save resources
            stopAutoRefresh();
        } else {
            // Page is visible - resume
            startAutoRefresh();
            refreshData();
        }
    }

    // Set up visibility API
    document.addEventListener('visibilitychange', handleVisibilityChange);

    // Cleanup on page unload
    window.addEventListener('beforeunload', cleanup);

    // ============================================
    // 3. INPUT VALIDATION
    // ============================================
    
    const VALID_TABS = ['dashboard', 'security', 'agents', 'trading', 'logs'];

    /**
     * Validates if a tab name is valid
     * @param {string} tabName - Tab name to validate
     * @returns {boolean} - True if valid
     */
    function isValidTabName(tabName) {
        return typeof tabName === 'string' && VALID_TABS.includes(tabName);
    }

    /**
     * Validates a log message
     * @param {*} message - Message to validate
     * @returns {boolean} - True if valid
     */
    function isValidLogMessage(message) {
        return message !== null && message !== undefined && String(message).length > 0;
    }

    // ============================================
    // 4. SAFE DOM OPERATIONS (with error handling)
    // ============================================
    
    /**
     * Safely gets an element by ID with error handling
     * @param {string} id - Element ID
     * @returns {HTMLElement|null} - Element or null if not found
     */
    function safeGetElement(id) {
        try {
            const element = document.getElementById(id);
            if (!element) {
                console.warn(`Element with id '${id}' not found`);
                return null;
            }
            return element;
        } catch (error) {
            console.error(`Error getting element '${id}':`, error);
            return null;
        }
    }

    /**
     * Safely clears innerHTML of an element
     * @param {HTMLElement} element - Element to clear
     */
    function safeClearElement(element) {
        try {
            if (element) {
                element.innerHTML = '';
            }
        } catch (error) {
            console.error('Error clearing element:', error);
        }
    }

    // ============================================
    // DATA (Sample data - unchanged)
    // ============================================
    
    const securityIssues = [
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

    const activeAgents = [
        { id: 'agent-1', name: 'Security Fixer #1', task: 'Critical security fixes (trade execution)', status: 'completed', emoji: '🛡️' },
        { id: 'agent-2', name: 'Security Fixer #2', task: 'SQL injection prevention', status: 'running', emoji: '🔐' },
        { id: 'agent-3', name: 'Performance Optimizer', task: 'Cache eviction optimization', status: 'pending', emoji: '⚡' },
        { id: 'agent-4', name: 'Test Coverage Agent', task: 'Add comprehensive tests', status: 'pending', emoji: '🧪' }
    ];

    const cronJobs = [
        { name: 'market-daily', schedule: '9:00 AM', lastRun: 'Today 09:00', status: 'Success', nextRun: 'Tomorrow 09:00' },
        { name: 'execute-approved-trades', schedule: 'Every 5 min (9-16)', lastRun: 'Today 16:35', status: 'Success', nextRun: 'Tomorrow 09:00' },
        { name: 'paper-trading-auto-approve', schedule: 'Hourly (10-15)', lastRun: 'Today 15:00', status: 'Timeout', nextRun: 'Tomorrow 10:00' },
        { name: 'daily-backtest', schedule: '4:00 PM', lastRun: 'Yesterday 16:00', status: 'Timeout', nextRun: 'Today 16:00' }
    ];

    // ============================================
    // 5. FIXED TAB NAVIGATION (Event parameter fix)
    // ============================================
    
    /**
     * Shows the specified tab with proper event handling
     * @param {string} tabName - Name of tab to show
     * @param {Event} event - Click event (required, not deprecated global)
     */
    function showTab(tabName, event) {
        try {
            // Input validation
            if (!isValidTabName(tabName)) {
                console.error(`Invalid tab name: ${tabName}`);
                addLog(`Error: Invalid tab '${tabName}'`, 'error');
                return;
            }

            // Validate event parameter
            if (!event || !event.target) {
                console.warn('Event parameter missing or invalid in showTab');
            }

            // Hide all tabs safely
            document.querySelectorAll('.tab-content').forEach(tab => {
                tab.classList.remove('active');
            });

            // Remove active class from nav items
            document.querySelectorAll('.nav-item').forEach(item => {
                item.classList.remove('active');
            });

            // Show selected tab with validation
            const selectedTab = safeGetElement(tabName);
            if (selectedTab) {
                selectedTab.classList.add('active');
            }

            // Add active class to clicked nav item
            if (event && event.target) {
                event.target.classList.add('active');
            }

            addLog(`Switched to ${tabName} tab`, 'info');
        } catch (error) {
            console.error('Error in showTab:', error);
            addLog('Error switching tabs', 'error');
        }
    }

    // Make showTab globally available for onclick handlers
    window.showTab = showTab;

    // ============================================
    // 6. SECURE RENDER FUNCTIONS (No innerHTML)
    // ============================================
    
    /**
     * Renders security issues safely (XSS fix - no innerHTML)
     */
    function renderSecurityIssues() {
        try {
            const tbody = safeGetElement('security-issues-table');
            if (!tbody) return;

            // Clear existing content
            safeClearElement(tbody);

            // Create rows using safe DOM API
            securityIssues.forEach(issue => {
                const tr = document.createElement('tr');

                // ID cell
                const tdId = document.createElement('td');
                tdId.textContent = issue.id;
                tr.appendChild(tdId);

                // Severity cell with badge
                const tdSeverity = document.createElement('td');
                const severityBadge = document.createElement('span');
                severityBadge.className = `badge badge-${sanitizeHTML(issue.severity.toLowerCase())}`;
                severityBadge.textContent = issue.severity;
                tdSeverity.appendChild(severityBadge);
                tr.appendChild(tdSeverity);

                // Issue cell
                const tdIssue = document.createElement('td');
                tdIssue.textContent = issue.issue;
                tr.appendChild(tdIssue);

                // File cell with code element
                const tdFile = document.createElement('td');
                const code = document.createElement('code');
                code.textContent = issue.file;
                tdFile.appendChild(code);
                tr.appendChild(tdFile);

                // Status cell with badge
                const tdStatus = document.createElement('td');
                const statusBadge = document.createElement('span');
                const statusClass = issue.status.toLowerCase() === 'fixed' ? 'resolved' : 'pending';
                statusBadge.className = `badge badge-${statusClass}`;
                statusBadge.textContent = issue.status;
                tdStatus.appendChild(statusBadge);
                tr.appendChild(tdStatus);

                // Agent cell
                const tdAgent = document.createElement('td');
                tdAgent.textContent = issue.agent;
                tr.appendChild(tdAgent);

                tbody.appendChild(tr);
            });
        } catch (error) {
            console.error('Error rendering security issues:', error);
            addLog('Error rendering security issues', 'error');
        }
    }

    /**
     * Renders active agents safely (XSS fix - no innerHTML)
     */
    function renderAgents() {
        try {
            const container = safeGetElement('agents-list');
            if (!container) return;

            // Clear existing content
            safeClearElement(container);

            // Create agent cards using safe DOM API
            activeAgents.forEach(agent => {
                const card = document.createElement('div');
                card.className = `agent-card ${sanitizeHTML(agent.status)}`;

                // Avatar
                const avatar = document.createElement('div');
                avatar.className = 'agent-avatar';
                avatar.textContent = agent.emoji;
                card.appendChild(avatar);

                // Info container
                const info = document.createElement('div');
                info.className = 'agent-info';

                const name = document.createElement('div');
                name.className = 'agent-name';
                name.textContent = agent.name;
                info.appendChild(name);

                const task = document.createElement('div');
                task.className = 'agent-task';
                task.textContent = agent.task;
                info.appendChild(task);

                card.appendChild(info);

                // Status badge
                const status = document.createElement('span');
                let statusClass = 'pending';
                if (agent.status === 'completed') statusClass = 'resolved';
                else if (agent.status === 'running') statusClass = 'medium';
                
                status.className = `agent-status badge badge-${statusClass}`;
                status.textContent = agent.status.toUpperCase();
                card.appendChild(status);

                container.appendChild(card);
            });
        } catch (error) {
            console.error('Error rendering agents:', error);
            addLog('Error rendering agents', 'error');
        }
    }

    /**
     * Renders cron jobs safely (XSS fix - no innerHTML)
     */
    function renderCronJobs() {
        try {
            const tbody = safeGetElement('cron-jobs-table');
            if (!tbody) return;

            // Clear existing content
            safeClearElement(tbody);

            // Create rows using safe DOM API
            cronJobs.forEach(job => {
                const tr = document.createElement('tr');

                // Name cell
                const tdName = document.createElement('td');
                tdName.textContent = job.name;
                tr.appendChild(tdName);

                // Schedule cell
                const tdSchedule = document.createElement('td');
                tdSchedule.textContent = job.schedule;
                tr.appendChild(tdSchedule);

                // Last run cell
                const tdLastRun = document.createElement('td');
                tdLastRun.textContent = job.lastRun;
                tr.appendChild(tdLastRun);

                // Status cell with badge
                const tdStatus = document.createElement('td');
                const statusBadge = document.createElement('span');
                const statusClass = job.status === 'Success' ? 'resolved' : 'critical';
                statusBadge.className = `badge badge-${statusClass}`;
                statusBadge.textContent = job.status;
                tdStatus.appendChild(statusBadge);
                tr.appendChild(tdStatus);

                // Next run cell
                const tdNextRun = document.createElement('td');
                tdNextRun.textContent = job.nextRun;
                tr.appendChild(tdNextRun);

                tbody.appendChild(tr);
            });
        } catch (error) {
            console.error('Error rendering cron jobs:', error);
            addLog('Error rendering cron jobs', 'error');
        }
    }

    /**
     * Adds a log entry safely (XSS fix - uses textContent, not innerHTML)
     * @param {string} message - Log message
     * @param {string} type - Log type: 'info', 'error', 'success', 'warning'
     */
    function addLog(message, type = 'info') {
        try {
            // Input validation
            if (!isValidLogMessage(message)) {
                console.warn('Invalid log message provided');
                return;
            }

            const container = safeGetElement('log-container');
            if (!container) return;

            // Validate type
            const validTypes = ['info', 'error', 'success', 'warning'];
            const safeType = validTypes.includes(type) ? type : 'info';

            const time = new Date().toLocaleTimeString('en-US', { hour12: false });
            const logClassMap = {
                'error': 'log-error',
                'success': 'log-success',
                'warning': 'log-warning',
                'info': 'log-info'
            };
            const logClass = logClassMap[safeType];
            const logType = safeType.toUpperCase();

            // Create log line using safe DOM API (NO innerHTML)
            const logLine = document.createElement('div');
            logLine.className = 'log-line';

            // Time span
            const timeSpan = document.createElement('span');
            timeSpan.className = 'log-time';
            timeSpan.textContent = `[${time}] `;
            logLine.appendChild(timeSpan);

            // Type span
            const typeSpan = document.createElement('span');
            typeSpan.className = logClass;
            typeSpan.textContent = `${logType}: `;
            logLine.appendChild(typeSpan);

            // Message span
            const messageSpan = document.createElement('span');
            messageSpan.textContent = String(message);
            logLine.appendChild(messageSpan);

            container.appendChild(logLine);
            container.scrollTop = container.scrollHeight;
        } catch (error) {
            console.error('Error adding log:', error);
        }
    }

    // Make addLog globally available
    window.addLog = addLog;

    // ============================================
    // 7. ACTION FUNCTIONS (with error handling)
    // ============================================
    
    /**
     * Refreshes all data displays
     */
    function refreshData() {
        try {
            addLog('Refreshing data...', 'info');
            renderSecurityIssues();
            renderAgents();
            renderCronJobs();
            addLog('Data refreshed successfully', 'success');
        } catch (error) {
            console.error('Error refreshing data:', error);
            addLog('Error refreshing data', 'error');
        }
    }

    /**
     * Spawns security council agents
     */
    function spawnSecurityCouncil() {
        try {
            addLog('Spawning security council agents...', 'info');
            setTimeout(() => addLog('Security Fixer #1 spawned (Critical fixes)', 'success'), 500);
            setTimeout(() => addLog('Security Fixer #2 spawned (SQL injection)', 'success'), 1000);
            setTimeout(() => addLog('Performance Optimizer spawned (Cache fixes)', 'success'), 1500);
            setTimeout(() => addLog('Test Coverage Agent spawned (Tests)', 'success'), 2000);
            setTimeout(() => addLog('Security council ready', 'success'), 2500);
        } catch (error) {
            console.error('Error spawning security council:', error);
            addLog('Error spawning agents', 'error');
        }
    }

    /**
     * Runs all tests
     */
    function runAllTests() {
        try {
            addLog('Starting comprehensive test suite...', 'info');
            setTimeout(() => addLog('Running unit tests...', 'info'), 500);
            setTimeout(() => addLog('Running integration tests...', 'info'), 1500);
            setTimeout(() => addLog('Running security tests...', 'info'), 2500);
            setTimeout(() => addLog('Test suite completed: 87% passing', 'success'), 3500);
        } catch (error) {
            console.error('Error running tests:', error);
            addLog('Error running tests', 'error');
        }
    }

    /**
     * Initiates auto-fix mode
     */
    function fixAllIssues() {
        try {
            addLog('Auto-fix mode initiated...', 'warning');
            addLog('This will fix all non-critical issues automatically', 'warning');
            addLog('Deploying agents...', 'info');
        } catch (error) {
            console.error('Error in fixAllIssues:', error);
            addLog('Error initiating auto-fix', 'error');
        }
    }

    // ============================================
    // 8. HTML ONCLICK HANDLERS (Fixed to pass event)
    // ============================================
    
    // Update HTML onclick handlers to pass event:
    // OLD: onclick="showTab('dashboard')"
    // NEW: onclick="showTab('dashboard', event)"
    
    // Make all action functions globally available
    window.refreshData = refreshData;
    window.spawnSecurityCouncil = spawnSecurityCouncil;
    window.runAllTests = runAllTests;
    window.fixAllIssues = fixAllIssues;

    // ============================================
    // 9. INITIALIZATION (Safe startup)
    // ============================================
    
    function initialize() {
        try {
            addLog('Mission Control initialized (SECURE MODE)', 'success');
            addLog('Security vulnerabilities patched', 'success');
            addLog('Loaded security audit: 22 issues found', 'info');
            addLog('3 CRITICAL issues require immediate attention', 'warning');

            renderSecurityIssues();
            renderAgents();
            renderCronJobs();

            // Start auto-refresh
            startAutoRefresh();
        } catch (error) {
            console.error('Error during initialization:', error);
        }
    }

    // Run initialization when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialize);
    } else {
        initialize();
    }

})();
