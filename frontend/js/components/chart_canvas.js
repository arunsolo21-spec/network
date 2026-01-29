/**
 * JARVIS // CHARTING ENGINE
 * Pure visualization component. 
 * Manages canvas drawing, data buffering, and responsive scaling.
 * Decoupled from AppState and ConnectionManager.
 */
window.ChartEngine = (function() {
    
    // Configuration defaults
    const CONFIG = {
        MAX_POINTS: 60,
        yMin: 0,
        yMax: 100,
        lineWidth: 2,
        gridColor: 'rgba(255, 255, 255, 0.05)',
        textColor: '#4a5568'
    };

    /**
     * Resizes a chart canvas to match its container's CSS dimensions.
     * Prevents pixelation on High-DPI displays.
     */
    function resize(chartObj) {
        if (!chartObj || !chartObj.canvas) return;

        const canvas = chartObj.canvas;
        const ctx = chartObj.ctx;
        const dpr = window.devicePixelRatio || 1;
        const rect = canvas.getBoundingClientRect();

        // Only resize if dimensions have actually changed
        if (canvas.width !== rect.width * dpr || canvas.height !== rect.height * dpr) {
            canvas.width = rect.width * dpr;
            canvas.height = rect.height * dpr;
            ctx.scale(dpr, dpr);
            
            // Update internal dimensions for drawing calculations
            chartObj.width = rect.width;
            chartObj.height = rect.height;
        }
    }

    /**
     * Primary drawing function. 
     * Renders a line chart with a gradient fill.
     * * @param {Object} chartObj - Internal chart object (canvas, ctx, dimensions)
     * @param {Array<number>} data - Array of numerical values (0-100)
     * @param {string} color - CSS color string (e.g., 'rgb(10, 132, 255)')
     */
    function drawLine(chartObj, data, color) {
        if (!chartObj || !chartObj.ctx || !Array.isArray(data)) return;

        const { width, height, ctx } = chartObj;
        const len = data.length;

        // 1. Clear Canvas
        ctx.clearRect(0, 0, width, height);
        
        // 2. Draw Background Grid (Optional, subtle lines)
        drawGrid(ctx, width, height);

        if (len < 2) return;

        // 3. Calculate Scale
        const stepX = width / (CONFIG.MAX_POINTS - 1);
        
        ctx.beginPath();
        ctx.strokeStyle = color;
        ctx.lineWidth = CONFIG.lineWidth;
        ctx.lineJoin = 'round';

        // 4. Draw Path
        data.forEach((val, i) => {
            // Clamp value to safe range 0-100
            let safeVal = Math.max(CONFIG.yMin, Math.min(CONFIG.yMax, val || 0));
            
            // Map 0-100 to Height-0 (Canvas Y is inverted)
            const x = i * stepX;
            const y = height - ((safeVal / CONFIG.yMax) * height);

            if (i === 0) {
                ctx.moveTo(x, y);
            } else {
                ctx.lineTo(x, y);
            }
        });
        
        ctx.stroke();

        // 5. Draw Gradient Fill
        // Close the path down to the bottom corners
        ctx.lineTo((len - 1) * stepX, height);
        ctx.lineTo(0, height);
        ctx.closePath();

        const gradient = ctx.createLinearGradient(0, 0, 0, height);
        // Convert 'rgb(r,g,b)' to 'rgba(r,g,b, alpha)'
        const alphaColor = color.replace('rgb', 'rgba').replace(')', ', 0.2)');
        const fadeColor = color.replace('rgb', 'rgba').replace(')', ', 0)');
        
        gradient.addColorStop(0, alphaColor);
        gradient.addColorStop(1, fadeColor);
        
        ctx.fillStyle = gradient;
        ctx.fill();
    }

    function drawGrid(ctx, width, height) {
        ctx.save();
        ctx.strokeStyle = CONFIG.gridColor;
        ctx.lineWidth = 1;
        
        // Draw 3 horizontal lines (25%, 50%, 75%)
        for (let i = 1; i < 4; i++) {
            const y = Math.floor((height / 4) * i);
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(width, y);
            ctx.stroke();
        }
        ctx.restore();
    }

    /**
     * Initializes a chart object from a DOM ID.
     */
    function register(canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return null;

        return {
            id: canvasId,
            canvas: canvas,
            ctx: canvas.getContext('2d'),
            width: canvas.clientWidth,
            height: canvas.clientHeight,
            color: getComputedStyle(canvas).getPropertyValue('--chart-color') || '#0A84FF'
        };
    }

    return {
        register,
        resize,
        draw: drawLine
    };
})();