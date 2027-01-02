/**
 * Custom JavaScript for Nanometa Live dashboard.
 *
 * Handles toast dismissal and other UI interactions that are
 * better done client-side for immediate response.
 */

// Toast close button handler
document.addEventListener('click', function(event) {
    // Check if clicked element or its parent is a toast close button
    var target = event.target;
    var closeButton = target.closest('[data-dismiss="toast"]');

    if (closeButton) {
        // Find the parent toast notification
        var toast = closeButton.closest('.toast-notification');
        if (toast) {
            // Add fade-out class and remove after animation
            toast.style.opacity = '0';
            toast.style.transform = 'translateX(100%)';
            setTimeout(function() {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
            }, 300);
        }
    }
});

// Auto-dismiss toasts after animation completes (4s delay + 0.5s fade)
var toastObserver = new MutationObserver(function(mutations) {
    mutations.forEach(function(mutation) {
        mutation.addedNodes.forEach(function(node) {
            if (node.classList && node.classList.contains('toast-notification')) {
                setTimeout(function() {
                    if (node.parentNode) {
                        node.parentNode.removeChild(node);
                    }
                }, 5000);
            }
        });
    });
});

// Start observing toast container when it exists
function observeToasts() {
    var container = document.getElementById('toast-container');
    if (container) {
        toastObserver.observe(container, {childList: true});
    } else {
        setTimeout(observeToasts, 500);
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', observeToasts);
} else {
    observeToasts();
}

// Keyboard accessibility for toast close
document.addEventListener('keydown', function(event) {
    if (event.key === 'Escape') {
        // Close all visible toasts on Escape
        var toasts = document.querySelectorAll('.toast-notification');
        toasts.forEach(function(toast) {
            toast.style.opacity = '0';
            toast.style.transform = 'translateX(100%)';
            setTimeout(function() {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
            }, 300);
        });
    }
});

/**
 * Sankey label repositioning.
 *
 * Plotly does not support per-node label alignment (plotly.js#7445).
 * This observer watches for Sankey SVG renders and places:
 *   - Leftmost column labels to the RIGHT of nodes
 *   - All other column labels to the LEFT of nodes
 */
(function() {
    function repositionSankeyLabels(container) {
        var sankey = container.querySelector('.sankey');
        if (!sankey) return;

        var nodeEls = sankey.querySelectorAll('.sankey-node');
        if (!nodeEls.length) return;

        var minX = Infinity;
        var nodeData = [];
        nodeEls.forEach(function(n) {
            var t = n.getAttribute('transform') || '';
            var parts = t.replace('translate(', '').replace(')', '').split(',');
            var x = parseFloat(parts[0]) || 0;
            var rect = n.querySelector('.node-rect');
            var label = n.querySelector('.node-label');
            var w = rect ? (parseFloat(rect.getAttribute('width')) || 18) : 18;
            // Only nodes with visible labels decide the leftmost column
            var hasLabel = label && label.textContent;
            nodeData.push({x: x, w: w, label: label, hasLabel: !!hasLabel});
            if (hasLabel && x < minX) minX = x;
        });

        var leftThreshold = minX + 5;

        nodeData.forEach(function(nd) {
            if (!nd.label || !nd.label.textContent) return;
            // Leftmost column: label RIGHT of node. Every other column: label
            // LEFT of node (to the right of the last column it would be cut by
            // the edge of the drawing). plotly moves each label by a translate
            // of its own, which adds to x; x takes it out, or a label placed to
            // the left covers its node.
            var right = nd.x <= leftThreshold;
            var moved = /translate\(\s*([^,\s)]+)/.exec(nd.label.getAttribute('transform') || '');
            var shift = (moved && parseFloat(moved[1])) || 0;
            nd.label.setAttribute('x', (right ? nd.w + 4 : -4) - shift);
            nd.label.setAttribute('text-anchor', right ? 'start' : 'end');
        });
    }

    // Observe the page for Sankey renders inside the classification plot.
    // The observer is on the body, not on the plot: Dash first draws a
    // placeholder element with the plot's id while the graph component
    // loads and then REPLACES it, so an observer attached to the element
    // found first watched a node that had left the page, and no label of a
    // freshly opened tab was ever placed.
    var timer = null;
    var observer = new MutationObserver(function(mutations) {
        var plotDiv = document.getElementById('classification-plot');
        if (!plotDiv) return;
        var inside = mutations.some(function(m) { return plotDiv.contains(m.target); });
        if (!inside) return;
        // Debounce: reposition after DOM settles. Setting x and text-anchor
        // is an attribute change, which this observer does not watch.
        clearTimeout(timer);
        timer = setTimeout(function() {
            var current = document.getElementById('classification-plot');
            if (current) repositionSankeyLabels(current);
        }, 150);
    });

    function startObserving() {
        observer.observe(document.body, {childList: true, subtree: true});
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', startObserving);
    } else {
        startObserving();
    }
})();
